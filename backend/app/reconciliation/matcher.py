"""Cross-referencing and financial reconciliation.

Matches are always *proposed* with an explicit score and criteria.  Nothing is
merged automatically, and a payment is never assumed merely because an invoice
exists.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Iterable, Optional

from rapidfuzz import fuzz
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.core.money import from_minor
from app.models import (
    Conversation, Customer, Discrepancy, EvidenceLink, EvidenceFile, IMEIRecord,
    InventoryMovement, Purchase, ReconciliationMatch, Sale, Supplier, Transaction,
)

logger = get_logger(__name__)


def _as_date(value) -> Optional[datetime.date]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    return value


def _norm(value: str | None) -> str:
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


def _match_code(session: Session) -> str:
    value = session.execute(func.max(ReconciliationMatch.match_code)).scalar_one_or_none()
    if not value:
        return "MSC-000001"
    try:
        return f"MSC-{int(str(value).rsplit('-', 1)[1]) + 1:06d}"
    except (ValueError, IndexError):
        return "MSC-999999"


def _discrepancy_code(session: Session) -> str:
    value = session.execute(func.max(Discrepancy.discrepancy_code)).scalar_one_or_none()
    if not value:
        return "DSC-000001"
    try:
        return f"DSC-{int(str(value).rsplit('-', 1)[1]) + 1:06d}"
    except (ValueError, IndexError):
        return "DSC-999999"


def _existing_match(session: Session, left_type: str, left_id: int, right_type: str, right_id: int) -> bool:
    found = session.execute(
        select(ReconciliationMatch.id).where(
            ReconciliationMatch.left_type == left_type,
            ReconciliationMatch.left_id == left_id,
            ReconciliationMatch.right_type == right_type,
            ReconciliationMatch.right_id == right_id,
        )
    ).scalar_one_or_none()
    return found is not None


def score_payment_against_invoice(txn: Transaction, invoice, party_name: str | None, direction: str) -> tuple[float, list[dict]]:
    criteria: list[dict] = []
    score = 0.0
    if txn.amount_minor is not None and invoice.total_minor is not None:
        if int(txn.amount_minor) == int(invoice.total_minor):
            score += 40
            criteria.append({"criterion": "amount_exact", "weight": 40,
                             "detail": f"{txn.amount_minor} == {invoice.total_minor}"})
        else:
            criteria.append({"criterion": "amount_differs", "weight": 0,
                             "detail": f"{txn.amount_minor} != {invoice.total_minor}"})
    reference = _norm(txn.reference_number)
    invoice_number = _norm(getattr(invoice, "invoice_number", None))
    if reference and invoice_number and (reference == invoice_number or invoice_number in reference or reference in invoice_number):
        score += 30
        criteria.append({"criterion": "reference_exact", "weight": 30, "detail": reference})
    txn_date = _as_date(txn.txn_date)
    invoice_date = _as_date(getattr(invoice, "sale_date", None) or getattr(invoice, "purchase_date", None))
    if txn_date and invoice_date:
        delta = abs((txn_date - invoice_date).days)
        if delta == 0:
            score += 15
            criteria.append({"criterion": "date_same_day", "weight": 15, "detail": txn_date.isoformat()})
        elif delta <= 3:
            score += 10
            criteria.append({"criterion": "date_within_3_days", "weight": 10, "detail": f"{delta} days"})
        elif delta <= 7:
            score += 5
            criteria.append({"criterion": "date_within_7_days", "weight": 5, "detail": f"{delta} days"})
    if party_name:
        candidates = [txn.sender, txn.receiver]
        best = max((fuzz.token_set_ratio(party_name, candidate) for candidate in candidates if candidate), default=0)
        if best >= 90:
            score += 15
            criteria.append({"criterion": "party_name_similar", "weight": 15, "detail": f"{best:.0f}"})
        elif best >= 75:
            score += 8
            criteria.append({"criterion": "party_name_weak", "weight": 8, "detail": f"{best:.0f}"})
    if txn.direction == direction:
        score += 5
        criteria.append({"criterion": "direction_matches", "weight": 5, "detail": txn.direction})
    return min(score, 100.0), criteria


def run_matching_for_evidence(session: Session, evidence_id: int) -> int:
    record_ids: dict[str, list[int]] = {}
    for link in session.execute(
        select(EvidenceLink).where(EvidenceLink.evidence_id == evidence_id)
    ).scalars().all():
        record_ids.setdefault(link.record_type, []).append(link.record_id)
    transaction_ids = record_ids.get("transaction", [])
    created = 0
    for txn_id in transaction_ids:
        created += _match_transaction(session, txn_id)
    return created


def run_matching(session: Session) -> dict:
    transactions = session.execute(select(Transaction)).scalars().all()
    created = 0
    for txn in transactions:
        created += _match_transaction(session, txn.id)
    duplicates = detect_duplicate_payments(session)
    imei = detect_imei_conflicts(session)
    conversation_matches = match_conversations(session)
    session.flush()
    return {
        "proposed_matches": created,
        "conversation_matches": conversation_matches,
        "duplicate_payment_flags": duplicates,
        "imei_flags": imei,
    }


def _match_transaction(session: Session, txn_id: int) -> int:
    txn = session.get(Transaction, txn_id)
    if txn is None or txn.amount_minor is None:
        return 0
    created = 0

    # Incoming payments → customer sales.
    if txn.direction in ("in", "unknown"):
        sales = session.execute(select(Sale).where(Sale.total_minor.is_not(None))).scalars().all()
        for sale in sales:
            if sale.total_minor is None:
                continue
            score, criteria = score_payment_against_invoice(txn, sale, sale.customer_name, "in")
            if score >= 60 and not _existing_match(session, "transaction", txn.id, "sale", sale.id):
                session.add(
                    ReconciliationMatch(
                        match_code=_match_code(session),
                        match_type="payment_to_sale",
                        left_type="transaction", left_id=txn.id,
                        right_type="sale", right_id=sale.id,
                        score=round(score, 1),
                        criteria_json=json.dumps(criteria, ensure_ascii=False),
                        status="proposed",
                    )
                )
                session.flush()
                created += 1

    # Outgoing payments → supplier purchases.
    if txn.direction in ("out", "unknown"):
        purchases = session.execute(select(Purchase).where(Purchase.total_minor.is_not(None))).scalars().all()
        for purchase in purchases:
            if purchase.total_minor is None:
                continue
            score, criteria = score_payment_against_invoice(txn, purchase, purchase.supplier_name, "out")
            if score >= 60 and not _existing_match(session, "transaction", txn.id, "purchase", purchase.id):
                session.add(
                    ReconciliationMatch(
                        match_code=_match_code(session),
                        match_type="payment_to_purchase",
                        left_type="transaction", left_id=txn.id,
                        right_type="purchase", right_id=purchase.id,
                        score=round(score, 1),
                        criteria_json=json.dumps(criteria, ensure_ascii=False),
                        status="proposed",
                    )
                )
                session.flush()
                created += 1
    return created


def detect_duplicate_payments(session: Session) -> int:
    rows = session.execute(
        select(Transaction).where(Transaction.amount_minor.is_not(None)).order_by(Transaction.amount_minor)
    ).scalars().all()
    groups: dict[tuple, list[Transaction]] = {}
    for txn in rows:
        date_value = _as_date(txn.txn_date)
        key = (txn.amount_minor, date_value, _norm(txn.reference_number), txn.currency)
        groups.setdefault(key, []).append(txn)
    flagged = 0
    for key, group in groups.items():
        if len(group) < 2:
            continue
        if not (key[1] or key[2]):
            continue
        description = (
            f"{len(group)} transactions share amount {from_minor(key[0], key[3])} {key[3]}, "
            f"date {key[1]}, reference '{key[2] or 'n/a'}'. Possible duplicate payment."
        )
        exists = session.execute(
            select(Discrepancy.id).where(
                Discrepancy.discrepancy_type == "duplicate_payment",
                Discrepancy.details_json.like(f"%{group[0].id}%"),
            )
        ).scalar_one_or_none()
        if exists:
            continue
        session.add(
            Discrepancy(
                discrepancy_code=_discrepancy_code(session),
                discrepancy_type="duplicate_payment",
                severity="high",
                description=description,
                record_type="transaction",
                record_id=group[0].id,
                details_json=json.dumps({"transaction_ids": [t.id for t in group]}),
            )
        )
        flagged += 1
    return flagged


def detect_imei_conflicts(session: Session) -> int:
    records = session.execute(select(IMEIRecord)).scalars().all()
    by_imei: dict[str, list[IMEIRecord]] = {}
    for record in records:
        for value in (record.imei1, record.imei2):
            if value:
                by_imei.setdefault(value, []).append(record)
    flagged = 0
    for imei, group in by_imei.items():
        models = {r.product_model for r in group if r.product_model}
        if len(group) > 1:
            existing = session.execute(
                select(Discrepancy.id).where(
                    Discrepancy.discrepancy_type == "duplicate_imei",
                    Discrepancy.details_json.like(f"%{imei}%"),
                )
            ).scalar_one_or_none()
            if not existing:
                session.add(
                    Discrepancy(
                        discrepancy_code=_discrepancy_code(session),
                        discrepancy_type="duplicate_imei",
                        severity="high",
                        description=f"IMEI {imei} appears in {len(group)} records.",
                        record_type="imei",
                        record_id=group[0].id,
                        details_json=json.dumps({"imei": imei, "record_ids": [r.id for r in group]}),
                    )
                )
                flagged += 1
        if len(models) > 1:
            session.add(
                Discrepancy(
                    discrepancy_code=_discrepancy_code(session),
                    discrepancy_type="imei_model_conflict",
                    severity="high",
                    description=f"IMEI {imei} is associated with conflicting models: {', '.join(sorted(models))}.",
                    record_type="imei",
                    record_id=group[0].id,
                    details_json=json.dumps({"imei": imei, "models": sorted(models)}),
                )
            )
            flagged += 1
    return flagged


def match_conversations(session: Session) -> int:
    conversations = session.execute(select(Conversation)).scalars().all()
    if not conversations:
        return 0
    customers = session.execute(select(Customer)).scalars().all()
    suppliers = session.execute(select(Supplier)).scalars().all()
    created = 0
    for conversation in conversations:
        participants = []
        try:
            participants = json.loads(conversation.participants_json or "[]")
        except Exception:
            participants = []
        for participant in participants:
            for customer in customers:
                score = fuzz.token_set_ratio(participant, customer.name)
                if score >= 88 and not _existing_match(session, "conversation", conversation.id, "customer", customer.id):
                    session.add(
                        ReconciliationMatch(
                            match_code=_match_code(session),
                            match_type="conversation_party",
                            left_type="conversation", left_id=conversation.id,
                            right_type="customer", right_id=customer.id,
                            score=round(score, 1),
                            criteria_json=json.dumps(
                                [{"criterion": "participant_name_similarity", "weight": round(score, 1),
                                  "detail": participant}],
                                ensure_ascii=False,
                            ),
                            status="proposed",
                        )
                    )
                    session.flush()
                    created += 1
            for supplier in suppliers:
                score = fuzz.token_set_ratio(participant, supplier.name)
                if score >= 88 and not _existing_match(session, "conversation", conversation.id, "supplier", supplier.id):
                    session.add(
                        ReconciliationMatch(
                            match_code=_match_code(session),
                            match_type="conversation_party",
                            left_type="conversation", left_id=conversation.id,
                            right_type="supplier", right_id=supplier.id,
                            score=round(score, 1),
                            criteria_json=json.dumps(
                                [{"criterion": "participant_name_similarity", "weight": round(score, 1),
                                  "detail": participant}],
                                ensure_ascii=False,
                            ),
                            status="proposed",
                        )
                    )
                    session.flush()
                    created += 1
    return created
