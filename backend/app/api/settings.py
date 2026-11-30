"""Settings and optional cloud AI API."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database.engine import get_db
from app.models import CloudAIJob, EvidenceFile
from app.schemas import (
    CloudPreviewRequest, CloudProcessRequest, RestoreRequest, SettingsUpdateRequest,
)
from app.services import cloud_ai
from app.services.audit import audit
from app.services.settings_store import public_settings, set_setting

router = APIRouter(prefix="/api/settings", tags=["settings"])

EDITABLE: dict[str, tuple[type, set[Any] | None]] = {
    "ocr_engine": (str, {"paddle", "tesseract"}),
    "ocr_language": (str, {"auto", "en", "bn", "zh", "mixed"}),
    "ocr_workers": (int, None),
    "image_workers": (int, None),
    "ocr_min_confidence": (float, None),
    "auto_classify": (bool, None),
    "auto_extract": (bool, None),
    "auto_match": (bool, None),
    "phash_distance": (int, None),
    "temp_cleanup_hours": (int, None),
    "cloud_ai_enabled": (bool, None),
    "cloud_ai_provider": (str, None),
    "cloud_ai_base_url": (str, None),
    "cloud_ai_model": (str, None),
    "cloud_ai_api_key": (str, None),
}


def _coerce(key: str, value: Any) -> Any:
    if key not in EDITABLE:
        raise ValueError(f"Setting '{key}' is not editable")
    expected, allowed = EDITABLE[key]
    if value is None and expected is str:
        return ""
    if expected is bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str) and value.lower() in ("true", "false"):
            return value.lower() == "true"
        raise ValueError(f"{key} must be true or false")
    if expected is int:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            raise ValueError(f"{key} must be a whole number")
        if parsed < 0:
            raise ValueError(f"{key} cannot be negative")
        return parsed
    if expected is float:
        try:
            return float(value)
        except (TypeError, ValueError):
            raise ValueError(f"{key} must be a number")
    text = str(value)
    if allowed is not None and text not in allowed:
        raise ValueError(f"{key} must be one of: {', '.join(sorted(map(str, allowed)))}")
    return text


def _apply_runtime(key: str, value: Any) -> None:
    runtime_keys = {
        "ocr_engine", "ocr_language", "ocr_workers", "image_workers",
        "ocr_min_confidence", "auto_classify", "auto_extract", "auto_match",
        "phash_distance", "temp_cleanup_hours",
    }
    if key in runtime_keys and hasattr(settings, key):
        setattr(settings, key, value)


@router.get("")
def get_settings(db: Session = Depends(get_db)):
    return {"values": public_settings(db)}


@router.patch("")
def update_settings(payload: SettingsUpdateRequest, request: Request, db: Session = Depends(get_db)):
    applied = {}
    try:
        for key, raw in payload.values.items():
            value = _coerce(key, raw)
            if key == "cloud_ai_api_key" and isinstance(value, str) and value.strip() in ("", "********"):
                continue
            set_setting(db, key, value)
            _apply_runtime(key, value)
            applied[key] = "********" if key == "cloud_ai_api_key" else value
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit(db, "update_settings", "app_settings", after=applied,
          ip_address=request.client.host if request.client else None)
    db.commit()
    return {"values": public_settings(db), "applied": applied}


# ------------------------------------------------------------ cloud AI
@router.get("/cloud-ai")
def cloud_status(db: Session = Depends(get_db)):
    return cloud_ai.configuration(db)


@router.post("/cloud-ai/preview")
def cloud_preview(payload: CloudPreviewRequest, db: Session = Depends(get_db)):
    evidence = db.get(EvidenceFile, payload.evidence_id)
    if evidence is None:
        raise HTTPException(status_code=404, detail="Evidence not found")
    try:
        return cloud_ai.build_preview(db, evidence, include_image=payload.include_image)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/cloud-ai/process")
def cloud_process(payload: CloudProcessRequest, request: Request, db: Session = Depends(get_db)):
    evidence = db.get(EvidenceFile, payload.evidence_id)
    if evidence is None:
        raise HTTPException(status_code=404, detail="Evidence not found")
    try:
        job = cloud_ai.process_with_cloud(
            db, evidence, consent=payload.consent,
            include_image=payload.include_image, instruction=payload.instruction,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    audit(db, "cloud_ai_request", "evidence", evidence.proof_id,
          after={"job_id": job.id, "status": job.status},
          ip_address=request.client.host if request.client else None)
    db.commit()
    return {
        "id": job.id, "status": job.status, "provider": job.provider, "model": job.model,
        "response_text": job.response_text, "error": job.error,
        "note": "Cloud output is a suggestion only and does not modify verified records.",
    }


@router.get("/cloud-ai/jobs")
def cloud_jobs(db: Session = Depends(get_db), evidence_id: int | None = None):
    return {"items": cloud_ai.list_jobs(db, evidence_id)}
