"""Processing centre API: queue, worker control, jobs and logs."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.engine import get_db
from app.models import EvidenceFile, ProcessingJob, ProcessingLog
from app.schemas import ProcessRequest
from app.services.jobs import (
    enqueue_processing, recover_stale_jobs, worker_manager,
)
from app.services.serializers import iso

router = APIRouter(prefix="/api/processing", tags=["processing"])


@router.get("/status")
def status(db: Session = Depends(get_db)):
    state = worker_manager.status()
    pending_ocr = int(db.execute(
        select(func.count()).select_from(EvidenceFile).where(
            EvidenceFile.status.in_(("imported", "queued"))
        )
    ).scalar_one())
    total = int(db.execute(select(func.count()).select_from(EvidenceFile)).scalar_one())
    processed = int(db.execute(
        select(func.count()).select_from(EvidenceFile).where(EvidenceFile.status == "processed")
    ).scalar_one())
    return {
        **state,
        "evidence_pending": pending_ocr,
        "evidence_total": total,
        "evidence_processed": processed,
        "progress_percent": round(processed / total * 100, 1) if total else 0.0,
    }


@router.post("/start")
def start(payload: ProcessRequest, db: Session = Depends(get_db)):
    result = enqueue_processing(
        payload.evidence_ids,
        include_failed=True,
        include_processed=payload.include_processed or payload.force,
        engine=payload.engine,
        language=payload.language,
        force=payload.force,
    )
    if payload.start:
        worker_manager.start()
    return {"enqueued": result["queued"], "worker": worker_manager.status()}


@router.post("/pause")
def pause():
    return {"worker": worker_manager.pause()}


@router.post("/resume")
def resume():
    return {"worker": worker_manager.resume()}


@router.post("/stop")
def stop():
    return {"worker": worker_manager.stop()}


@router.post("/cancel-pending")
def cancel_pending():
    return {"cancelled": worker_manager.cancel_pending(), "worker": worker_manager.status()}


@router.post("/retry-failed")
def retry_failed():
    count = worker_manager.retry_failed()
    worker_manager.start()
    return {"retried": count, "worker": worker_manager.status()}


@router.post("/recover")
def recover():
    result = recover_stale_jobs()
    return {**result, "worker": worker_manager.status()}


@router.get("/jobs")
def jobs(
    db: Session = Depends(get_db),
    status: str | None = None,
    page: int = 1,
    size: int = 50,
):
    stmt = select(ProcessingJob)
    if status:
        stmt = stmt.where(ProcessingJob.status == status)
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(ProcessingJob.id.desc()).offset((page - 1) * size).limit(size)
    ).scalars().all()
    evidence_ids = {row.evidence_id for row in rows if row.evidence_id}
    proofs = {}
    if evidence_ids:
        proofs = {
            evidence.id: evidence.proof_id
            for evidence in db.execute(
                select(EvidenceFile).where(EvidenceFile.id.in_(evidence_ids))
            ).scalars()
        }
    return {
        "items": [
            {
                "id": row.id, "job_type": row.job_type, "status": row.status,
                "evidence_id": row.evidence_id, "proof_id": proofs.get(row.evidence_id),
                "attempts": row.attempts, "max_attempts": row.max_attempts,
                "engine": row.engine, "language": row.language, "error": row.error,
                "created_at": iso(row.created_at), "started_at": iso(row.started_at),
                "finished_at": iso(row.finished_at),
            }
            for row in rows
        ],
        "total": total, "page": page, "size": size,
        "pages": max(1, (total + size - 1) // size),
    }


@router.get("/logs")
def logs(
    db: Session = Depends(get_db),
    evidence_id: int | None = None,
    level: str | None = None,
    page: int = 1,
    size: int = 100,
):
    stmt = select(ProcessingLog)
    if evidence_id:
        stmt = stmt.where(ProcessingLog.evidence_id == evidence_id)
    if level:
        stmt = stmt.where(ProcessingLog.level == level)
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    rows = db.execute(
        stmt.order_by(ProcessingLog.id.desc()).offset((page - 1) * size).limit(size)
    ).scalars().all()
    return {
        "items": [
            {"id": row.id, "level": row.level, "message": row.message, "evidence_id": row.evidence_id,
             "created_at": iso(row.created_at)}
            for row in rows
        ],
        "total": total, "page": page, "size": size,
    }
