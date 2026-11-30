"""Optional, provider-independent cloud AI adapter.

Nothing is uploaded unless the user explicitly enables cloud AI, configures a
provider, selects an image and confirms the exact payload.  Responses are stored
as suggestions and never overwrite verified local records.
"""
from __future__ import annotations

import base64
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models import CloudAIJob, EvidenceFile, OCRResult
from app.services.settings_store import get_setting

logger = get_logger(__name__)

SYSTEM_PROMPT = (
    "You are an OCR and business document interpretation assistant. Transcribe only what is "
    "visible. Never invent values. If a field is unreadable, say so. Return the transcription, "
    "then a JSON object of fields you can read. Do not guess dates, amounts, IMEIs or names. "
    "An invoice is not proof of payment."
)


def configuration(session: Session) -> dict:
    return {
        "enabled": bool(get_setting(session, "cloud_ai_enabled", False)),
        "provider": get_setting(session, "cloud_ai_provider", "") or "",
        "base_url": get_setting(session, "cloud_ai_base_url", "") or "",
        "model": get_setting(session, "cloud_ai_model", "") or "",
        "api_key_configured": bool(get_setting(session, "cloud_ai_api_key", "")),
    }


def build_preview(session: Session, evidence: EvidenceFile, include_image: bool = False) -> dict:
    ocr = session.execute(
        select(OCRResult).where(OCRResult.evidence_id == evidence.id, OCRResult.is_current.is_(True))
    ).scalars().first()
    text = ocr.text if ocr else ""
    payload = {
        "system": SYSTEM_PROMPT,
        "evidence": {
            "proof_id": evidence.proof_id,
            "filename": evidence.original_filename,
            "archive_name": evidence.archive_name,
        },
        "local_ocr_text": text,
        "include_image": include_image,
    }
    if include_image:
        image_path = Path(evidence.derivative_path or evidence.stored_path)
        if not image_path.exists():
            raise FileNotFoundError("Evidence image is missing")
        payload["image_base64_length"] = len(base64.b64encode(image_path.read_bytes()))
    return payload


def process_with_cloud(
    session: Session,
    evidence: EvidenceFile,
    consent: bool,
    include_image: bool = False,
    instruction: str = "",
) -> CloudAIJob:
    config = configuration(session)
    if not config["enabled"]:
        raise PermissionError("Cloud AI is disabled in Settings")
    if not consent:
        raise PermissionError("Explicit per-image consent is required")
    if not config["base_url"] or not config["model"]:
        raise ValueError("Cloud AI base URL and model must be configured")
    api_key = get_setting(session, "cloud_ai_api_key", "")
    if not api_key:
        raise ValueError("No cloud AI API key configured")

    preview = build_preview(session, evidence, include_image)
    job = CloudAIJob(
        evidence_id=evidence.id,
        provider=config["provider"] or "openai-compatible",
        model=config["model"],
        payload_preview=json.dumps(preview, ensure_ascii=False)[:20000],
        status="running",
        consent_at=datetime.now(timezone.utc),
    )
    session.add(job)
    session.flush()

    content: list[dict] = [
        {
            "type": "text",
            "text": (
                f"Local OCR transcription (may contain errors):\n{preview['local_ocr_text'][:12000]}\n\n"
                f"Instruction: {instruction or 'Verify and structure the visible business information.'}"
            ),
        }
    ]
    if include_image:
        image_path = Path(evidence.derivative_path or evidence.stored_path)
        mime = "image/jpeg" if image_path.suffix.lower() in (".jpg", ".jpeg") else "image/png"
        encoded = base64.b64encode(image_path.read_bytes()).decode("ascii")
        content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}})

    url = config["base_url"].rstrip("/") + "/chat/completions"
    try:
        with httpx.Client(timeout=120) as client:
            response = client.post(
                url,
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": config["model"],
                    "messages": [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": content},
                    ],
                    "temperature": 0,
                },
            )
        response.raise_for_status()
        data = response.json()
        text = data["choices"][0]["message"]["content"]
        job.response_text = text
        job.status = "completed"
    except Exception as exc:
        logger.warning("Cloud AI request failed: %s", exc)
        job.status = "failed"
        job.error = str(exc)[:2000]
    session.flush()
    return job


def list_jobs(session: Session, evidence_id: int | None = None) -> list[dict]:
    stmt = select(CloudAIJob).order_by(CloudAIJob.id.desc())
    if evidence_id:
        stmt = stmt.where(CloudAIJob.evidence_id == evidence_id)
    return [
        {
            "id": job.id,
            "evidence_id": job.evidence_id,
            "provider": job.provider,
            "model": job.model,
            "status": job.status,
            "consent_at": job.consent_at.isoformat() if job.consent_at else None,
            "created_at": job.created_at.isoformat() if job.created_at else None,
            "response_text": job.response_text,
            "error": job.error,
        }
        for job in session.execute(stmt).scalars()
    ]
