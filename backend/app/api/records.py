"""Business record listing and editing."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.engine import get_db
from app.models import (
    Customer, IMEIRecord, InventoryMovement, Product, Purchase, Sale, Supplier, Transaction,
    Conversation, VerificationQueueItem,
)
from app.schemas import RecordUpdateRequest, VerifyRequest
from app.services.audit import audit
from app.services.records import (
    TYPE_CONFIG, get_record, list_records, reject_record, update_record,
)
from app.services.serializers import iso
from app.api.deps import Pagination, client_ip

router = APIRouter(prefix="/api/records", tags=["records"])


@router.get("/{record_type}")
def list_type(
    record_type: str,
    db: Session = Depends(get_db),
    pagination: Pagination = Depends(),
    q: str | None = None,
    verification_status: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    amount_min: str | None = None,
    amount_max: str | None = None,
    source_zip: str | None = None,
    proof_id: str | None = None,
    sort: str | None = None,
    order: str = "desc",
):
    if record_type not in TYPE_CONFIG:
        raise HTTPException(status_code=404, detail=f"Unknown record type: {record_type}")
    return list_records(
        db, record_type,
        {
            "q": q, "verification_status": verification_status, "date_from": date_from,
            "date_to": date_to, "amount_min": amount_min, "amount_max": amount_max,
            "source_zip": source_zip, "proof_id": proof_id, "sort": sort, "order": order,
        },
        pagination.page, pagination.size,
    )


@router.get("/master/summary")
def master_summary(db: Session = Depends(get_db)):
    counts = {}
    for name, config in TYPE_CONFIG.items():
        counts[name] = int(db.execute(select(func.count()).select_from(config["model"])).scalar_one())
    verification = {}
    for model in (Sale, Purchase, Transaction, InventoryMovement, IMEIRecord, Customer, Supplier):
        rows = db.execute(
            select(model.verification_status, func.count()).group_by(model.verification_status)
        ).all()
        for status, count in rows:
            verification[status or "unverified"] = verification.get(status or "unverified", 0) + int(count)
    return {
        "counts": counts,
        "verification": verification,
        "types": [
            {"key": key, "code_field": config["code"], "link_type": config["link_type"]}
            for key, config in TYPE_CONFIG.items()
        ],
    }


@router.get("/{record_type}/{record_id}")
def detail(record_type: str, record_id: int, db: Session = Depends(get_db)):
    try:
        return get_record(db, record_type, record_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown record type: {record_type}")
    except LookupError:
        raise HTTPException(status_code=404, detail="Record not found")


@router.patch("/{record_type}/{record_id}")
def edit(
    record_type: str,
    record_id: int,
    payload: RecordUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    try:
        result = update_record(db, record_type, record_id, payload.changes, ip_address=client_ip(request))
        db.commit()
        _resolve_queue(db, record_type, record_id)
        return result
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown record type: {record_type}")
    except LookupError:
        raise HTTPException(status_code=404, detail="Record not found")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/{record_type}/{record_id}/verify")
def verify(
    record_type: str,
    record_id: int,
    payload: VerifyRequest,
    request: Request,
    db: Session = Depends(get_db),
    approve: bool = True,
):
    try:
        if approve:
            result = update_record(db, record_type, record_id, {"verification_status": "verified", "notes": payload.notes} if payload.notes else {"verification_status": "verified"}, ip_address=client_ip(request))
        else:
            result = reject_record(db, record_type, record_id)
        db.commit()
        _resolve_queue(db, record_type, record_id)
        return result
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown record type: {record_type}")
    except LookupError:
        raise HTTPException(status_code=404, detail="Record not found")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


def _resolve_queue(db: Session, record_type: str, record_id: int) -> None:
    link_type = TYPE_CONFIG.get(record_type, {}).get("link_type")
    if not link_type:
        return
    for item in db.execute(
        select(VerificationQueueItem).where(
            VerificationQueueItem.item_type == "record",
            VerificationQueueItem.item_id == record_id,
            VerificationQueueItem.status == "pending",
        )
    ).scalars():
        item.status = "resolved"
        item.resolution_note = "Record reviewed"
    db.commit()
