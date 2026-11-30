"""Financial and inventory reconciliation summaries."""
from __future__ import annotations

import json
from collections import defaultdict
from typing import Iterable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.money import from_minor
from app.models import (
    Customer, Discrepancy, IMEIRecord, InventoryMovement, Purchase, ReconciliationMatch,
    Sale, Supplier, Transaction,
)

VERIFIED = "verified"
STATUSES = ("verified", "unverified", "disputed", "rejected")


def _sum_by_status(session: Session, model, date_column=None) -> dict:
    rows = session.execute(
        select(model.verification_status, func.count(), func.coalesce(func.sum(model.total_minor if hasattr(model, "total_minor") else model.amount_minor), 0))
        .group_by(model.verification_status)
    ).all()
    output = {status: {"count": 0, "total_minor": 0} for status in STATUSES}
    for status, count, total in rows:
        output.setdefault(status or "unverified", {"count": 0, "total_minor": 0})
        output[status or "unverified"]["count"] = int(count)
        output[status or "unverified"]["total_minor"] = int(total or 0)
    return output


def finance_summary(session: Session) -> dict:
    sales_by_status = _sum_by_status(session, Sale)
    purchases_by_status = _sum_by_status(session, Purchase)
    txn_total = int(session.execute(select(func.coalesce(func.sum(Transaction.amount_minor), 0))).scalar_one())
    txn_count = int(session.execute(select(func.count()).select_from(Transaction)).scalar_one())

    approved_matches = session.execute(
        select(ReconciliationMatch).where(ReconciliationMatch.status == "approved")
    ).scalars().all()
    sale_payments: dict[int, int] = defaultdict(int)
    purchase_payments: dict[int, int] = defaultdict(int)
    for match in approved_matches:
        if match.match_type == "payment_to_sale":
            txn = session.get(Transaction, match.left_id)
            if txn and txn.amount_minor:
                sale_payments[match.right_id] += int(txn.amount_minor)
        elif match.match_type == "payment_to_purchase":
            txn = session.get(Transaction, match.left_id)
            if txn and txn.amount_minor:
                purchase_payments[match.right_id] += int(txn.amount_minor)

    sales = session.execute(select(Sale)).scalars().all()
    purchases = session.execute(select(Purchase)).scalars().all()
    receivables_verified = 0
    receivables_provisional = 0
    for sale in sales:
        if sale.total_minor is None or sale.verification_status in ("rejected",):
            continue
        outstanding = int(sale.total_minor) - sale_payments.get(sale.id, 0)
        if sale.verification_status == "verified":
            receivables_verified += max(outstanding, 0)
        else:
            receivables_provisional += max(outstanding, 0)
    payables_verified = 0
    payables_provisional = 0
    for purchase in purchases:
        if purchase.total_minor is None or purchase.verification_status in ("rejected",):
            continue
        outstanding = int(purchase.total_minor) - purchase_payments.get(purchase.id, 0)
        if purchase.verification_status == "verified":
            payables_verified += max(outstanding, 0)
        else:
            payables_provisional += max(outstanding, 0)

    proposed = int(session.execute(
        select(func.count()).select_from(ReconciliationMatch).where(ReconciliationMatch.status == "proposed")
    ).scalar_one())
    approved = len(approved_matches)
    rejected = int(session.execute(
        select(func.count()).select_from(ReconciliationMatch).where(ReconciliationMatch.status == "rejected")
    ).scalar_one())
    open_discrepancies = int(session.execute(
        select(func.count()).select_from(Discrepancy).where(Discrepancy.status == "open")
    ).scalar_one())

    return {
        "sales_by_status": sales_by_status,
        "purchases_by_status": purchases_by_status,
        "transactions": {"count": txn_count, "total_minor": txn_total},
        "receivables_verified_minor": receivables_verified,
        "receivables_provisional_minor": receivables_provisional,
        "payables_verified_minor": payables_verified,
        "payables_provisional_minor": payables_provisional,
        "matches": {"proposed": proposed, "approved": approved, "rejected": rejected},
        "open_discrepancies": open_discrepancies,
        "currency": "BDT",
    }


def customer_ledger(session: Session) -> list[dict]:
    customers = session.execute(select(Customer).order_by(Customer.name)).scalars().all()
    approved = session.execute(
        select(ReconciliationMatch).where(
            ReconciliationMatch.match_type == "payment_to_sale",
            ReconciliationMatch.status == "approved",
        )
    ).scalars().all()
    paid_by_customer: dict[int, int] = defaultdict(int)
    for match in approved:
        sale = session.get(Sale, match.right_id)
        txn = session.get(Transaction, match.left_id)
        if sale and txn and sale.customer_id and txn.amount_minor:
            paid_by_customer[sale.customer_id] += int(txn.amount_minor)
    output = []
    for customer in customers:
        sales = session.execute(select(Sale).where(Sale.customer_id == customer.id)).scalars().all()
        total = sum(int(s.total_minor or 0) for s in sales if s.verification_status != "rejected")
        verified = sum(int(s.total_minor or 0) for s in sales if s.verification_status == "verified")
        paid = paid_by_customer.get(customer.id, 0)
        output.append({
            "customer_id": customer.id,
            "customer_code": customer.customer_code,
            "name": customer.name,
            "phone": customer.phone,
            "sales_count": len(sales),
            "sales_total_minor": total,
            "sales_verified_minor": verified,
            "approved_payments_minor": paid,
            "outstanding_minor": max(total - paid, 0),
            "verification_status": customer.verification_status,
        })
    return output


