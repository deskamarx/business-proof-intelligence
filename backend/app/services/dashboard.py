"""Dashboard aggregation."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import (
    Conversation, Customer, Discrepancy, DocumentClassification, EvidenceFile,
    ExportHistory, IMEIRecord, ImportBatch, InventoryMovement, Product, Purchase,
    ReconciliationMatch, Sale, Supplier, Transaction, VerificationQueueItem,
)
from app.reconciliation.finance import finance_summary
from app.services.jobs import worker_manager


def _count(session: Session, model, *conditions) -> int:
    stmt = select(func.count()).select_from(model)
    if conditions:
        stmt = stmt.where(*conditions)
    return int(session.execute(stmt).scalar_one())


def _sum(session: Session, column) -> int:
    return int(session.execute(select(func.coalesce(func.sum(column), 0))).scalar_one())


def dashboard_summary(session: Session) -> dict:
    evidence_total = _count(session, EvidenceFile)
    by_status = dict(session.execute(
        select(EvidenceFile.status, func.count()).group_by(EvidenceFile.status)
    ).all())
    ocr_by_status = dict(session.execute(
        select(EvidenceFile.ocr_status, func.count()).group_by(EvidenceFile.ocr_status)
    ).all())
    exact_duplicates = _count(session, EvidenceFile, EvidenceFile.is_exact_duplicate.is_(True))
    visual_duplicates = _count(session, EvidenceFile, EvidenceFile.is_visual_duplicate.is_(True))

    record_counts = {
        "sales": _count(session, Sale),
        "purchases": _count(session, Purchase),
        "transactions": _count(session, Transaction),
        "inventory": _count(session, InventoryMovement),
        "imei": _count(session, IMEIRecord),
        "customers": _count(session, Customer),
        "suppliers": _count(session, Supplier),
        "products": _count(session, Product),
        "conversations": _count(session, Conversation),
    }

    verified_records = 0
    unverified_records = 0
    disputed_records = 0
    for model in (Sale, Purchase, Transaction, InventoryMovement, IMEIRecord, Customer, Supplier):
        verified_records += _count(session, model, model.verification_status == "verified")
        unverified_records += _count(session, model, model.verification_status == "unverified")
        disputed_records += _count(session, model, model.verification_status == "disputed")

    sales_total = _sum(session, Sale.total_minor)
    sales_verified = int(session.execute(
        select(func.coalesce(func.sum(Sale.total_minor), 0)).where(Sale.verification_status == "verified")
    ).scalar_one())
    sales_unverified = int(session.execute(
        select(func.coalesce(func.sum(Sale.total_minor), 0)).where(Sale.verification_status == "unverified")
    ).scalar_one())
    sales_disputed = int(session.execute(
        select(func.coalesce(func.sum(Sale.total_minor), 0)).where(Sale.verification_status == "disputed")
    ).scalar_one())

    purchase_total = _sum(session, Purchase.total_minor)
    purchase_verified = int(session.execute(
        select(func.coalesce(func.sum(Purchase.total_minor), 0)).where(Purchase.verification_status == "verified")
    ).scalar_one())
    purchase_unverified = int(session.execute(
        select(func.coalesce(func.sum(Purchase.total_minor), 0)).where(Purchase.verification_status == "unverified")
    ).scalar_one())

    payment_total_in = int(session.execute(
        select(func.coalesce(func.sum(Transaction.amount_minor), 0)).where(Transaction.direction == "in")
    ).scalar_one())
    payment_total_out = int(session.execute(
        select(func.coalesce(func.sum(Transaction.amount_minor), 0)).where(Transaction.direction == "out")
    ).scalar_one())
    finance = finance_summary(session)

    category_counts = dict(session.execute(
        select(DocumentClassification.category, func.count())
        .where(DocumentClassification.is_primary.is_(True))
        .group_by(DocumentClassification.category)
    ).all())

    queue_pending = _count(session, VerificationQueueItem, VerificationQueueItem.status == "pending")
    discrepancies_open = _count(session, Discrepancy, Discrepancy.status == "open")
    proposed_matches = _count(session, ReconciliationMatch, ReconciliationMatch.status == "proposed")
    imports = _count(session, ImportBatch)
    exports = _count(session, ExportHistory)

    processed = int(by_status.get("processed", 0))
    failed = int(by_status.get("failed", 0))
    pending = int(by_status.get("queued", 0)) + int(by_status.get("imported", 0))
    progress = round((processed / evidence_total) * 100, 1) if evidence_total else 0.0

    return {
        "evidence": {
            "total": evidence_total,
            "processed": processed,
            "pending": pending,
            "failed": failed,
            "duplicates_exact": exact_duplicates,
            "duplicates_visual": visual_duplicates,
            "by_status": {k: int(v) for k, v in by_status.items()},
            "by_ocr_status": {k: int(v) for k, v in ocr_by_status.items()},
            "progress_percent": progress,
        },
        "records": record_counts,
        "verification": {
            "verified": verified_records,
            "unverified": unverified_records,
            "disputed": disputed_records,
            "queue_pending": queue_pending,
        },
        "financials": {
            "currency": "BDT",
            "sales_total_minor": sales_total,
            "sales_verified_minor": sales_verified,
            "sales_unverified_minor": sales_unverified,
            "sales_disputed_minor": sales_disputed,
            "purchases_total_minor": purchase_total,
            "purchases_verified_minor": purchase_verified,
            "purchases_unverified_minor": purchase_unverified,
            "payments_in_minor": payment_total_in,
            "payments_out_minor": payment_total_out,
            "receivables_verified_minor": finance["receivables_verified_minor"],
            "receivables_provisional_minor": finance["receivables_provisional_minor"],
            "payables_verified_minor": finance["payables_verified_minor"],
            "payables_provisional_minor": finance["payables_provisional_minor"],
        },
        "work": {
            "proposed_matches": proposed_matches,
            "open_discrepancies": discrepancies_open,
            "imports": imports,
            "exports": exports,
        },
        "categories": {k: int(v) for k, v in category_counts.items()},
        "processing": worker_manager.status(),
    }
