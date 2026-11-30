"""Conservative structured extraction from OCR text.

Principles:
* only values explicitly present in the OCR text are stored;
* the exact raw substring is kept alongside parsed values;
* ambiguous strings are flagged or skipped, never "corrected";
* an invoice is never treated as proof of payment, and a chat promise is never
  treated as money received.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.money import DEFAULT_CURRENCY, detect_currency, extract_amounts
from app.core.logging import get_logger
from app.extraction import patterns
from app.extraction.normalizers import (
    clean_text, luhn_valid, normalise_identifier, normalize_digits, parse_date_candidates,
    parse_times, title_name,
)
from app.models import (
    Conversation, ConversationMessage, Customer, Discrepancy, DocumentClassification,
    EvidenceLink, IMEIRecord, InventoryMovement, Product, Purchase, Sale, Supplier,
    Transaction, VerificationQueueItem,
)

logger = get_logger(__name__)


@dataclass
class ExtractedFields:
    dates: list[dict] = field(default_factory=list)
    times: list[dict] = field(default_factory=list)
    amounts: list[dict] = field(default_factory=list)
    total: Optional[dict] = None
    invoice_numbers: list[str] = field(default_factory=list)
    references: list[str] = field(default_factory=list)
    imeis: list[str] = field(default_factory=list)
    imei_checksums: dict[str, bool] = field(default_factory=dict)
    serials: list[str] = field(default_factory=list)
    phones: list[str] = field(default_factory=list)
    emails: list[str] = field(default_factory=list)
    products: list[str] = field(default_factory=list)
    quantities: list[int] = field(default_factory=list)
    customer_name: Optional[str] = None
    supplier_name: Optional[str] = None
    sender: Optional[str] = None
    receiver: Optional[str] = None
    currency: str = DEFAULT_CURRENCY
    txn_status: Optional[str] = None
    method: Optional[str] = None
    direction: str = "unknown"

    def as_dict(self) -> dict[str, Any]:
        return {
            "dates": self.dates, "times": self.times, "amounts": self.amounts,
            "total": self.total, "invoice_numbers": self.invoice_numbers,
            "references": self.references, "imeis": self.imeis,
            "imei_checksums": self.imei_checksums, "serials": self.serials,
            "phones": self.phones, "emails": self.emails, "products": self.products,
            "quantities": self.quantities, "customer_name": self.customer_name,
            "supplier_name": self.supplier_name, "sender": self.sender,
            "receiver": self.receiver, "currency": self.currency,
            "txn_status": self.txn_status, "method": self.method, "direction": self.direction,
        }


def _clean_name(value: str | None) -> Optional[str]:
    if not value:
        return None
    value = title_name(value)
    value = re.split(
        r"\s{2,}|\b(?:date|phone|mobile|address|invoice|inv\b|total|amount|qty)\b|[:：]",
        value, maxsplit=1, flags=re.IGNORECASE,
    )[0]
    value = value.strip(" .,;:-|")
    if len(value) < 2 or not re.search(r"[A-Za-z\u0980-\u09FF\u4e00-\u9fff]", value):
        return None
    return value[:200]


def _phone_numbers(text: str) -> list[str]:
    found: list[str] = []
    for match in re.finditer(r"(?:\+?88[\s\-]?)?01[3-9]\d{8}(?!\d)", normalize_digits(text)):
        value = re.sub(r"\D", "", match.group(0))
        if value.startswith("88"):
            value = value[2:]
        if value not in found:
            found.append(value)
    for match in re.finditer(r"(?:\+?86[\s\-]?)?1[3-9]\d{9}(?!\d)", normalize_digits(text)):
        value = re.sub(r"\D", "", match.group(0))
        if value.startswith("86"):
            value = value[2:]
        if value not in found and len(value) == 11:
            found.append(value)
    return found[:10]


def _imeis(text: str) -> tuple[list[str], dict[str, bool]]:
    normalised = normalize_digits(text)
    candidates: list[str] = []
    for match in patterns.IMEI_LABEL.finditer(normalised):
        candidates.append(match.group(1))
    for match in re.finditer(r"(?<!\d)(?:\d[\s\-]?){14}\d(?!\d)", normalised):
        candidates.append(match.group(0))
    result: list[str] = []
    checks: dict[str, bool] = {}
    for candidate in candidates:
        digits = re.sub(r"\D", "", candidate)
        if len(digits) != 15 or digits in result:
            continue
        # Reject runs that are clearly part of a longer numeric token.
        result.append(digits)
        checks[digits] = luhn_valid(digits)
    return result[:6], checks


def _labeled_amount(text: str, label_pattern: re.Pattern[str]) -> Optional[dict]:
    best: Optional[dict] = None
    for line in normalize_digits(text).splitlines():
        if not label_pattern.search(line):
            continue
        for amount in extract_amounts(line):
            if best is None or len(amount["context"]) > len(best["context"]):
                best = amount
    return best


def extract_fields(text: str) -> ExtractedFields:
    clean = clean_text(text)
    normalised = normalize_digits(clean)
    fields = ExtractedFields()
    fields.currency = detect_currency(clean) or DEFAULT_CURRENCY
    fields.dates = parse_date_candidates(clean)
    fields.times = parse_times(clean)
    fields.amounts = extract_amounts(clean, fields.currency)
    fields.total = _labeled_amount(clean, patterns.AMOUNT_LABEL)

    for match in patterns.INVOICE_NUMBER.finditer(normalised):
        value = normalise_identifier(match.group(1))
        if len(value) >= 3 and not value.isalpha() and value not in fields.invoice_numbers:
            fields.invoice_numbers.append(value)
    for match in patterns.REFERENCE_NUMBER.finditer(normalised):
        value = normalise_identifier(match.group(1))
        if len(value) >= 4 and value not in fields.references:
            fields.references.append(value)

    fields.imeis, fields.imei_checksums = _imeis(clean)
    for match in patterns.IMEI_LABEL.finditer(normalised):
        if re.search(r"serial|s/n|সিরিয়াল|序列", match.group(0), re.IGNORECASE):
            serial = normalise_identifier(match.group(1))
            if serial and len(serial) >= 4 and serial not in fields.serials:
                fields.serials.append(serial)

    fields.phones = _phone_numbers(clean)
    fields.emails = list(dict.fromkeys(patterns.EMAIL.findall(clean)))[:5]

    lowered = clean.lower()
    for pattern in patterns.PRODUCT_PATTERNS:
        for match in pattern.finditer(clean):
            product = re.sub(r"\s+", " ", match.group(1)).strip()
            if product and product.lower() not in [p.lower() for p in fields.products]:
                fields.products.append(product)

    for match in patterns.QUANTITY_LABEL.finditer(normalised):
        try:
            value = int(match.group(1))
        except ValueError:
            continue
        if 0 < value <= 100000 and value not in fields.quantities:
            fields.quantities.append(value)

    fields.customer_name = _clean_name(
        customer_match.group(1) if (customer_match := patterns.CUSTOMER_LABEL.search(clean)) else None
    )
    supplier_match = patterns.SUPPLIER_LABEL.search(clean)
    fields.supplier_name = _clean_name(supplier_match.group(1)) if supplier_match else None
    sender_match = patterns.SENDER_LABEL.search(clean)
    fields.sender = _clean_name(sender_match.group(1)) if sender_match else None
    receiver_match = patterns.RECEIVER_LABEL.search(clean)
    fields.receiver = _clean_name(receiver_match.group(1)) if receiver_match else None

    status_match = patterns.TRANSACTION_STATUS.search(clean)
    if status_match:
        fields.txn_status = status_match.group(1).lower()
    mfs = patterns.MFS_METHODS.search(clean)
    if mfs:
        fields.method = mfs.group(1).lower().replace("-", "")
    elif patterns.BANK_METHODS.search(clean):
        fields.method = "bank_transfer"
    elif re.search(r"\bcash\b|নগদ", lowered):
        fields.method = "cash"

    if re.search(r"\b(received|credited|received money|জমা|পেয়েছি|收到|收款)\b", lowered):
        fields.direction = "in"
    elif re.search(r"\b(sent|paid|debited|transferred|পাঠিয়েছি|দিয়েছি|付款|转账)\b", lowered):
        fields.direction = "out"
    return fields


# ----------------------------------------------------------------- records

def _next_sequence(session: Session, model, column, prefix: str, width: int = 6) -> str:
    value = session.execute(func.max(column)).scalar_one_or_none()
    if not value:
        return f"{prefix}-{1:0{width}d}"
    try:
        return f"{prefix}-{int(str(value).rsplit('-', 1)[1]) + 1:0{width}d}"
    except (ValueError, IndexError):
        import time
        return f"{prefix}-{int(time.time() * 1000) % 10**width:0{width}d}"


def _link(session: Session, evidence_id: int, record_type: str, record_id: int, role: str = "supports") -> None:
    session.add(
        EvidenceLink(
            evidence_id=evidence_id, record_type=record_type, record_id=record_id,
            role=role, created_by="system",
        )
    )


def _queue(session: Session, item_type: str, item_id: int, evidence_id: int | None, reason: str, priority: int = 100) -> None:
    existing = session.execute(
        select(VerificationQueueItem.id).where(
            VerificationQueueItem.item_type == item_type,
            VerificationQueueItem.item_id == item_id,
            VerificationQueueItem.status == "pending",
        )
    ).scalar_one_or_none()
    if existing is None:
        session.add(
            VerificationQueueItem(
                item_type=item_type, item_id=item_id, evidence_id=evidence_id,
                reason=reason, priority=priority,
            )
        )


def _confidence(fields_found: int, ocr_confidence: float | None, base: float = 0.35) -> float:
    value = base + 0.09 * fields_found
    if ocr_confidence is not None:
        value *= 0.6 + 0.4 * max(0.0, min(1.0, ocr_confidence))
    return round(max(0.05, min(0.95, value)), 3)


def _get_customer(session: Session, name: str) -> Customer:
    existing = session.execute(
        select(Customer).where(func.lower(Customer.name) == name.lower())
    ).scalars().first()
    if existing:
        return existing
    customer = Customer(
        customer_code=_next_sequence(session, Customer, Customer.customer_code, "CUS"),
        name=name,
        verification_status="unverified",
        confidence=0.5,
    )
    session.add(customer)
    session.flush()
    return customer


def _get_supplier(session: Session, name: str) -> Supplier:
    existing = session.execute(
        select(Supplier).where(func.lower(Supplier.name) == name.lower())
    ).scalars().first()
    if existing:
        return existing
    supplier = Supplier(
        supplier_code=_next_sequence(session, Supplier, Supplier.supplier_code, "SUP"),
        name=name,
        verification_status="unverified",
        confidence=0.5,
    )
    session.add(supplier)
    session.flush()
    return supplier


def _get_product(session: Session, description: str) -> Product:
    existing = session.execute(
        select(Product).where(func.lower(Product.model) == description.lower())
    ).scalars().first()
    if existing:
        return existing
    brand = description.split()[0] if description.split() else None
    product = Product(
        product_code=_next_sequence(session, Product, Product.product_code, "PRD"),
        name=description,
        brand=brand,
        model=description,
        verification_status="unverified",
    )
    session.add(product)
    session.flush()
    return product


def _excerpt(text: str, limit: int = 1200) -> str:
    return text[:limit]


def _latest_date(fields: ExtractedFields):
    if not fields.dates:
        return None
    from datetime import date, datetime, time, timezone

    top = fields.dates[0]
    parsed = date.fromisoformat(top["iso"])
    return datetime.combine(parsed, time.min, tzinfo=timezone.utc)


def _primary_amount(fields: ExtractedFields, prefer_total: bool = False) -> dict | None:
    if prefer_total and fields.total:
        return fields.total
    if fields.total:
        return fields.total
    if not fields.amounts:
        return None
    # Choose the largest parsed amount, but keep every candidate in raw JSON.
    return max(fields.amounts, key=lambda item: int(item["minor"] or 0))


def build_sale(session: Session, evidence_id: int, text: str, fields: ExtractedFields, ocr_conf: float | None) -> Sale | None:
    amount = _primary_amount(fields, prefer_total=True)
    if not amount and not fields.invoice_numbers and not fields.products:
        return None
    customer = _get_customer(session, fields.customer_name) if fields.customer_name else None
    quantity = fields.quantities[0] if fields.quantities else None
    total_minor = int(amount["minor"]) if amount else None
    unit_price = None
    if total_minor and quantity and quantity > 0:
        unit_price = total_minor // quantity
    found = sum(bool(x) for x in (fields.dates, fields.invoice_numbers, customer, fields.products, total_minor))
    sale = Sale(
        sale_code=_next_sequence(session, Sale, Sale.sale_code, "SALE"),
        sale_date=_latest_date(fields),
        invoice_number=fields.invoice_numbers[0] if fields.invoice_numbers else None,
        customer_id=customer.id if customer else None,
        customer_name=customer.name if customer else None,
        product_text=fields.products[0] if fields.products else None,
        model=fields.products[0] if fields.products else None,
        quantity=quantity,
        unit_price_minor=unit_price,
        total_minor=total_minor,
        currency=fields.currency,
        payment_status="unknown",
        verification_status="unverified",
        confidence=_confidence(found, ocr_conf, 0.4),
        extraction_method="rules",
        raw_json=json.dumps({"fields": fields.as_dict(), "excerpt": _excerpt(text)}, ensure_ascii=False),
    )
    session.add(sale)
    session.flush()
    _link(session, evidence_id, "sale", sale.id)
    return sale


def build_purchase(session: Session, evidence_id: int, text: str, fields: ExtractedFields, ocr_conf: float | None) -> Purchase | None:
    amount = _primary_amount(fields, prefer_total=True)
    if not amount and not fields.invoice_numbers and not fields.products:
        return None
    supplier = _get_supplier(session, fields.supplier_name) if fields.supplier_name else None
    quantity = fields.quantities[0] if fields.quantities else None
    total_minor = int(amount["minor"]) if amount else None
    unit_cost = total_minor // quantity if total_minor and quantity else None
    found = sum(bool(x) for x in (fields.dates, fields.invoice_numbers, supplier, fields.products, total_minor))
    purchase = Purchase(
        purchase_code=_next_sequence(session, Purchase, Purchase.purchase_code, "PUR"),
        purchase_date=_latest_date(fields),
        invoice_number=fields.invoice_numbers[0] if fields.invoice_numbers else None,
        supplier_id=supplier.id if supplier else None,
        supplier_name=supplier.name if supplier else None,
        product_text=fields.products[0] if fields.products else None,
        model=fields.products[0] if fields.products else None,
        quantity=quantity,
        unit_cost_minor=unit_cost,
        total_minor=total_minor,
        currency=fields.currency,
        verification_status="unverified",
        confidence=_confidence(found, ocr_conf, 0.4),
        extraction_method="rules",
        raw_json=json.dumps({"fields": fields.as_dict(), "excerpt": _excerpt(text)}, ensure_ascii=False),
    )
    session.add(purchase)
    session.flush()
    _link(session, evidence_id, "purchase", purchase.id)
    return purchase


def build_transaction(session: Session, evidence_id: int, text: str, fields: ExtractedFields, ocr_conf: float | None) -> Transaction | None:
    amount = _primary_amount(fields)
    if not amount:
        return None
    found = sum(bool(x) for x in (fields.dates, fields.times, fields.references, fields.sender, fields.receiver, amount))
    txn = Transaction(
        txn_code=_next_sequence(session, Transaction, Transaction.txn_code, "TXN"),
        txn_date=_latest_date(fields),
        txn_time=fields.times[0]["value"] if fields.times else None,
        sender=fields.sender,
        receiver=fields.receiver,
        amount_minor=int(amount["minor"]),
        currency=amount.get("currency") or fields.currency,
        method=fields.method,
        reference_number=fields.references[0] if fields.references else None,
        account_description=None,
        txn_status=fields.txn_status,
        direction=fields.direction,
        verification_status="unverified",
        confidence=_confidence(found, ocr_conf, 0.42),
        extraction_method="rules",
        raw_json=json.dumps(
            {"fields": fields.as_dict(), "chosen_amount": amount, "excerpt": _excerpt(text)},
            ensure_ascii=False,
        ),
    )
    session.add(txn)
    session.flush()
    _link(session, evidence_id, "transaction", txn.id)
    return txn


def build_inventory(session: Session, evidence_id: int, text: str, fields: ExtractedFields, ocr_conf: float | None) -> InventoryMovement | None:
    if not fields.quantities:
        return None
    quantity = fields.quantities[0]
    lowered = text.lower()
    if re.search(r"stock\s*out|sold|sale|বিক্রয়", lowered):
        movement_type = "out"
    elif re.search(r"stock\s*in|received|purchase|ক্রয়", lowered):
        movement_type = "in"
    elif re.search(r"transfer", lowered):
        movement_type = "transfer"
    else:
        movement_type = "adjustment"
    product = _get_product(session, fields.products[0]) if fields.products else None
    movement = InventoryMovement(
        movement_code=_next_sequence(session, InventoryMovement, InventoryMovement.movement_code, "INV"),
        product_id=product.id if product else None,
        product_text=fields.products[0] if fields.products else None,
        brand=product.brand if product else None,
        model=product.model if product else None,
        quantity=quantity,
        stock_location=None,
        movement_type=movement_type,
        movement_date=_latest_date(fields),
        reference=fields.references[0] if fields.references else None,
        verification_status="unverified",
        confidence=_confidence(len(fields.quantities) + bool(fields.products), ocr_conf, 0.35),
        raw_json=json.dumps({"fields": fields.as_dict(), "excerpt": _excerpt(text)}, ensure_ascii=False),
    )
    session.add(movement)
    session.flush()
    _link(session, evidence_id, "inventory", movement.id)
    return movement


def build_imei_records(session: Session, evidence_id: int, text: str, fields: ExtractedFields, ocr_conf: float | None) -> list[IMEIRecord]:
    records: list[IMEIRecord] = []
    imeis = fields.imeis
    index = 0
    while index < len(imeis):
        imei1 = imeis[index]
        imei2 = imeis[index + 1] if index + 1 < len(imeis) else None
        index += 2 if imei2 else 1
        checksum = fields.imei_checksums.get(imei1)
        record = IMEIRecord(
            imei_code=_next_sequence(session, IMEIRecord, IMEIRecord.imei_code, "IMEI"),
            imei1=imei1,
            imei2=imei2,
            serial_number=fields.serials[0] if fields.serials else None,
            product_model=fields.products[0] if fields.products else None,
            checksum_valid=checksum,
            verification_status="unverified",
            confidence=_confidence(2, ocr_conf, 0.45),
            raw_json=json.dumps({"fields": fields.as_dict(), "excerpt": _excerpt(text)}, ensure_ascii=False),
        )
        session.add(record)
        session.flush()
        _link(session, evidence_id, "imei", record.id)
        records.append(record)
        if checksum is False:
            session.add(
                Discrepancy(
                    discrepancy_code=_next_sequence(session, Discrepancy, Discrepancy.discrepancy_code, "DSC"),
                    discrepancy_type="invalid_imei_checksum",
                    severity="medium",
                    description=f"IMEI {imei1} failed the Luhn checksum. It was retained for review, not discarded.",
                    record_type="imei",
                    record_id=record.id,
                    evidence_id=evidence_id,
                    details_json=json.dumps({"imei": imei1}),
                )
            )
            _queue(session, "record", record.id, evidence_id, f"IMEI {imei1} failed checksum validation", 60)
    return records


def detect_platform(text: str) -> str:
    lowered = text.lower()
    for platform, needle in (
        ("whatsapp", "whatsapp"), ("messenger", "messenger"), ("telegram", "telegram"),
        ("wechat", "wechat"), ("wechat", "微信"), ("viber", "viber"), ("imo", "imo"),
    ):
        if needle in lowered:
            return platform
    return "unknown"


def build_conversation(session: Session, evidence_id: int, text: str, fields: ExtractedFields, ocr_conf: float | None) -> Conversation | None:
    lines = [line for line in text.splitlines() if line.strip()]
    if not lines:
        return None
    participants = [name for name in (fields.customer_name, fields.supplier_name, fields.sender, fields.receiver) if name]
    conversation = Conversation(
        conversation_code=_next_sequence(session, Conversation, Conversation.conversation_code, "CONV"),
        platform=detect_platform(text),
        participants_json=json.dumps(participants, ensure_ascii=False),
        started_at=_latest_date(fields),
        related_customer_id=None,
        verification_status="unverified",
        confidence=_confidence(1, ocr_conf, 0.3),
    )
    session.add(conversation)
    session.flush()
    for index, line in enumerate(lines[:200]):
        sender = None
        content = line
        match = re.match(r"^([A-Z][\w .'\-]{1,30})\s*[:：]\s*(.+)$", line)
        if match:
            sender, content = match.group(1), match.group(2)
        session.add(
            ConversationMessage(
                conversation_id=conversation.id,
                message_index=index,
                sender=sender,
                content=content[:4000],
            )
        )
    _link(session, evidence_id, "conversation", conversation.id)
    return conversation


def reset_auto_records(session: Session, evidence_id: int) -> None:
    """Remove only unverified, single-evidence records previously generated by rules."""
    links = session.execute(
        select(EvidenceLink).where(
            EvidenceLink.evidence_id == evidence_id,
            EvidenceLink.created_by == "system",
        )
    ).scalars().all()
    model_map = {
        "sale": Sale, "purchase": Purchase, "transaction": Transaction,
        "inventory": InventoryMovement, "imei": IMEIRecord, "conversation": Conversation,
    }
    for link in links:
        model = model_map.get(link.record_type)
        if model is not None:
            record = session.get(model, link.record_id)
            if record is not None:
                other_links = session.execute(
                    select(func.count()).select_from(EvidenceLink).where(
                        EvidenceLink.record_type == link.record_type,
                        EvidenceLink.record_id == link.record_id,
                    )
                ).scalar_one()
                if other_links <= 1 and getattr(record, "verification_status", "unverified") != "verified":
                    session.delete(record)
        session.delete(link)
    session.flush()
    # Classifications and pending auto-queue items are regenerated.
    for classification in session.execute(
        select(DocumentClassification).where(
            DocumentClassification.evidence_id == evidence_id,
            DocumentClassification.reviewed.is_(False),
        )
    ).scalars():
        session.delete(classification)
    for item in session.execute(
        select(VerificationQueueItem).where(
            VerificationQueueItem.evidence_id == evidence_id,
            VerificationQueueItem.status == "pending",
        )
    ).scalars():
        session.delete(item)
    session.flush()


def build_records(session: Session, evidence, ocr_result, classifications, text: str) -> dict:
    """Create all records supported by one evidence file."""
    from app.classification.classifier import CATEGORIES, needs_review

    reset_auto_records(session, evidence.id)
    fields = extract_fields(text)
    reasons_by_category = {c.category: c.reasons for c in classifications}
    for item in classifications:
        session.add(
            DocumentClassification(
                evidence_id=evidence.id,
                category=item.category,
                confidence=item.confidence,
                is_primary=item.is_primary,
                reasons_json=json.dumps(item.reasons, ensure_ascii=False),
                method="rules",
            )
        )
    session.flush()

    categories = [c.category for c in classifications]
    primary = categories[0] if categories else "miscellaneous"
    created: list[str] = []
    ocr_conf = ocr_result.mean_confidence if ocr_result else None

    if primary in ("sales", "customer_invoices") or "sales" in categories:
        if build_sale(session, evidence.id, text, fields, ocr_conf):
            created.append("sale")
    if primary in ("purchases", "supplier_invoices") or "purchases" in categories:
        if build_purchase(session, evidence.id, text, fields, ocr_conf):
            created.append("purchase")
    if primary in ("payments", "bank_transfers", "mobile_financial_services") or any(
        c in categories for c in ("payments", "bank_transfers", "mobile_financial_services")
    ):
        if build_transaction(session, evidence.id, text, fields, ocr_conf):
            created.append("transaction")
    if primary in ("inventory", "stock_transfers") or "inventory" in categories:
        if build_inventory(session, evidence.id, text, fields, ocr_conf):
            created.append("inventory")
    if fields.imeis:
        if build_imei_records(session, evidence.id, text, fields, ocr_conf):
            created.append("imei")
    if primary == "conversations" or "conversations" in categories:
        if build_conversation(session, evidence.id, text, fields, ocr_conf):
            created.append("conversation")

    review, reason = needs_review(classifications, ocr_conf)
    if primary in ("refunds", "returns", "disputes"):
        review, reason = True, f"{primary} evidence requires manual verification"
    if not created:
        review, reason = True, reason or "No structured record could be extracted"
    if review:
        _queue(session, "evidence", evidence.id, evidence.id, reason, 80 if primary == "miscellaneous" else 50)

    session.flush()
    return {
        "categories": categories,
        "primary_category": primary,
        "records_created": created,
        "field_count": sum(
            1 for value in fields.as_dict().values() if value not in (None, [], {}, "")
        ),
        "fields": fields.as_dict(),
    }
