"""End-to-end processing of a single evidence file.

Each evidence file is committed independently.  An image is only marked
``processed`` after its OCR result, classification and extracted records are
safely committed, which makes interruption recovery lossless.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from sqlalchemy import select

from app.classification import classify
from app.core.logging import get_logger
from app.database.engine import session_scope
from app.extraction import build_records
from app.models import EvidenceFile, OCRBlock, OCRResult, ProcessingLog
from app.ocr import recognize
from app.services.image_processor import prepare_derivative

logger = get_logger(__name__)

PROCESSABLE_STATUSES = ("imported", "queued", "processed", "failed")


class ProcessingError(RuntimeError):
    pass


def _log(session, evidence_id: int | None, message: str, level: str = "info", context: dict | None = None) -> None:
    session.add(
        ProcessingLog(
            evidence_id=evidence_id, level=level, message=message[:4000],
            context_json=json.dumps(context or {}, ensure_ascii=False, default=str),
        )
    )


def process_evidence(
    evidence_id: int,
    engine: str | None = None,
    language: str | None = None,
    force: bool = False,
    use_derivative: bool = True,
) -> dict[str, Any]:
    start = time.perf_counter()
    with session_scope() as session:
        evidence = session.get(EvidenceFile, evidence_id)
        if evidence is None:
            raise ProcessingError(f"Evidence {evidence_id} not found")
        if evidence.status in ("unsupported", "corrupted"):
            return {"evidence_id": evidence_id, "status": "skipped", "reason": f"File status is {evidence.status}"}
        if evidence.status == "processed" and not force:
            return {"evidence_id": evidence_id, "status": "skipped", "reason": "Already processed"}
        evidence.status = "processing"
        evidence.ocr_status = "processing"
        evidence.error_message = None
        _log(session, evidence_id, "Processing started", context={"engine": engine, "language": language})
        session.flush()
        proof_id = evidence.proof_id
        ocr_engine = engine or "paddle"
        ocr_language = language or "auto"

    try:
        with session_scope() as session:
            evidence = session.get(EvidenceFile, evidence_id)
            try:
                image_path, meta = prepare_derivative(evidence)
            except Exception as exc:
                raise ProcessingError(f"Image preparation failed: {exc}") from exc
            _log(session, evidence_id, "Image prepared", context=meta)

        ocr_output = recognize(image_path, language=ocr_language, preferred_engine=ocr_engine)
        if ocr_output.status == "failed":
            raise ProcessingError(f"OCR failed: {ocr_output.error}")

        with session_scope() as session:
            evidence = session.get(EvidenceFile, evidence_id)
            previous = session.execute(
                select(OCRResult).where(
                    OCRResult.evidence_id == evidence_id, OCRResult.is_current.is_(True)
                )
            ).scalars().all()
            for old in previous:
                old.is_current = False

            result = OCRResult(
                evidence_id=evidence_id,
                engine=ocr_output.engine,
                engine_version=ocr_output.engine_version,
                model_name=ocr_output.model_name,
                languages=ocr_output.languages,
                text=ocr_output.text,
                mean_confidence=ocr_output.mean_confidence,
                block_count=len(ocr_output.blocks),
                status="completed",
                processing_ms=ocr_output.processing_ms,
                is_current=True,
                raw_json=json.dumps(ocr_output.raw, ensure_ascii=False, default=str)[:20000],
            )
            session.add(result)
            session.flush()
            for index, block in enumerate(ocr_output.blocks):
                session.add(
                    OCRBlock(
                        ocr_result_id=result.id,
                        block_index=index,
                        line_number=block.line_number,
                        text=block.text,
                        confidence=block.confidence,
                        x0=block.x0, y0=block.y0, x1=block.x1, y1=block.y1,
                        polygon_json=json.dumps(block.polygon) if block.polygon else None,
                        page=block.page,
                    )
                )
            evidence.language_hint = (
                "bn" if "beng" in (ocr_output.detected_script or "").lower()
                else "zh" if "han" in (ocr_output.detected_script or "").lower()
                else "en"
            )
            evidence.readable = bool(ocr_output.text.strip())
            evidence.ocr_status = "done" if ocr_output.text.strip() else "empty"
            _log(
                session, evidence_id, "OCR completed",
                context={
                    "engine": ocr_output.engine, "confidence": ocr_output.mean_confidence,
                    "blocks": len(ocr_output.blocks), "ms": ocr_output.processing_ms,
                },
            )

            classifications = classify(ocr_output.text)
            build_summary = build_records(session, evidence, result, classifications, ocr_output.text)

            evidence.status = "processed"
            evidence.processed_at = datetime.now(timezone.utc)
            evidence.error_message = None
            _log(
                session, evidence_id, "Structured extraction completed",
                context={
                    "primary_category": build_summary["primary_category"],
                    "records": build_summary["records_created"],
                },
            )
            session.flush()

        # Matching is best-effort and never blocks the evidence commit.
        match_count = 0
        try:
            from app.config import settings
            from app.reconciliation.matcher import run_matching_for_evidence

            if settings.auto_match:
                with session_scope() as session:
                    match_count = run_matching_for_evidence(session, evidence_id)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Auto-matching failed for evidence %s: %s", evidence_id, exc)

        elapsed = int((time.perf_counter() - start) * 1000)
        return {
            "evidence_id": evidence_id,
            "proof_id": proof_id,
            "status": "processed",
            "ocr_engine": ocr_output.engine,
            "ocr_confidence": ocr_output.mean_confidence,
            "text_length": len(ocr_output.text),
            "categories": build_summary["categories"],
            "primary_category": build_summary["primary_category"],
            "records_created": build_summary["records_created"],
            "matches": match_count,
            "duration_ms": elapsed,
        }
    except Exception as exc:
        logger.exception("Processing failed for evidence %s", evidence_id)
        with session_scope() as session:
            evidence = session.get(EvidenceFile, evidence_id)
            if evidence is not None:
                evidence.status = "failed"
                evidence.ocr_status = "failed"
                evidence.error_message = str(exc)[:2000]
            _log(session, evidence_id, f"Processing failed: {exc}", level="error")
        raise
