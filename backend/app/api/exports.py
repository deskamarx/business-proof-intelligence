"""Excel export API."""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database.engine import get_db
from app.exports import generate_workbook
from app.models import ExportHistory
from app.schemas import ExportRequest
from app.services.audit import audit
from app.services.serializers import iso, safe_json

router = APIRouter(prefix="/api/exports", tags=["exports"])


def _export_dict(item: ExportHistory) -> dict:
    return {
        "id": item.id,
        "filename": item.filename,
        "status": item.status,
        "size_bytes": item.file_size,
        "sheet_counts": safe_json(item.sheet_counts_json),
        "record_counts": safe_json(item.record_counts_json),
        "manifest": safe_json(item.manifest_json),
        "error": item.error,
        "created_at": iso(item.created_at),
        "completed_at": iso(item.completed_at),
        "download_url": f"/api/exports/{item.id}/download" if item.status == "completed" else None,
    }


@router.post("")
def create_export(payload: ExportRequest, request: Request, db: Session = Depends(get_db)):
    try:
        result = generate_workbook(db, payload.filename)
        db.commit()
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Export failed: {exc}") from exc
    audit(db, "export", "export_history", result["id"],
          after={"filename": result["filename"]}, ip_address=request.client.host if request.client else None)
    db.commit()
    return result


@router.get("")
def list_exports(db: Session = Depends(get_db)):
    rows = db.execute(select(ExportHistory).order_by(ExportHistory.id.desc())).scalars().all()
    return {"items": [_export_dict(row) for row in rows]}


@router.get("/{export_id}")
def export_detail(export_id: int, db: Session = Depends(get_db)):
    item = db.get(ExportHistory, export_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Export not found")
    return _export_dict(item)


@router.get("/{export_id}/download")
def download_export(export_id: int, db: Session = Depends(get_db)):
    item = db.get(ExportHistory, export_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Export not found")
    if item.status != "completed":
        raise HTTPException(status_code=409, detail=f"Export is {item.status}")
    path = Path(item.path).resolve()
    exports_root = settings.exports_dir.resolve()
    if exports_root not in path.parents:
        raise HTTPException(status_code=400, detail="Invalid export path")
    if not path.exists():
        raise HTTPException(status_code=404, detail="Export file is missing from disk")
    return FileResponse(
        path,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        filename=item.filename,
    )
