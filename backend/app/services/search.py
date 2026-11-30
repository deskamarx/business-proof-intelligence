"""Cross-entity search."""
from __future__ import annotations

import json

from sqlalchemy import or_, select, text
from sqlalchemy.orm import Session

from app.models import (
    Conversation, ConversationMessage, Customer, EvidenceFile, IMEIRecord,
    InventoryMovement, Purchase, Sale, Supplier, Transaction,
)
from app.services.serializers import evidence_summary, iso, links_for, money


def global_search(session: Session, query: str, limit: int = 10) -> dict:
    q = (query or "").strip()
    if len(q) < 1:
        return {"query": q, "results": {}, "total": 0}
    like = f"%{q}%"
    results: dict[str, list[dict]] = {}

    evidence_rows = session.execute(
        select(EvidenceFile).where(
            or_(
                EvidenceFile.proof_id.ilike(like),
                EvidenceFile.original_filename.ilike(like),
                EvidenceFile.archive_name.ilike(like),
                EvidenceFile.internal_path.ilike(like),
            )
        ).limit(limit)
    ).scalars().all()
    if evidence_rows:
        results["evidence"] = [evidence_summary(e) for e in evidence_rows]

    sales = session.execute(
        select(Sale).where(
            or_(
                Sale.sale_code.ilike(like), Sale.invoice_number.ilike(like),
                Sale.customer_name.ilike(like), Sale.product_text.ilike(like),
                Sale.model.ilike(like),
            )
        ).limit(limit)
    ).scalars().all()
    if sales:
        results["sales"] = [
            {
                "id": s.id, "code": s.sale_code, "date": iso(s.sale_date),
                "invoice": s.invoice_number, "customer": s.customer_name,
                "product": s.product_text, "total_minor": s.total_minor,
                "currency": s.currency, "verification_status": s.verification_status,
                "proofs": links_for(session, "sale", s.id),
            } for s in sales
        ]

    purchases = session.execute(
        select(Purchase).where(
            or_(
                Purchase.purchase_code.ilike(like), Purchase.invoice_number.ilike(like),
                Purchase.supplier_name.ilike(like), Purchase.product_text.ilike(like),
                Purchase.model.ilike(like),
            )
        ).limit(limit)
    ).scalars().all()
    if purchases:
        results["purchases"] = [
            {
                "id": p.id, "code": p.purchase_code, "date": iso(p.purchase_date),
                "invoice": p.invoice_number, "supplier": p.supplier_name,
                "product": p.product_text, "total_minor": p.total_minor,
                "verification_status": p.verification_status,
                "proofs": links_for(session, "purchase", p.id),
            } for p in purchases
        ]

    transactions = session.execute(
        select(Transaction).where(
            or_(
                Transaction.txn_code.ilike(like), Transaction.reference_number.ilike(like),
                Transaction.sender.ilike(like), Transaction.receiver.ilike(like),
                Transaction.method.ilike(like),
            )
        ).limit(limit)
    ).scalars().all()
    if transactions:
        results["transactions"] = [
            {
                "id": t.id, "code": t.txn_code, "date": iso(t.txn_date),
                "reference": t.reference_number, "amount_minor": t.amount_minor,
                "currency": t.currency, "method": t.method,
                "verification_status": t.verification_status,
                "proofs": links_for(session, "transaction", t.id),
            } for t in transactions
        ]

    imeis = session.execute(
        select(IMEIRecord).where(
            or_(
                IMEIRecord.imei1.ilike(like), IMEIRecord.imei2.ilike(like),
                IMEIRecord.serial_number.ilike(like), IMEIRecord.product_model.ilike(like),
                IMEIRecord.imei_code.ilike(like),
            )
        ).limit(limit)
    ).scalars().all()
    if imeis:
        results["imei"] = [
            {
                "id": i.id, "code": i.imei_code, "imei1": i.imei1, "imei2": i.imei2,
                "serial": i.serial_number, "model": i.product_model,
                "checksum_valid": i.checksum_valid,
                "verification_status": i.verification_status,
                "proofs": links_for(session, "imei", i.id),
            } for i in imeis
        ]

    customers = session.execute(
        select(Customer).where(or_(Customer.name.ilike(like), Customer.phone.ilike(like), Customer.customer_code.ilike(like))).limit(limit)
    ).scalars().all()
    if customers:
        results["customers"] = [
            {"id": c.id, "code": c.customer_code, "name": c.name, "phone": c.phone,
             "verification_status": c.verification_status}
            for c in customers
        ]

    suppliers = session.execute(
        select(Supplier).where(or_(Supplier.name.ilike(like), Supplier.phone.ilike(like), Supplier.supplier_code.ilike(like))).limit(limit)
    ).scalars().all()
    if suppliers:
        results["suppliers"] = [
            {"id": s.id, "code": s.supplier_code, "name": s.name, "phone": s.phone,
             "verification_status": s.verification_status}
            for s in suppliers
        ]

    conversations = session.execute(
        select(Conversation).where(or_(Conversation.conversation_code.ilike(like), Conversation.platform.ilike(like))).limit(limit)
    ).scalars().all()
    messages = session.execute(
        select(ConversationMessage).where(ConversationMessage.content.ilike(like)).limit(limit)
    ).scalars().all()
    conversation_results = []
    for conv in conversations:
        conversation_results.append({
            "id": conv.id, "code": conv.conversation_code, "platform": conv.platform,
            "verification_status": conv.verification_status,
        })
    for message in messages:
        if message.conversation_id not in [c["id"] for c in conversation_results]:
            conv = session.get(Conversation, message.conversation_id)
            conversation_results.append({
                "id": conv.id, "code": conv.conversation_code, "platform": conv.platform,
                "verification_status": conv.verification_status,
                "matched_message": message.content[:200],
                "message_sender": message.sender,
            })
    if conversation_results:
        results["conversations"] = conversation_results[:limit]

    # Full-text OCR search across the current OCR result.
    ocr_rows = session.execute(
        text(
            "SELECT evidence_id FROM ocr_results WHERE is_current = 1 AND text LIKE :q LIMIT :n"
        ),
        {"q": like, "n": limit},
    ).fetchall()
    if ocr_rows:
        results["ocr_text"] = []
        for (evidence_id,) in ocr_rows:
            evidence = session.get(EvidenceFile, evidence_id)
            if evidence:
                results["ocr_text"].append(evidence_summary(evidence))

    total = sum(len(v) for v in results.values())
    return {"query": q, "results": results, "total": total}
