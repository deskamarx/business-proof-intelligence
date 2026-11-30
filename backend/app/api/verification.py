"""Verification workbench API.

The workbench is the human control point: extracted records are only trusted
after an explicit review.  Every action is written to the audit log and, where
relevant, to the record's original-values history.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import Pagination, client_ip
from app.database.engine import get_db
from app.models import (
    Discrepancy, EvidenceFile, EvidenceLink, EvidenceLink as Link,
    OCRResult, ReconciliationMatch, Sale, Purchase, Transaction,
    VerificationQueueItem,
)
from app.schemas import (
    DiscrepancyUpdateRequest, MatchActionRequest, VerificationActionRequest,
)
from app.services.audit import audit
from app.services.jobs import enqueue_processing, worker_manager
from app.services.records import TYPE_CONFIG, get_record, update_record
from app.services.serializers import evidence_summary, iso, safe_json

router = APIRouter(prefix="/api/verification", tags=["verification"])

LINK_TO_PLURAL = {config["link_type"]: plural for plural, config in TYPE_CONFIG.items()}
PLURAL_TO_LINK = {plural: config["link_type"] for plural, config in TYPE_CONFIG.items()}


def _record_for_item(db: Session, item: VerificationQueueItem) -> tuple[str | None, dict | None]:
    if item.item_type != "record":
        return None, None
    link = db.execute(
        select(EvidenceLink).where(EvidenceLink.record_id == item.item_id)
    ).scalars().first()
    if link is None:
        return None, None
    plural = LINK_TO_PLURAL.get(link.record_type)
    if plural is None:
        return None, None
    try:
        return plural, get_record(db, plural, item.item_id)
    except LookupError:
        return plural, None


def _queue_payload(db: Session, item: VerificationQueueItem) -> dict:
    evidence = db.get(EvidenceFile, item.evidence_id) if item.evidence_id else None
    record_type, record = _record_for_item(db, item)
    ocr_excerpt = None
    if evidence is not None:
        ocr = db.execute(
            select(OCRResult).where(
                OCRResult.evidence_id == evidence.id, OCRResult.is_current.is_(True)
            )
        ).scalars().first()
        if ocr and ocr.text:
            ocr_excerpt = ocr.text[:800]
    return {
        "id": item.id,
        "item_type": item.item_type,
        "item_id": item.item_id,
        "record_type": record_type,
        "reason": item.reason,
        "priority": item.priority,
        "status": item.status,
        "assigned_to": item.assigned_to,
        "resolution_note": item.resolution_note,
        "created_at": iso(item.created_at),
        "resolved_at": iso(item.resolved_at),
        "evidence": evidence_summary(evidence) if evidence else None,
        "record": record,
        "ocr_excerpt": ocr_excerpt,
    }


def _resolve(item: VerificationQueueItem, note: str) -> None:
    item.status = "resolved"
    item.resolved_at = datetime.now(timezone.utc)
    item.resolution_note = note[:1000]


@router.get("/queue")
def queue(
    db: Session = Depends(get_db),
    pagination: Pagination = Depends(),
    status: str = Query("pending"),
    item_type: str | None = None,
    reason: str | None = None,
    sort: str = "priority",
):
    stmt = select(VerificationQueueItem)
    if status and status != "all":
        stmt = stmt.where(VerificationQueueItem.status == status)
    if item_type:
        stmt = stmt.where(VerificationQueueItem.item_type == item_type)
    if reason:
        stmt = stmt.where(VerificationQueueItem.reason.ilike(f"%{reason}%"))
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    order = (
        (VerificationQueueItem.priority.asc(), VerificationQueueItem.id.asc())
        if sort == "priority"
        else (VerificationQueueItem.id.desc(),)
    )
    items = db.execute(
        stmt.order_by(*order).offset((pagination.page - 1) * pagination.size).limit(pagination.size)
    ).scalars().all()
    return {
        "items": [_queue_payload(db, item) for item in items],
        "total": total,
        "page": pagination.page,
        "size": pagination.size,
        "pages": max(1, (total + pagination.size - 1) // pagination.size),
    }


@router.get("/next")
def next_item(db: Session = Depends(get_db), after_id: int = 0):
    item = db.execute(
        select(VerificationQueueItem)
        .where(
            VerificationQueueItem.status == "pending",
            VerificationQueueItem.id > after_id,
        )
        .order_by(VerificationQueueItem.priority, VerificationQueueItem.id)
        .limit(1)
    ).scalars().first()
    if item is None:
        item = db.execute(
            select(VerificationQueueItem)
            .where(VerificationQueueItem.status == "pending")
            .order_by(VerificationQueueItem.priority, VerificationQueueItem.id)
            .limit(1)
        ).scalars().first()
    if item is None:
        return {"item": None, "remaining": 0}
    remaining = int(db.execute(
        select(func.count()).select_from(VerificationQueueItem).where(
            VerificationQueueItem.status == "pending"
        )
    ).scalar_one())
    return {"item": _queue_payload(db, item), "remaining": remaining}


@router.get("/queue/{item_id}")
def queue_detail(item_id: int, db: Session = Depends(get_db)):
    item = db.get(VerificationQueueItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Queue item not found")
    return _queue_payload(db, item)


@router.get("/stats")
def stats(db: Session = Depends(get_db)):
    counts = dict(db.execute(
        select(VerificationQueueItem.status, func.count()).group_by(VerificationQueueItem.status)
    ).all())
    by_type = dict(db.execute(
        select(VerificationQueueItem.item_type, func.count())
        .where(VerificationQueueItem.status == "pending")
        .group_by(VerificationQueueItem.item_type)
    ).all())
    record_status: dict[str, dict[str, int]] = {}
    for plural, config in TYPE_CONFIG.items():
        rows = db.execute(
            select(config["model"].verification_status, func.count())
            .group_by(config["model"].verification_status)
        ).all()
        record_status[plural] = {status or "unverified": int(count) for status, count in rows}
    return {
        "queue": {status: int(count) for status, count in counts.items()},
        "queue_by_type": {key: int(value) for key, value in by_type.items()},
        "records": record_status,
        "proposed_matches": int(db.execute(
            select(func.count()).select_from(ReconciliationMatch).where(
                ReconciliationMatch.status == "proposed"
            )
        ).scalar_one()),
        "open_discrepancies": int(db.execute(
            select(func.count()).select_from(Discrepancy).where(Discrepancy.status == "open")
        ).scalar_one()),
        "unreadable_evidence": int(db.execute(
            select(func.count()).select_from(EvidenceFile).where(EvidenceFile.readable.is_(False))
        ).scalar_one()),
    }


@router.post("/queue/{item_id}/action")
def act_on_item(
    item_id: int,
    payload: VerificationActionRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    item = db.get(VerificationQueueItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Queue item not found")
    evidence = db.get(EvidenceFile, item.evidence_id) if item.evidence_id else None
    detected_type, _ = _record_for_item(db, item)
    record_type = payload.record_type or detected_type
    note = payload.notes or ""
    action = payload.action

    if action in ("approve", "reject", "dispute"):
        target_status = {"approve": "verified", "reject": "rejected", "dispute": "disputed"}[action]
        if item.item_type == "record":
            if record_type is None:
                raise HTTPException(status_code=400, detail="Cannot determine record type for this queue item")
            changes: dict[str, Any] = {"verification_status": target_status}
            if note:
                changes["notes"] = note
            try:
                updated = update_record(
                    db, record_type, item.item_id, changes, ip_address=client_ip(request)
                )
            except LookupError:
                raise HTTPException(status_code=404, detail="Linked record no longer exists")
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc))
            _resolve(item, f"{action} via workbench: {note}".strip(": "))
            db.commit()
            return {"item": _queue_payload(db, item), "record": updated}
        if evidence is None:
            raise HTTPException(status_code=400, detail="Queue item has no evidence")
        evidence.verification_status = target_status
        if note:
            evidence.notes = ((evidence.notes or "") + "\n" + note).strip()
        audit(db, action, "evidence", evidence.proof_id, after={"status": target_status},
              ip_address=client_ip(request))
        _resolve(item, f"{action} via workbench: {note}".strip(": "))
        db.commit()
        return {"item": _queue_payload(db, item), "evidence": evidence_summary(evidence)}

    if action == "edit":
        if record_type is None or payload.changes is None:
            raise HTTPException(status_code=400, detail="Edit requires record_type and changes")
        try:
            updated = update_record(
                db, record_type, item.item_id, payload.changes,
                ip_address=client_ip(request),
            )
        except LookupError:
            raise HTTPException(status_code=404, detail="Linked record no longer exists")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        if note:
            updated = update_record(
                db, record_type, item.item_id, {"notes": note},
                ip_address=client_ip(request),
            )
        if payload.changes.get("verification_status") in ("verified", "rejected", "disputed"):
            _resolve(item, f"edited and marked {payload.changes['verification_status']}")
        db.commit()
        return {"item": _queue_payload(db, item), "record": updated}

    if action == "unreadable":
        if evidence is None:
            raise HTTPException(status_code=400, detail="Queue item has no evidence")
        evidence.readable = False
        evidence.verification_status = "disputed"
        if note:
            evidence.notes = ((evidence.notes or "") + "\n" + note).strip()
        audit(db, "mark_unreadable", "evidence", evidence.proof_id, ip_address=client_ip(request))
        _resolve(item, note or "Marked unreadable; values left unverified")
        db.commit()
        return {"item": _queue_payload(db, item), "evidence": evidence_summary(evidence)}

    if action == "duplicate":
        if evidence is None or not payload.duplicate_of_proof:
            raise HTTPException(status_code=400, detail="Duplicate action requires evidence and duplicate_of_proof")
        original = db.execute(
            select(EvidenceFile).where(EvidenceFile.proof_id == payload.duplicate_of_proof.strip())
        ).scalars().first()
        if original is None:
            raise HTTPException(status_code=404, detail="Original proof ID not found")
        if original.id == evidence.id:
            raise HTTPException(status_code=400, detail="Evidence cannot be a duplicate of itself")
        evidence.is_visual_duplicate = True
        evidence.duplicate_of_id = original.id
        evidence.duplicate_distance = None
        if note:
            evidence.notes = ((evidence.notes or "") + "\n" + note).strip()
        audit(db, "mark_duplicate", "evidence", evidence.proof_id,
              after={"duplicate_of": original.proof_id}, ip_address=client_ip(request))
        _resolve(item, f"Marked duplicate of {original.proof_id}")
        db.commit()
        return {"item": _queue_payload(db, item), "evidence": evidence_summary(evidence)}

    if action == "link":
        if evidence is None or not payload.link_record_type or payload.link_record_id is None:
            raise HTTPException(status_code=400, detail="Link requires evidence, link_record_type and link_record_id")
        link_type = payload.link_record_type
        plural = LINK_TO_PLURAL.get(link_type)
        if plural is None and link_type in PLURAL_TO_LINK:
            link_type, plural = PLURAL_TO_LINK[link_type], link_type
        if plural is None:
            raise HTTPException(status_code=400, detail=f"Unsupported record type: {payload.link_record_type}")
        try:
            get_record(db, plural, payload.link_record_id)
        except LookupError:
            raise HTTPException(status_code=404, detail="Target record not found")
        existing = db.execute(
            select(EvidenceLink).where(
                EvidenceLink.evidence_id == evidence.id,
                EvidenceLink.record_type == link_type,
                EvidenceLink.record_id == payload.link_record_id,
                EvidenceLink.role == "supports",
            )
        ).scalars().first()
        if existing is None:
            db.add(EvidenceLink(
                evidence_id=evidence.id, record_type=link_type,
                record_id=payload.link_record_id, role="supports", created_by="local-user",
            ))
            audit(db, "link", "evidence", evidence.proof_id,
                  after={"record_type": link_type, "record_id": payload.link_record_id},
                  ip_address=client_ip(request))
        db.commit()
        return {"item": _queue_payload(db, item), "linked": True}

    if action == "note":
        if note:
            if evidence is not None:
                evidence.notes = ((evidence.notes or "") + "\n" + note).strip()
            else:
                item.resolution_note = note
        db.commit()
        return {"item": _queue_payload(db, item)}

    if action == "reprocess":
        if evidence is None:
            raise HTTPException(status_code=400, detail="Queue item has no evidence")
        enqueue_processing(
            [evidence.id], force=True, include_processed=True,
            engine=payload.engine, language=payload.language,
        )
        worker_manager.start()
        _resolve(item, note or "Reprocessing requested")
        db.commit()
        return {"item": _queue_payload(db, item), "worker": worker_manager.status()}

    raise HTTPException(status_code=400, detail=f"Unsupported action: {action}")


@router.post("/queue/{item_id}/resolve")
def resolve_item(item_id: int, request: Request, db: Session = Depends(get_db), note: str = ""):
    item = db.get(VerificationQueueItem, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Queue item not found")
    _resolve(item, note or "Resolved manually")
    audit(db, "resolve_queue_item", "verification_queue", item_id, ip_address=client_ip(request))
    db.commit()
    return _queue_payload(db, item)


# ------------------------------------------------------------ matches
@router.get("/matches")
def matches(
    db: Session = Depends(get_db),
    pagination: Pagination = Depends(),
    status: str = Query("proposed"),
    match_type: str | None = None,
):
    stmt = select(ReconciliationMatch)
    if status and status != "all":
        stmt = stmt.where(ReconciliationMatch.status == status)
    if match_type:
        stmt = stmt.where(ReconciliationMatch.match_type == match_type)
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(ReconciliationMatch.score.desc(), ReconciliationMatch.id)
        .offset((pagination.page - 1) * pagination.size).limit(pagination.size)
    ).scalars().all()
    items = []
    for match in rows:
        left = _side_payload(db, match.left_type, match.left_id)
        right = _side_payload(db, match.right_type, match.right_id)
        items.append({
            "id": match.id, "code": match.match_code, "type": match.match_type,
            "score": match.score, "status": match.status,
            "criteria": safe_json(match.criteria_json),
            "reviewed_at": iso(match.reviewed_at), "notes": match.notes,
            "created_at": iso(match.created_at),
            "left": left, "right": right,
        })
    return {"items": items, "total": total, "page": pagination.page, "size": pagination.size,
            "pages": max(1, (total + pagination.size - 1) // pagination.size)}


def _side_payload(db: Session, side_type: str, side_id: int) -> dict:
    plural = LINK_TO_PLURAL.get(side_type, side_type if side_type.endswith("s") else f"{side_type}s")
    try:
        record = get_record(db, plural, side_id)
        return {"type": side_type, "id": side_id, "record": record}
    except (KeyError, LookupError):
        return {"type": side_type, "id": side_id, "record": None}


@router.post("/matches/run")
def run_reconciliation(db: Session = Depends(get_db)):
    from app.reconciliation.matcher import run_matching

    result = run_matching(db)
    db.commit()
    return result


@router.post("/matches/{match_id}/approve")
def approve_match(
    match_id: int, payload: MatchActionRequest, request: Request, db: Session = Depends(get_db)
):
    match = db.get(ReconciliationMatch, match_id)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found")
    if match.status == "approved":
        return {"status": "already_approved", "id": match.id}
    match.status = "approved"
    match.reviewed_at = datetime.now(timezone.utc)
    match.reviewed_by = "local-user"
    match.notes = payload.notes
    # An approved payment link is an explicit human confirmation.
    if match.match_type == "payment_to_sale":
        sale = db.get(Sale, match.right_id)
        if sale is not None:
            sale.payment_status = "paid"
            sale.verified_at = sale.verified_at or datetime.now(timezone.utc)
            sale.verified_by = sale.verified_by or "local-user"
    elif match.match_type == "payment_to_purchase":
        purchase = db.get(Purchase, match.right_id)
        if purchase is not None:
            purchase.verified_at = purchase.verified_at or datetime.now(timezone.utc)
            purchase.verified_by = purchase.verified_by or "local-user"
    audit(db, "approve_match", "reconciliation_match", match.match_code,
          after={"status": "approved"}, ip_address=client_ip(request))
    db.commit()
    return {"status": "approved", "id": match.id}


@router.post("/matches/{match_id}/reject")
def reject_match(
    match_id: int, payload: MatchActionRequest, request: Request, db: Session = Depends(get_db)
):
    match = db.get(ReconciliationMatch, match_id)
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found")
    match.status = "rejected"
    match.reviewed_at = datetime.now(timezone.utc)
    match.reviewed_by = "local-user"
    match.notes = payload.notes
    audit(db, "reject_match", "reconciliation_match", match.match_code,
          after={"status": "rejected"}, ip_address=client_ip(request))
    db.commit()
    return {"status": "rejected", "id": match.id}


# ------------------------------------------------------ discrepancies
@router.get("/discrepancies")
def discrepancies(
    db: Session = Depends(get_db),
    pagination: Pagination = Depends(),
    status: str = Query("open"),
    severity: str | None = None,
):
    stmt = select(Discrepancy)
    if status and status != "all":
        stmt = stmt.where(Discrepancy.status == status)
    if severity:
        stmt = stmt.where(Discrepancy.severity == severity)
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(Discrepancy.id.desc())
        .offset((pagination.page - 1) * pagination.size).limit(pagination.size)
    ).scalars().all()
    evidence_ids = {row.evidence_id for row in rows if row.evidence_id}
    evidence_map = {}
    if evidence_ids:
        evidence_map = {
            evidence.id: evidence
            for evidence in db.execute(
                select(EvidenceFile).where(EvidenceFile.id.in_(evidence_ids))
            ).scalars()
        }
    return {
        "items": [
            {
                "id": row.id, "code": row.discrepancy_code, "type": row.discrepancy_type,
                "severity": row.severity, "description": row.description,
                "record_type": row.record_type, "record_id": row.record_id,
                "status": row.status, "details": safe_json(row.details_json),
                "evidence": evidence_summary(evidence_map[row.evidence_id])
                if row.evidence_id and row.evidence_id in evidence_map else None,
                "created_at": iso(row.created_at), "resolved_at": iso(row.resolved_at),
            }
            for row in rows
        ],
        "total": total, "page": pagination.page, "size": pagination.size,
        "pages": max(1, (total + pagination.size - 1) // pagination.size),
    }


@router.patch("/discrepancies/{discrepancy_id}")
def update_discrepancy(
    discrepancy_id: int,
    payload: DiscrepancyUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    discrepancy = db.get(Discrepancy, discrepancy_id)
    if discrepancy is None:
        raise HTTPException(status_code=404, detail="Discrepancy not found")
    discrepancy.status = payload.status
    if payload.status in ("resolved", "ignored"):
        discrepancy.resolved_at = datetime.now(timezone.utc)
    if payload.notes:
        details = safe_json(discrepancy.details_json)
        details["resolution_note"] = payload.notes
        discrepancy.details_json = json.dumps(details, ensure_ascii=False)
    audit(db, "update_discrepancy", "discrepancy", discrepancy.discrepancy_code,
          after={"status": payload.status, "notes": payload.notes}, ip_address=client_ip(request))
    db.commit()
    return {"status": discrepancy.status, "id": discrepancy.id}
