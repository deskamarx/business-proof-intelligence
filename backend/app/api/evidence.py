"""Evidence Explorer API: listing, detail, images, links and review."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database.engine import get_db
from app.models import (
    DocumentClassification, EvidenceFile, EvidenceLink, OCRBlock, OCRResult,
    ReconciliationMatch, VerificationQueueItem,
)
from app.schemas import DuplicateRequest, EvidenceUpdateRequest, LinkRequest, ProcessRequest, VerifyRequest
from app.services.audit import audit
from app.services.jobs import enqueue_processing, worker_manager
from app.services.records import TYPE_CONFIG, get_record
from app.services.serializers import evidence_summary, iso, links_for, safe_json
from app.api.deps import Pagination, client_ip

router = APIRouter(prefix="/api/evidence", tags=["evidence"])

LINK_TO_PLURAL = {config["link_type"]: plural for plural, config in TYPE_CONFIG.items()}


def _get_or_404(db: Session, evidence_id: int) -> EvidenceFile:
    evidence = db.get(EvidenceFile, evidence_id)
    if evidence is None:
        raise HTTPException(status_code=404, detail="Evidence not found")
    return evidence


@router.get("")
def list_evidence(
    db: Session = Depends(get_db),
    pagination: Pagination = Depends(),
    q: str | None = None,
    status: str | None = None,
    ocr_status: str | None = None,
    verification_status: str | None = None,
    duplicate: str | None = Query(None, description="exact|visual|none"),
    archive: str | None = None,
    batch_id: int | None = None,
    readable: bool | None = None,
    sort: str = "id",
    order: str = "desc",
):
    stmt = select(EvidenceFile)
    if q:
        like = f"%{q}%"
        ocr_ids = select(OCRResult.evidence_id).where(
            OCRResult.is_current.is_(True), OCRResult.text.ilike(like)
        )
        stmt = stmt.where(
            or_(
                EvidenceFile.proof_id.ilike(like),
                EvidenceFile.original_filename.ilike(like),
                EvidenceFile.archive_name.ilike(like),
                EvidenceFile.internal_path.ilike(like),
                EvidenceFile.sha256.ilike(like),
                EvidenceFile.id.in_(ocr_ids),
            )
        )
    if status:
        stmt = stmt.where(EvidenceFile.status == status)
    if ocr_status:
        stmt = stmt.where(EvidenceFile.ocr_status == ocr_status)
    if verification_status:
        stmt = stmt.where(EvidenceFile.verification_status == verification_status)
    if duplicate == "exact":
        stmt = stmt.where(EvidenceFile.is_exact_duplicate.is_(True))
    elif duplicate == "visual":
        stmt = stmt.where(EvidenceFile.is_visual_duplicate.is_(True))
    elif duplicate == "none":
        stmt = stmt.where(
            EvidenceFile.is_exact_duplicate.is_(False), EvidenceFile.is_visual_duplicate.is_(False)
        )
    if archive:
        stmt = stmt.where(EvidenceFile.archive_name.ilike(f"%{archive}%"))
    if batch_id:
        stmt = stmt.where(EvidenceFile.batch_id == batch_id)
    if readable is not None:
        stmt = stmt.where(EvidenceFile.readable.is_(readable))

    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    sort_map = {
        "id": EvidenceFile.id,
        "imported_at": EvidenceFile.imported_at,
        "filename": EvidenceFile.original_filename,
        "proof_id": EvidenceFile.proof_id,
        "file_size": EvidenceFile.file_size,
    }
    column = sort_map.get(sort, EvidenceFile.id)
    stmt = stmt.order_by(column.desc() if order.lower() == "desc" else column.asc())
    stmt = stmt.offset((pagination.page - 1) * pagination.size).limit(pagination.size)
    items = db.execute(stmt).scalars().all()
    return {
        "items": [evidence_summary(item) for item in items],
        "total": total,
        "page": pagination.page,
        "size": pagination.size,
        "pages": max(1, (total + pagination.size - 1) // pagination.size),
    }


@router.get("/{evidence_id}")
def evidence_detail(evidence_id: int, db: Session = Depends(get_db)):
    evidence = _get_or_404(db, evidence_id)
    ocr = db.execute(
        select(OCRResult).where(OCRResult.evidence_id == evidence_id, OCRResult.is_current.is_(True))
    ).scalars().first()
    blocks = []
    if ocr:
        blocks = db.execute(
            select(OCRBlock).where(OCRBlock.ocr_result_id == ocr.id).order_by(OCRBlock.block_index)
        ).scalars().all()
    classifications = db.execute(
        select(DocumentClassification).where(DocumentClassification.evidence_id == evidence_id)
        .order_by(DocumentClassification.confidence.desc())
    ).scalars().all()
    link_rows = db.execute(select(EvidenceLink).where(EvidenceLink.evidence_id == evidence_id)).scalars().all()
    linked_records: dict[str, list[dict]] = {}
    for link in link_rows:
        plural = LINK_TO_PLURAL.get(link.record_type)
        if not plural:
            continue
        try:
            record = get_record(db, plural, link.record_id)
        except LookupError:
            continue
        record["link_role"] = link.role
        linked_records.setdefault(plural, []).append(record)
    queue = db.execute(
        select(VerificationQueueItem).where(VerificationQueueItem.evidence_id == evidence_id)
        .order_by(VerificationQueueItem.id.desc())
    ).scalars().all()
    duplicate_of = db.get(EvidenceFile, evidence.duplicate_of_id) if evidence.duplicate_of_id else None
    return {
        **evidence_summary(evidence),
        "stored_path": evidence.stored_path,
        "sha256": evidence.sha256,
        "phash": evidence.phash,
        "exif": safe_json(evidence.exif_json),
        "notes": evidence.notes,
        "error_message": evidence.error_message,
        "language_hint": evidence.language_hint,
        "readable": evidence.readable,
        "duplicate_of": evidence_summary(duplicate_of) if duplicate_of else None,
        "ocr": {
            "id": ocr.id,
            "engine": ocr.engine,
            "engine_version": ocr.engine_version,
            "model_name": ocr.model_name,
            "languages": ocr.languages,
            "text": ocr.text,
            "mean_confidence": ocr.mean_confidence,
            "block_count": ocr.block_count,
            "processing_ms": ocr.processing_ms,
            "created_at": iso(ocr.created_at),
            "blocks": [
                {
                    "index": block.block_index, "text": block.text, "confidence": block.confidence,
                    "x0": block.x0, "y0": block.y0, "x1": block.x1, "y1": block.y1,
                }
                for block in blocks[:400]
            ],
            "blocks_truncated": len(blocks) > 400,
        } if ocr else None,
        "classifications": [
            {
                "category": item.category, "confidence": item.confidence,
                "is_primary": item.is_primary, "reasons": safe_json(item.reasons_json),
                "method": item.method,
            }
            for item in classifications
        ],
        "records": linked_records,
        "queue": [
            {"id": item.id, "reason": item.reason, "status": item.status, "priority": item.priority,
             "item_type": item.item_type}
            for item in queue
        ],
    }


def _serve(path: str, evidence: EvidenceFile, download: bool = False):
    if not path:
        raise HTTPException(status_code=404, detail="No stored file for this evidence (unsupported entry)")
    file_path = Path(path).resolve()
    originals = Path(evidence.stored_path).resolve().parent if evidence.stored_path else None
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="Stored evidence file is missing")
    extension = file_path.suffix.lower()
    media = {
        ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
        ".webp": "image/webp", ".bmp": "image/bmp", ".tif": "image/tiff", ".tiff": "image/tiff",
        ".gif": "image/gif", ".heic": "image/heic", ".heif": "image/heif",
    }.get(extension, "application/octet-stream")
    return FileResponse(
        file_path,
        media_type=media,
        filename=evidence.original_filename if download else None,
        headers={"Cache-Control": "private, max-age=3600"},
    )


@router.get("/{evidence_id}/image")
def evidence_image(evidence_id: int, db: Session = Depends(get_db), download: bool = False):
    evidence = _get_or_404(db, evidence_id)
    # HEIC cannot be displayed by most browsers; use the JPEG derivative.
    if evidence.file_ext in (".heic", ".heif") and evidence.derivative_path:
        return _serve(evidence.derivative_path, evidence, download)
    return _serve(evidence.stored_path, evidence, download)


@router.get("/{evidence_id}/thumbnail")
def evidence_thumbnail(evidence_id: int, db: Session = Depends(get_db)):
    evidence = _get_or_404(db, evidence_id)
    if evidence.thumbnail_path and Path(evidence.thumbnail_path).exists():
        return _serve(evidence.thumbnail_path, evidence)
    if evidence.derivative_path and Path(evidence.derivative_path).exists():
        return _serve(evidence.derivative_path, evidence)
    return _serve(evidence.stored_path, evidence)


@router.get("/{evidence_id}/ocr")
def evidence_ocr(evidence_id: int, db: Session = Depends(get_db)):
    evidence = _get_or_404(db, evidence_id)
    ocr = db.execute(
        select(OCRResult).where(OCRResult.evidence_id == evidence_id, OCRResult.is_current.is_(True))
    ).scalars().first()
    if ocr is None:
        raise HTTPException(status_code=404, detail="No OCR result yet")
    return {
        "evidence_id": evidence_id,
        "proof_id": evidence.proof_id,
        "engine": ocr.engine,
        "languages": ocr.languages,
        "text": ocr.text,
        "mean_confidence": ocr.mean_confidence,
        "created_at": iso(ocr.created_at),
    }


@router.patch("/{evidence_id}")
def update_evidence(
    evidence_id: int,
    payload: EvidenceUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    evidence = _get_or_404(db, evidence_id)
    before = evidence_summary(evidence)
    changes = payload.model_dump(exclude_unset=True)
    for field, value in changes.items():
        setattr(evidence, field, value)
    audit(db, "update", "evidence", evidence.proof_id, before=before, after=changes, ip_address=client_ip(request))
    db.commit()
    return evidence_summary(evidence)


@router.post("/{evidence_id}/verify")
def verify_evidence(
    evidence_id: int,
    payload: VerifyRequest,
    request: Request,
    db: Session = Depends(get_db),
    approve: bool = True,
):
    evidence = _get_or_404(db, evidence_id)
    evidence.verification_status = "verified" if approve else "rejected"
    if payload.notes:
        evidence.notes = ((evidence.notes or "") + "\n" + payload.notes).strip()
    audit(db, "verify" if approve else "reject", "evidence", evidence.proof_id,
          after={"status": evidence.verification_status, "notes": payload.notes},
          ip_address=client_ip(request))
    queue_items = db.execute(
        select(VerificationQueueItem).where(
            VerificationQueueItem.evidence_id == evidence_id,
            VerificationQueueItem.status == "pending",
        )
    ).scalars().all()
    for item in queue_items:
        item.status = "resolved"
        item.resolution_note = f"Evidence {'verified' if approve else 'rejected'} manually"
    db.commit()
    return evidence_summary(evidence)


@router.post("/{evidence_id}/links")
def add_link(
    evidence_id: int,
    payload: LinkRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    _get_or_404(db, evidence_id)
    if payload.record_type not in LINK_TO_PLURAL:
        raise HTTPException(status_code=400, detail=f"Unsupported record type: {payload.record_type}")
    plural = LINK_TO_PLURAL[payload.record_type]
    try:
        get_record(db, plural, payload.record_id)
    except LookupError:
        raise HTTPException(status_code=404, detail="Target record not found")
    existing = db.execute(
        select(EvidenceLink).where(
            EvidenceLink.evidence_id == evidence_id,
            EvidenceLink.record_type == payload.record_type,
            EvidenceLink.record_id == payload.record_id,
            EvidenceLink.role == payload.role,
        )
    ).scalars().first()
    if existing:
        return {"status": "exists", "link_id": existing.id}
    link = EvidenceLink(
        evidence_id=evidence_id, record_type=payload.record_type,
        record_id=payload.record_id, role=payload.role, created_by="local-user",
    )
    db.add(link)
    audit(db, "link", "evidence", evidence_id, after=payload.model_dump(), ip_address=client_ip(request))
    db.commit()
    return {"status": "created", "link_id": link.id}


@router.post("/{evidence_id}/duplicate")
def mark_duplicate(
    evidence_id: int,
    payload: DuplicateRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    evidence = _get_or_404(db, evidence_id)
    original = db.execute(
        select(EvidenceFile).where(EvidenceFile.proof_id == payload.duplicate_of_proof.strip())
    ).scalars().first()
    if original is None:
        raise HTTPException(status_code=404, detail="Original proof ID not found")
    if original.id == evidence.id:
        raise HTTPException(status_code=400, detail="Evidence cannot be a duplicate of itself")
    evidence.is_visual_duplicate = True
    evidence.duplicate_of_id = original.id
    audit(db, "mark_duplicate", "evidence", evidence.proof_id,
          after={"duplicate_of": original.proof_id, "distance": evidence.duplicate_distance},
          ip_address=client_ip(request))
    db.commit()
    return {**evidence_summary(evidence), "duplicate_of": original.proof_id}


@router.get("/{evidence_id}/records")
def evidence_records(evidence_id: int, db: Session = Depends(get_db)):
    _get_or_404(db, evidence_id)
    links = db.execute(select(EvidenceLink).where(EvidenceLink.evidence_id == evidence_id)).scalars().all()
    output = []
    for link in links:
        plural = LINK_TO_PLURAL.get(link.record_type)
        if not plural:
            continue
        try:
            output.append({"record_type": plural, "role": link.role, "record": get_record(db, plural, link.record_id)})
        except LookupError:
            continue
    return {"items": output}


@router.get("/{evidence_id}/similar")
def similar_evidence(evidence_id: int, db: Session = Depends(get_db)):
    evidence = _get_or_404(db, evidence_id)
    if not evidence.phash:
        return {"items": []}
    from app.evidence.repository import find_visual_duplicate, hamming_distance

    candidates = db.execute(
        select(EvidenceFile).where(
            EvidenceFile.phash.is_not(None), EvidenceFile.id != evidence_id
        ).limit(2000)
    ).scalars().all()
    scored = sorted(
        (
            {"evidence": evidence_summary(candidate), "distance": hamming_distance(evidence.phash, candidate.phash)}
            for candidate in candidates if candidate.phash
        ),
        key=lambda item: item["distance"],
    )[:20]
    return {"items": scored}


@router.post("/{evidence_id}/reprocess")
def reprocess_evidence(
    evidence_id: int,
    payload: ProcessRequest,
    db: Session = Depends(get_db),
):
    _get_or_404(db, evidence_id)
    result = enqueue_processing(
        [evidence_id], force=True, include_processed=True,
        engine=payload.engine, language=payload.language,
    )
    worker_manager.start()
    evidence = db.get(EvidenceFile, evidence_id)
    return {"queued": result["queued"], "worker": worker_manager.status(), "proof_id": evidence.proof_id}
