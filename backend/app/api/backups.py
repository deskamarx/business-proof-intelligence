"""Database backup API."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database.engine import get_db
from app.schemas import BackupRequest, RestoreRequest
from app.services import backup as backup_service
from app.services.audit import audit

router = APIRouter(prefix="/api/backups", tags=["backups"])


@router.get("")
def list_backups():
    return {"items": backup_service.list_backups()}


@router.post("")
def create_backup(payload: BackupRequest, request: Request, db: Session = Depends(get_db)):
    try:
        result = backup_service.create_backup(payload.label or "manual")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Backup failed: {exc}") from exc
    audit(db, "backup", "database", result["name"],
          after={"size_bytes": result["manifest"].get("size_bytes")},
          ip_address=request.client.host if request.client else None)
    db.commit()
    return result


@router.post("/restore")
def restore(payload: RestoreRequest, request: Request, db: Session = Depends(get_db)):
    try:
        result = backup_service.restore_backup(payload.name, payload.confirmation)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Backup not found")
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Restore failed: {exc}") from exc
    return {**result, "restart_required": True}
