"""Persistent processing queue and background worker.

Jobs are stored in SQLite, so a Windows restart never loses the queue.  Running
jobs whose heartbeat is stale are reset to pending on startup, and an evidence
file is only marked processed after its transaction commits.
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from sqlalchemy import func, select, update

from app.config import settings
from app.core.logging import get_logger
from app.database.engine import SessionLocal, session_scope
from app.models import EvidenceFile, ProcessingJob
from app.services.pipeline import process_evidence

logger = get_logger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def recover_stale_jobs() -> dict:
    cutoff = _utcnow() - timedelta(minutes=settings.job_stale_minutes)
    recovered = 0
    with session_scope() as session:
        stale = session.execute(
            select(ProcessingJob).where(
                ProcessingJob.status == "running",
                (ProcessingJob.heartbeat_at.is_(None)) | (ProcessingJob.heartbeat_at < cutoff),
            )
        ).scalars().all()
        for job in stale:
            job.status = "pending"
            job.started_at = None
            job.error = "Recovered after interrupted run"
            recovered += 1
        stale_evidence = session.execute(
            select(EvidenceFile).where(EvidenceFile.status == "processing")
        ).scalars().all()
        for evidence in stale_evidence:
            evidence.status = "queued"
            evidence.ocr_status = "pending"
    return {"recovered_jobs": recovered}


def enqueue_processing(
    evidence_ids: list[int] | None = None,
    *,
    include_failed: bool = True,
    include_processed: bool = False,
    engine: str | None = None,
    language: str | None = None,
    force: bool = False,
) -> dict:
    statuses = ["imported", "queued"]
    if include_failed:
        statuses.append("failed")
    if include_processed or force:
        statuses.append("processed")

    queued = 0
    with session_scope() as session:
        stmt = select(EvidenceFile).where(EvidenceFile.status.in_(statuses))
        if evidence_ids:
            stmt = stmt.where(EvidenceFile.id.in_(evidence_ids))
        evidence_files = session.execute(stmt).scalars().all()
        for evidence in evidence_files:
            existing = session.execute(
                select(ProcessingJob.id).where(
                    ProcessingJob.evidence_id == evidence.id,
                    ProcessingJob.job_type == "ocr",
                    ProcessingJob.status.in_(("pending", "running")),
                )
            ).scalar_one_or_none()
            if existing:
                continue
            session.add(
                ProcessingJob(
                    job_type="ocr",
                    evidence_id=evidence.id,
                    status="pending",
                    priority=100,
                    max_attempts=2,
                    engine=engine,
                    language=language,
                    payload_json=json.dumps({"force": force}),
                )
            )
            evidence.status = "queued"
            evidence.ocr_status = "pending"
            queued += 1
    return {"queued": queued}


class WorkerManager:
    def __init__(self) -> None:
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._paused = threading.Event()
        self._lock = threading.Lock()
        self._current_job_id: Optional[int] = None
        self._current_proof: Optional[str] = None
        self._last_result: Optional[dict] = None
        self._last_error: Optional[str] = None
        self._processed_in_run = 0
        self._run_started_at: Optional[datetime] = None

    # ------------------------------------------------------------- control
    def start(self, paused: bool = False) -> dict:
        with self._lock:
            if self._thread and self._thread.is_alive():
                if paused:
                    self._paused.set()
                else:
                    self._paused.clear()
                return self.status()
            self._stop.clear()
            if paused:
                self._paused.set()
            else:
                self._paused.clear()
            self._thread = threading.Thread(target=self._loop, name="bpi-worker", daemon=True)
            self._processed_in_run = 0
            self._run_started_at = _utcnow()
            self._thread.start()
        return self.status()

    def pause(self) -> dict:
        self._paused.set()
        return self.status()

    def resume(self) -> dict:
        self._paused.clear()
        if not (self._thread and self._thread.is_alive()):
            return self.start()
        return self.status()

    def stop(self, wait: bool = True) -> dict:
        self._stop.set()
        self._paused.clear()
        thread = self._thread
        if wait and thread and thread.is_alive():
            thread.join(timeout=15)
        return self.status()

    def cancel_pending(self) -> int:
        with session_scope() as session:
            result = session.execute(
                update(ProcessingJob)
                .where(ProcessingJob.status == "pending")
                .values(status="cancelled")
            )
            count = int(result.rowcount or 0)
        return count

    def retry_failed(self) -> int:
        with session_scope() as session:
            jobs = session.execute(
                select(ProcessingJob).where(ProcessingJob.status == "failed")
            ).scalars().all()
            for job in jobs:
                job.status = "pending"
                job.error = None
                job.attempts = 0
                job.finished_at = None
            return len(jobs)

    # --------------------------------------------------------------- loop
    def _loop(self) -> None:
        logger.info("Processing worker started")
        while not self._stop.is_set():
            if self._paused.is_set():
                time.sleep(0.5)
                continue
            job_id = self._claim_job()
            if job_id is None:
                time.sleep(0.75)
                continue
            self._execute(job_id)
        logger.info("Processing worker stopped")

    def _claim_job(self) -> Optional[int]:
        with session_scope() as session:
            job = session.execute(
                select(ProcessingJob)
                .where(ProcessingJob.status == "pending")
                .order_by(ProcessingJob.priority, ProcessingJob.id)
                .limit(1)
            ).scalars().first()
            if job is None:
                return None
            job.status = "running"
            job.started_at = _utcnow()
            job.heartbeat_at = _utcnow()
            job.attempts += 1
            self._current_job_id = job.id
            proof = None
            if job.evidence_id:
                evidence = session.get(EvidenceFile, job.evidence_id)
                proof = evidence.proof_id if evidence else None
            self._current_proof = proof
            return job.id

    def _execute(self, job_id: int) -> None:
        job_data: dict[str, Any] = {}
        try:
            with session_scope() as session:
                job = session.get(ProcessingJob, job_id)
                if job is None:
                    return
                job_data = {
                    "evidence_id": job.evidence_id,
                    "engine": job.engine,
                    "language": job.language,
                    "payload": json.loads(job.payload_json or "{}"),
                    "attempts": job.attempts,
                }
            result = process_evidence(
                job_data["evidence_id"],
                engine=job_data["engine"],
                language=job_data["language"],
                force=bool(job_data["payload"].get("force")),
            )
            with session_scope() as session:
                job = session.get(ProcessingJob, job_id)
                if job is not None:
                    job.status = "completed"
                    job.finished_at = _utcnow()
                    job.result_json = json.dumps(result, ensure_ascii=False, default=str)
                    job.error = None
            self._processed_in_run += 1
            self._last_result = result
            self._last_error = None
        except Exception as exc:
            logger.exception("Job %s failed", job_id)
            self._last_error = str(exc)
            with session_scope() as session:
                job = session.get(ProcessingJob, job_id)
                if job is not None:
                    job.finished_at = _utcnow()
                    job.error = str(exc)[:2000]
                    if job.attempts < job.max_attempts:
                        job.status = "pending"
                        job.error = f"{exc} (will retry)"
                    else:
                        job.status = "failed"
                    if job.evidence_id:
                        evidence = session.get(EvidenceFile, job.evidence_id)
                        if evidence is not None and job.status == "failed":
                            evidence.status = "failed"
                            evidence.ocr_status = "failed"
        finally:
            self._current_job_id = None
            self._current_proof = None

    # ------------------------------------------------------------- status
    def status(self) -> dict:
        with session_scope() as session:
            job_counts = dict(
                session.execute(
                    select(ProcessingJob.status, func.count()).group_by(ProcessingJob.status)
                ).all()
            )
            evidence_counts = dict(
                session.execute(
                    select(EvidenceFile.status, func.count()).group_by(EvidenceFile.status)
                ).all()
            )
            recent_cutoff = _utcnow() - timedelta(minutes=10)
            recent = session.execute(
                select(func.count()).select_from(ProcessingJob).where(
                    ProcessingJob.status == "completed",
                    ProcessingJob.finished_at >= recent_cutoff,
                )
            ).scalar_one()
        pending = int(job_counts.get("pending", 0))
        rate_per_min = round(float(recent) / 10.0, 2)
        eta_minutes = round(pending / rate_per_min, 1) if rate_per_min > 0 else None
        return {
            "running": bool(self._thread and self._thread.is_alive()),
            "paused": self._paused.is_set(),
            "current_job_id": self._current_job_id,
            "current_proof_id": self._current_proof,
            "processed_in_run": self._processed_in_run,
            "last_result": self._last_result,
            "last_error": self._last_error,
            "jobs": {k: int(v) for k, v in job_counts.items()},
            "evidence": {k: int(v) for k, v in evidence_counts.items()},
            "rate_per_minute": rate_per_min,
            "eta_minutes": eta_minutes,
        }


worker_manager = WorkerManager()
