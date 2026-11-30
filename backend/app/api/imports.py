"""ZIP import manager API."""
from __future__ import annotations

import shutil
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.database.engine import get_db, session_scope
from app.evidence.repository import sanitize_filename, sha256_file
from app.models import EvidenceFile, ImportBatch
from app.schemas import ImportPathRequest
from app.services.importer import _next_batch_code, import_archive
from app.services.serializers import evidence_summary, iso

router = APIRouter(prefix="/api/imports", tags=["imports"])


def _batch_dict(batch: ImportBatch) -> dict:
    total = max(batch.file_count, 1)
    done = batch.imported_count + batch.unsupported_count + batch.corrupted_count + batch.skipped_count
    return {
        "id": batch.id,
        "batch_code": batch.batch_code,
        "archive_name": batch.archive_name,
        "archive_sha256": batch.archive_sha256,
        "archive_size": batch.archive_size,
        "file_count": batch.file_count,
        "imported_count": batch.imported_count,
        "exact_duplicate_count": batch.exact_duplicate_count,
        "visual_duplicate_count": batch.visual_duplicate_count,
        "unsupported_count": batch.unsupported_count,
        "corrupted_count": batch.corrupted_count,
        "skipped_count": batch.skipped_count,
        "status": batch.status,
        "error_message": batch.error_message,
        "progress_percent": round(min(100.0, done / total * 100), 1) if batch.file_count else 0.0,
        "created_at": iso(batch.created_at),
        "completed_at": iso(batch.completed_at),
    }


def _start_import_thread(path: Path, batch_id: int, original_name: str, archive_sha: str) -> None:
    def run():
        with session_scope() as session:
            try:
                import_archive(path, session, original_filename=original_name,
                               batch_id=batch_id, archive_sha=archive_sha)
            except Exception:
                # import_archive records the failure on the batch itself.
                pass

    thread = threading.Thread(target=run, name=f"bpi-import-{batch_id}", daemon=True)
    thread.start()


def _existing_batch(db: Session, archive_sha: str) -> ImportBatch | None:
    return db.execute(
        select(ImportBatch).where(
            ImportBatch.archive_sha256 == archive_sha,
            ImportBatch.status == "completed",
        )
    ).scalars().first()


def _prepare_import(db: Session, path: Path, original_name: str) -> dict:
    archive_sha = sha256_file(path)
    existing = _existing_batch(db, archive_sha)
    if existing is not None:
        return {"already_imported": True, "batch": _batch_dict(existing)}
    batch = ImportBatch(
        batch_code=_next_batch_code(db),
        archive_name=original_name,
        archive_path=str(path),
        archive_sha256=archive_sha,
        archive_size=path.stat().st_size,
        status="uploaded",
    )
    db.add(batch)
    db.commit()
    _start_import_thread(path, batch.id, original_name, archive_sha)
    return {"already_imported": False, "batch": _batch_dict(batch)}


@router.post("/upload")
async def upload_archive(file: UploadFile = File(...), db: Session = Depends(get_db)):
    filename = sanitize_filename(file.filename or "archive.zip", "archive.zip")
    if not filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="Only .zip archives are accepted")
    settings.incoming_dir.mkdir(parents=True, exist_ok=True)
    target = settings.incoming_dir / f"{uuid.uuid4().hex[:8]}__{filename}"
    limit = settings.max_upload_mb * 1024 * 1024
    written = 0
    try:
        with target.open("wb") as handle:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                written += len(chunk)
                if written > limit:
                    raise HTTPException(status_code=413, detail=f"Archive exceeds {settings.max_upload_mb} MB")
                handle.write(chunk)
    except HTTPException:
        target.unlink(missing_ok=True)
        raise
    except Exception as exc:
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Upload failed: {exc}") from exc
    finally:
        await file.close()
    if written == 0:
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Empty upload")
    return _prepare_import(db, target, filename)


@router.post("/path")
def import_from_path(payload: ImportPathRequest, db: Session = Depends(get_db)):
    path = Path(payload.path).expanduser()
    if not path.exists() or not path.is_file():
        raise HTTPException(status_code=404, detail="Archive path does not exist")
    if path.suffix.lower() != ".zip":
        raise HTTPException(status_code=400, detail="Only .zip archives are accepted")
    if path.stat().st_size > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"Archive exceeds {settings.max_upload_mb} MB")
    return _prepare_import(db, path.resolve(), payload.original_filename or path.name)


@router.get("")
def list_imports(db: Session = Depends(get_db), limit: int = 100):
    batches = db.execute(select(ImportBatch).order_by(ImportBatch.id.desc()).limit(limit)).scalars().all()
    return {"items": [_batch_dict(batch) for batch in batches],
            "total": int(db.execute(select(func.count()).select_from(ImportBatch)).scalar_one())}


@router.get("/{batch_id}")
def import_detail(batch_id: int, db: Session = Depends(get_db)):
    batch = db.get(ImportBatch, batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail="Import batch not found")
    counts = dict(db.execute(
        select(EvidenceFile.status, func.count()).where(EvidenceFile.batch_id == batch_id)
        .group_by(EvidenceFile.status)
    ).all())
    return {**_batch_dict(batch), "evidence_by_status": {k: int(v) for k, v in counts.items()}}


@router.get("/{batch_id}/evidence")
def import_evidence(
    batch_id: int,
    db: Session = Depends(get_db),
    page: int = 1,
    size: int = 50,
    status: str | None = None,
):
    if db.get(ImportBatch, batch_id) is None:
        raise HTTPException(status_code=404, detail="Import batch not found")
    stmt = select(EvidenceFile).where(EvidenceFile.batch_id == batch_id)
    if status:
        stmt = stmt.where(EvidenceFile.status == status)
    total = int(db.execute(select(func.count()).select_from(stmt.subquery())).scalar_one())
    items = db.execute(
        stmt.order_by(EvidenceFile.id).offset((page - 1) * size).limit(size)
    ).scalars().all()
    return {"items": [evidence_summary(item) for item in items], "total": total, "page": page,
            "size": size, "pages": max(1, (total + size - 1) // size)}
