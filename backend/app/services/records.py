"""Generic list/detail/update service for business records."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Optional

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.core.money import CURRENCY_MINOR_UNITS, DEFAULT_CURRENCY, to_minor
from app.models import (
    Conversation, ConversationMessage, Customer, EvidenceFile, EvidenceLink, IMEIRecord,
    InventoryMovement, Product, Purchase, Sale, Supplier, Transaction,
)
from app.services.audit import audit
from app.services.serializers import iso, links_for, links_for_many, money, safe_json


def _sale_dict(item: Sale) -> dict:
    return {
        "id": item.id, "code": item.sale_code, "date": iso(item.sale_date),
        "invoice_number": item.invoice_number, "customer_id": item.customer_id,
        "customer_name": item.customer_name, "product": item.product_text,
        "model": item.model, "variant": item.variant, "quantity": item.quantity,
        "unit_price_minor": item.unit_price_minor, "discount_minor": item.discount_minor,
        "total_minor": item.total_minor, "currency": item.currency,
        "payment_status": item.payment_status, "verification_status": item.verification_status,
        "confidence": item.confidence, "notes": item.notes,
        "created_at": iso(item.created_at), "verified_at": iso(item.verified_at),
    }


def _purchase_dict(item: Purchase) -> dict:
    return {
        "id": item.id, "code": item.purchase_code, "date": iso(item.purchase_date),
        "invoice_number": item.invoice_number, "supplier_id": item.supplier_id,
        "supplier_name": item.supplier_name, "product": item.product_text,
        "model": item.model, "quantity": item.quantity,
        "unit_cost_minor": item.unit_cost_minor, "total_minor": item.total_minor,
        "currency": item.currency, "verification_status": item.verification_status,
        "confidence": item.confidence, "notes": item.notes,
        "created_at": iso(item.created_at), "verified_at": iso(item.verified_at),
    }


def _transaction_dict(item: Transaction) -> dict:
    return {
        "id": item.id, "code": item.txn_code, "date": iso(item.txn_date),
        "time": item.txn_time, "sender": item.sender, "receiver": item.receiver,
        "amount_minor": item.amount_minor, "currency": item.currency, "method": item.method,
        "reference_number": item.reference_number, "account_description": item.account_description,
        "txn_status": item.txn_status, "direction": item.direction,
        "verification_status": item.verification_status, "confidence": item.confidence,
        "notes": item.notes, "created_at": iso(item.created_at), "verified_at": iso(item.verified_at),
    }


def _inventory_dict(item: InventoryMovement) -> dict:
    return {
        "id": item.id, "code": item.movement_code, "product": item.product_text,
        "brand": item.brand, "model": item.model, "variant": item.variant, "color": item.color,
        "quantity": item.quantity, "stock_location": item.stock_location,
        "movement_type": item.movement_type, "date": iso(item.movement_date),
        "reference": item.reference, "verification_status": item.verification_status,
        "confidence": item.confidence, "notes": item.notes, "created_at": iso(item.created_at),
    }


def _imei_dict(item: IMEIRecord) -> dict:
    return {
        "id": item.id, "code": item.imei_code, "imei1": item.imei1, "imei2": item.imei2,
        "serial_number": item.serial_number, "product_model": item.product_model,
        "invoice_reference": item.invoice_reference, "stock_status": item.stock_status,
        "transaction_reference": item.transaction_reference, "checksum_valid": item.checksum_valid,
        "verification_status": item.verification_status, "confidence": item.confidence,
        "notes": item.notes, "created_at": iso(item.created_at),
    }


def _customer_dict(item: Customer) -> dict:
    return {
        "id": item.id, "code": item.customer_code, "name": item.name, "phone": item.phone,
        "address": item.address, "business_identifier": item.business_identifier,
        "verification_status": item.verification_status, "confidence": item.confidence,
        "notes": item.notes, "created_at": iso(item.created_at),
    }


def _supplier_dict(item: Supplier) -> dict:
    return {
        "id": item.id, "code": item.supplier_code, "name": item.name, "phone": item.phone,
        "address": item.address, "business_identifier": item.business_identifier,
        "verification_status": item.verification_status, "confidence": item.confidence,
        "notes": item.notes, "created_at": iso(item.created_at),
    }


def _conversation_dict(item: Conversation) -> dict:
    return {
        "id": item.id, "code": item.conversation_code, "platform": item.platform,
        "participants": safe_json(item.participants_json).get("value", []),
        "started_at": iso(item.started_at), "verification_status": item.verification_status,
        "confidence": item.confidence, "notes": item.notes, "created_at": iso(item.created_at),
    }


def _product_dict(item: Product) -> dict:
    return {
        "id": item.id, "code": item.product_code, "name": item.name, "brand": item.brand,
        "model": item.model, "variant": item.variant, "color": item.color,
        "category": item.category, "default_price_minor": item.default_price_minor,
        "currency": item.currency, "verification_status": item.verification_status,
        "created_at": iso(item.created_at),
    }


MONEY_ALIASES = {
    "total": "total_minor",
    "amount": "amount_minor",
    "unit_price": "unit_price_minor",
    "unit_cost": "unit_cost_minor",
    "discount": "discount_minor",
    "default_price": "default_price_minor",
}

TYPE_CONFIG: dict[str, dict] = {
    "sales": {
        "model": Sale, "link_type": "sale", "code": "sale_code", "date": "sale_date", "amount": "total_minor",
        "search": [Sale.sale_code, Sale.invoice_number, Sale.customer_name, Sale.product_text, Sale.model],
        "serializer": _sale_dict,
        "editable": {"sale_date", "invoice_number", "customer_name", "product_text", "model", "variant",
                     "quantity", "unit_price_minor", "discount_minor", "total_minor", "currency",
                     "payment_status", "verification_status", "notes"},
    },
    "purchases": {
        "model": Purchase, "link_type": "purchase", "code": "purchase_code", "date": "purchase_date", "amount": "total_minor",
        "search": [Purchase.purchase_code, Purchase.invoice_number, Purchase.supplier_name, Purchase.product_text, Purchase.model],
        "serializer": _purchase_dict,
        "editable": {"purchase_date", "invoice_number", "supplier_name", "product_text", "model",
                     "quantity", "unit_cost_minor", "total_minor", "currency", "verification_status", "notes"},
    },
    "transactions": {
        "model": Transaction, "link_type": "transaction", "code": "txn_code", "date": "txn_date", "amount": "amount_minor",
        "search": [Transaction.txn_code, Transaction.reference_number, Transaction.sender,
                   Transaction.receiver, Transaction.method, Transaction.account_description],
        "serializer": _transaction_dict,
        "editable": {"txn_date", "txn_time", "sender", "receiver", "amount_minor", "currency", "method",
                     "reference_number", "account_description", "txn_status", "direction",
                     "verification_status", "notes"},
    },
    "inventory": {
        "model": InventoryMovement, "link_type": "inventory", "code": "movement_code", "date": "movement_date", "amount": None,
        "search": [InventoryMovement.movement_code, InventoryMovement.product_text, InventoryMovement.model,
                   InventoryMovement.reference, InventoryMovement.stock_location],
        "serializer": _inventory_dict,
        "editable": {"product_text", "brand", "model", "variant", "color", "quantity", "stock_location",
                     "movement_type", "movement_date", "reference", "verification_status", "notes"},
    },
    "imei": {
        "model": IMEIRecord, "link_type": "imei", "code": "imei_code", "date": None, "amount": None,
        "search": [IMEIRecord.imei_code, IMEIRecord.imei1, IMEIRecord.imei2, IMEIRecord.serial_number,
                   IMEIRecord.product_model, IMEIRecord.invoice_reference],
        "serializer": _imei_dict,
        "editable": {"imei1", "imei2", "serial_number", "product_model", "invoice_reference",
                     "stock_status", "transaction_reference", "verification_status", "notes"},
    },
    "customers": {
        "model": Customer, "link_type": "customer", "code": "customer_code", "date": None, "amount": None,
        "search": [Customer.customer_code, Customer.name, Customer.phone, Customer.business_identifier],
        "serializer": _customer_dict,
        "editable": {"name", "phone", "address", "business_identifier", "verification_status", "notes"},
    },
    "suppliers": {
        "model": Supplier, "link_type": "supplier", "code": "supplier_code", "date": None, "amount": None,
        "search": [Supplier.supplier_code, Supplier.name, Supplier.phone, Supplier.business_identifier],
        "serializer": _supplier_dict,
        "editable": {"name", "phone", "address", "business_identifier", "verification_status", "notes"},
    },
    "conversations": {
        "model": Conversation, "link_type": "conversation", "code": "conversation_code", "date": "started_at", "amount": None,
        "search": [Conversation.conversation_code, Conversation.platform, Conversation.participants_json],
        "serializer": _conversation_dict,
        "editable": {"platform", "verification_status", "notes"},
    },
    "products": {
        "model": Product, "link_type": "product", "code": "product_code", "date": None, "amount": "default_price_minor",
        "search": [Product.product_code, Product.name, Product.brand, Product.model, Product.variant],
        "serializer": _product_dict,
        "editable": {"name", "brand", "model", "variant", "color", "category", "default_price_minor",
                     "currency", "verification_status"},
    },
}


def _apply_filters(stmt: Select, model, config: dict, params: dict) -> Select:
    q = (params.get("q") or "").strip()
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(*[column.ilike(like) for column in config["search"]]))
    status = params.get("verification_status")
    if status and hasattr(model, "verification_status"):
        stmt = stmt.where(model.verification_status == status)
    if params.get("date_from") and config.get("date"):
        column = getattr(model, config["date"])
        stmt = stmt.where(column >= datetime.fromisoformat(params["date_from"]))
    if params.get("date_to") and config.get("date"):
        column = getattr(model, config["date"])
        stmt = stmt.where(column <= datetime.fromisoformat(params["date_to"] + "T23:59:59"))
    if config.get("amount"):
        column = getattr(model, config["amount"])
        if params.get("amount_min") not in (None, ""):
            stmt = stmt.where(column >= int(Decimal(str(params["amount_min"])) * 100))
        if params.get("amount_max") not in (None, ""):
            stmt = stmt.where(column <= int(Decimal(str(params["amount_max"])) * 100))
    if params.get("source_zip"):
        stmt = stmt.where(
            model.id.in_(
                select(EvidenceLink.record_id).join(
                    EvidenceFile, EvidenceLink.evidence_id == EvidenceFile.id
                ).where(
                    EvidenceLink.record_type == config["link_type"],
                    EvidenceFile.archive_name.ilike(f"%{params['source_zip']}%"),
                )
            )
        )
    if params.get("proof_id"):
        stmt = stmt.where(
            model.id.in_(
                select(EvidenceLink.record_id).join(
                    EvidenceFile, EvidenceLink.evidence_id == EvidenceFile.id
                ).where(
                    EvidenceLink.record_type == config["link_type"],
                    EvidenceFile.proof_id == params["proof_id"],
                )
            )
        )
    return stmt


def list_records(session: Session, record_type: str, params: dict, page: int, size: int) -> dict:
    config = TYPE_CONFIG.get(record_type)
    if config is None:
        raise KeyError(record_type)
    model = config["model"]
    params = {**params, "_type": record_type}
    stmt = select(model)
    stmt = _apply_filters(stmt, model, config, params)
    total = int(session.execute(
        select(func.count()).select_from(stmt.subquery())
    ).scalar_one())
    date_column = getattr(model, config["date"]) if config.get("date") else None
    sort = params.get("sort") or ("date" if date_column is not None else "id")
    descending = (params.get("order") or "desc").lower() == "desc"
    if sort == "date" and date_column is not None:
        order_column = date_column
    elif sort == "amount" and config.get("amount"):
        order_column = getattr(model, config["amount"])
    elif sort == "id":
        order_column = model.id
    else:
        order_column = getattr(model, config["code"])
    stmt = stmt.order_by(order_column.desc().nullslast() if descending else order_column.asc().nullsfirst())
    stmt = stmt.offset((page - 1) * size).limit(size)
    items = session.execute(stmt).scalars().all()
    links = links_for_many(session, record_type, [item.id for item in items])
    serializer = config["serializer"]
    output = []
    for item in items:
        data = serializer(item)
        data["proofs"] = links.get(item.id, [])
        output.append(data)
    return {
        "items": output, "total": total, "page": page, "size": size,
        "pages": max(1, (total + size - 1) // size),
    }


def get_record(session: Session, record_type: str, record_id: int) -> dict:
    config = TYPE_CONFIG.get(record_type)
    if config is None:
        raise KeyError(record_type)
    item = session.get(config["model"], record_id)
    if item is None:
        raise LookupError("Record not found")
    data = config["serializer"](item)
    data["proofs"] = links_for(session, record_type, record_id)
    data["raw"] = safe_json(getattr(item, "raw_json", None))
    data["original_values"] = safe_json(getattr(item, "original_values_json", None))
    if record_type == "conversations":
        messages = session.execute(
            select(ConversationMessage).where(ConversationMessage.conversation_id == record_id)
            .order_by(ConversationMessage.message_index)
        ).scalars().all()
        data["messages"] = [
            {"index": m.message_index, "sender": m.sender, "content": m.content,
             "message_at": iso(m.message_at)}
            for m in messages
        ]
    return data


def _coerce(field: str, value: Any, current: Any, currency: str) -> Any:
    if value is None:
        return None
    if field.endswith("_minor"):
        if isinstance(value, (int, float)):
            return int(round(float(value) * 100))
        try:
            return to_minor(Decimal(str(value)), currency)
        except (InvalidOperation, ValueError) as exc:
            raise ValueError(f"Invalid amount for {field}: {value}") from exc
    if field in ("sale_date", "purchase_date", "txn_date", "movement_date", "started_at"):
        if not value:
            return None
        return datetime.fromisoformat(str(value))
    if field in ("quantity",):
        return int(value)
    if field == "verification_status":
        allowed = {"unverified", "verified", "disputed", "rejected"}
        if value not in allowed:
            raise ValueError(f"Invalid verification status: {value}")
    return value


def update_record(
    session: Session,
    record_type: str,
    record_id: int,
    changes: dict,
    actor: str = "local-user",
    ip_address: str | None = None,
) -> dict:
    config = TYPE_CONFIG.get(record_type)
    if config is None:
        raise KeyError(record_type)
    item = session.get(config["model"], record_id)
    if item is None:
        raise LookupError("Record not found")
    changes = {MONEY_ALIASES.get(key, key): value for key, value in changes.items()}
    editable = config["editable"]
    unknown = set(changes) - editable
    if unknown:
        raise ValueError(f"Fields not editable: {', '.join(sorted(unknown))}")
    before = config["serializer"](item)
    original = safe_json(getattr(item, "original_values_json", None))
    for field, value in changes.items():
        if not hasattr(item, field):
            raise ValueError(f"Unknown field {field}")
        current = getattr(item, field)
        coerced = _coerce(field, value, current, getattr(item, "currency", DEFAULT_CURRENCY))
        if coerced != current:
            original.setdefault(field, getattr(item, field).isoformat() if hasattr(getattr(item, field), "isoformat") else getattr(item, field))
            setattr(item, field, coerced)
    item.original_values_json = __import__("json").dumps(original, ensure_ascii=False, default=str)
    if changes.get("verification_status") == "verified":
        item.verified_at = datetime.now(timezone.utc)
        item.verified_by = actor
    after = config["serializer"](item)
    audit(session, "update", record_type, record_id, before=before, after=after, actor=actor, ip_address=ip_address)
    session.flush()
    return get_record(session, record_type, record_id)


def approve_record(session: Session, record_type: str, record_id: int, actor: str = "local-user") -> dict:
    return update_record(session, record_type, record_id, {"verification_status": "verified"}, actor=actor)


def reject_record(session: Session, record_type: str, record_id: int, actor: str = "local-user") -> dict:
    return update_record(session, record_type, record_id, {"verification_status": "rejected"}, actor=actor)