def supplier_ledger(session: Session) -> list[dict]:
    suppliers = session.execute(select(Supplier).order_by(Supplier.name)).scalars().all()
    approved = session.execute(
        select(ReconciliationMatch).where(
            ReconciliationMatch.match_type == "payment_to_purchase",
            ReconciliationMatch.status == "approved",
        )
    ).scalars().all()
    paid_by_supplier: dict[int, int] = defaultdict(int)
    for match in approved:
        purchase = session.get(Purchase, match.right_id)
        txn = session.get(Transaction, match.left_id)
        if purchase and txn and purchase.supplier_id and txn.amount_minor:
            paid_by_supplier[purchase.supplier_id] += int(txn.amount_minor)
    output = []
    for supplier in suppliers:
        purchases = session.execute(select(Purchase).where(Purchase.supplier_id == supplier.id)).scalars().all()
        total = sum(int(p.total_minor or 0) for p in purchases if p.verification_status != "rejected")
        verified = sum(int(p.total_minor or 0) for p in purchases if p.verification_status == "verified")
        paid = paid_by_supplier.get(supplier.id, 0)
        output.append({
            "supplier_id": supplier.id,
            "supplier_code": supplier.supplier_code,
            "name": supplier.name,
            "phone": supplier.phone,
            "purchases_count": len(purchases),
            "purchases_total_minor": total,
            "purchases_verified_minor": verified,
            "approved_payments_minor": paid,
            "outstanding_minor": max(total - paid, 0),
            "verification_status": supplier.verification_status,
        })
    return output


def unmatched_invoices(session: Session) -> dict:
    sales = session.execute(select(Sale)).scalars().all()
    purchases = session.execute(select(Purchase)).scalars().all()
    matched_sales = {m.right_id for m in session.execute(
        select(ReconciliationMatch).where(
            ReconciliationMatch.match_type == "payment_to_sale",
            ReconciliationMatch.status.in_(("proposed", "approved")),
        )
    ).scalars()}
    matched_purchases = {m.right_id for m in session.execute(
        select(ReconciliationMatch).where(
            ReconciliationMatch.match_type == "payment_to_purchase",
            ReconciliationMatch.status.in_(("proposed", "approved")),
        )
    ).scalars()}
    matched_txns = {m.left_id for m in session.execute(
        select(ReconciliationMatch).where(
            ReconciliationMatch.status.in_(("proposed", "approved")),
        )
    ).scalars()}
    unmatched_sales = [
        {"id": s.id, "code": s.sale_code, "invoice": s.invoice_number,
         "total_minor": s.total_minor, "customer": s.customer_name, "date": s.sale_date}
        for s in sales if s.id not in matched_sales
    ]
    unmatched_purchases = [
        {"id": p.id, "code": p.purchase_code, "invoice": p.invoice_number,
         "total_minor": p.total_minor, "supplier": p.supplier_name, "date": p.purchase_date}
        for p in purchases if p.id not in matched_purchases
    ]
    unmatched_transactions = [
        {"id": t.id, "code": t.txn_code, "amount_minor": t.amount_minor,
         "reference": t.reference_number, "date": t.txn_date, "method": t.method}
        for t in session.execute(select(Transaction)).scalars().all() if t.id not in matched_txns
    ]
    return {
        "unmatched_sales": unmatched_sales,
        "unmatched_purchases": unmatched_purchases,
        "unmatched_transactions": unmatched_transactions,
    }


def inventory_summary(session: Session) -> dict:
    movements = session.execute(select(InventoryMovement)).scalars().all()
    by_type: dict[str, int] = defaultdict(int)
    for movement in movements:
        if movement.quantity:
            by_type[movement.movement_type or "unknown"] += int(movement.quantity)
    imei_count = int(session.execute(select(func.count()).select_from(IMEIRecord)).scalar_one())
    duplicate_imeis = int(session.execute(
        select(func.count()).select_from(Discrepancy).where(Discrepancy.discrepancy_type == "duplicate_imei")
    ).scalar_one())
    return {
        "movement_count": len(movements),
        "quantity_by_type": dict(by_type),
        "imei_records": imei_count,
        "duplicate_imei_flags": duplicate_imeis,
    }
