"""Health, system information and activity."""
from __future__ import annotations

import platform
import shutil
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psutil
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import __version__
from app.config import settings
from app.database.engine import database_stats, get_db
from app.models import AuditLog, EvidenceFile, ImportBatch, ProcessingJob, ProcessingLog
from app.ocr import available_engines
from app.services.jobs import worker_manager

router = APIRouter(prefix="/api", tags=["system"])
STARTED_AT = time.time()


@router.get("/health")
def health(db: Session = Depends(get_db)):
    db_ok = True
    try:
        db.execute(select(func.count()).select_from(EvidenceFile))
    except Exception:
        db_ok = False
    engines = available_engines()
    return {
        "status": "ok" if db_ok else "degraded",
        "version": __version__,
        "database": db_ok,
        "ocr": {name: info["available"] for name, info in engines.items()},
        "uptime_seconds": int(time.time() - STARTED_AT),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/system/info")
def system_info(db: Session = Depends(get_db)):
    memory = psutil.virtual_memory()
    disk = shutil.disk_usage(settings.project_root)
    evidence_count = int(db.execute(select(func.count()).select_from(EvidenceFile)).scalar_one())
    return {
        "application": {"name": settings.app_name, "version": __version__, "host": settings.host, "port": settings.port},
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "cpu": {"logical": psutil.cpu_count(logical=True), "physical": psutil.cpu_count(logical=False),
                 "percent": psutil.cpu_percent(interval=0.1)},
        "memory": {"total_gb": round(memory.total / 1024**3, 1), "available_gb": round(memory.available / 1024**3, 1),
                    "percent": memory.percent},
        "disk": {"free_gb": round(disk.free / 1024**3, 1), "total_gb": round(disk.total / 1024**3, 1)},
        "paths": {
            "database": str(settings.database_path),
            "originals": str(settings.originals_dir),
            "exports": str(settings.exports_dir),
            "backups": str(settings.backups_dir),
            "logs": str(settings.logs_dir),
        },
        "database": {**database_stats(), "evidence_files": evidence_count},
        "ocr": available_engines(),
        "limits": {
            "max_upload_mb": settings.max_upload_mb,
            "max_extracted_gb": settings.max_extracted_gb,
            "max_files_per_zip": settings.max_files_per_zip,
            "ocr_workers": settings.ocr_workers,
        },
        "cloud_ai": {"enabled_default": settings.cloud_ai_enabled},
    }


@router.get("/activity")
def activity(db: Session = Depends(get_db), limit: int = 30):
    logs = db.execute(select(ProcessingLog).order_by(ProcessingLog.id.desc()).limit(limit)).scalars().all()
    audits = db.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)).scalars().all()
    imports = db.execute(select(ImportBatch).order_by(ImportBatch.id.desc()).limit(10)).scalars().all()
    jobs = db.execute(select(ProcessingJob).order_by(ProcessingJob.id.desc()).limit(10)).scalars().all()
    return {
        "processing_logs": [
            {"id": log.id, "level": log.level, "message": log.message, "evidence_id": log.evidence_id,
             "created_at": log.created_at.isoformat() if log.created_at else None}
            for log in logs
        ],
        "audit_logs": [
            {"id": item.id, "action": item.action, "entity_type": item.entity_type,
             "entity_id": item.entity_id, "actor": item.actor,
             "created_at": item.created_at.isoformat() if item.created_at else None}
            for item in audits
        ],
        "imports": [
            {"id": batch.id, "code": batch.batch_code, "archive": batch.archive_name,
             "status": batch.status, "imported": batch.imported_count, "files": batch.file_count,
             "created_at": batch.created_at.isoformat() if batch.created_at else None}
            for batch in imports
        ],
        "jobs": [
            {"id": job.id, "type": job.job_type, "status": job.status, "evidence_id": job.evidence_id,
             "error": job.error, "updated_at": job.updated_at.isoformat() if job.updated_at else None}
            for job in jobs
        ],
        "worker": worker_manager.status(),
    }
