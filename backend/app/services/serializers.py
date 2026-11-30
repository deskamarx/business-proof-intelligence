"""Serialisation helpers shared by the API and Excel exporter."""
from __future__ import annotations

import json
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.money import from_minor
from app.models import EvidenceFile, EvidenceLink


def iso(value) -> str | None:
    if value is None:
        return None
    return value.isoformat()


def money(minor: int | None, currency: str = "BDT") -> str | None:
    value = from_minor(minor, currency)
    return str(value) if value is not None else None


def evidence_summary(evidence: EvidenceFile) -> dict:
    return {
        "id": evidence.id,
        "proof_id": evidence.proof_id,
        "filename": evidence.original_filename,
        "archive_name": evidence.archive_name,
        "internal_path": evidence.internal_path,
        "file_size": evidence.file_size,
        "width": evidence.width,
        "height": evidence.height,
        "status": evidence.status,
        "ocr_status": evidence.ocr_status,
        "verification_status": evidence.verification_status,
        "is_exact_duplicate": evidence.is_exact_duplicate,
        "is_visual_duplicate": evidence.is_visual_duplicate,
        "duplicate_of_id": evidence.duplicate_of_id,
        "thumbnail_url": f"/api/evidence/{evidence.id}/thumbnail",
        "image_url": f"/api/evidence/{evidence.id}/image",
        "imported_at": iso(evidence.imported_at),
        "processed_at": iso(evidence.processed_at),
    }


def links_for(session: Session, record_type: str, record_id: int) -> list[dict]:
    rows = session.execute(
        select(EvidenceLink).where(
            EvidenceLink.record_type == record_type,
            EvidenceLink.record_id == record_id,
        )
    ).scalars().all()
    result = []
    for link in rows:
        evidence = session.get(EvidenceFile, link.evidence_id)
        if evidence:
            result.append(
                {
                    "proof_id": evidence.proof_id,
                    "evidence_id": evidence.id,
                    "role": link.role,
                    "filename": evidence.original_filename,
                    "archive_name": evidence.archive_name,
                    "thumbnail_url": f"/api/evidence/{evidence.id}/thumbnail",
                    "image_url": f"/api/evidence/{evidence.id}/image",
                }
            )
    return result


def links_for_many(session: Session, record_type: str, record_ids: Iterable[int]) -> dict[int, list[dict]]:
    record_ids = list(record_ids)
    if not record_ids:
        return {}
    rows = session.execute(
        select(EvidenceLink).where(
            EvidenceLink.record_type == record_type,
            EvidenceLink.record_id.in_(record_ids),
        )
    ).scalars().all()
    evidence_ids = {row.evidence_id for row in rows}
    evidence_map = {}
    if evidence_ids:
        for evidence in session.execute(
            select(EvidenceFile).where(EvidenceFile.id.in_(evidence_ids))
        ).scalars():
            evidence_map[evidence.id] = evidence
    output: dict[int, list[dict]] = {}
    for row in rows:
        evidence = evidence_map.get(row.evidence_id)
        if evidence is None:
            continue
        output.setdefault(row.record_id, []).append(
            {
                "proof_id": evidence.proof_id,
                "evidence_id": evidence.id,
                "role": row.role,
                "filename": evidence.original_filename,
                "thumbnail_url": f"/api/evidence/{evidence.id}/thumbnail",
                "image_url": f"/api/evidence/{evidence.id}/image",
            }
        )
    return output


def safe_json(raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else {"value": value}
    except (ValueError, TypeError):
        return {"raw": raw}
