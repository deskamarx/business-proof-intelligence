"""Image preparation for OCR.  Derivatives live separately from originals."""
from __future__ import annotations

import json
from pathlib import Path

import cv2

from app.config import settings
from app.core.logging import get_logger
from app.evidence.repository import write_thumbnail
from app.models import EvidenceFile
from app.ocr.preprocessing import ImageLoadError, load_image, prepare_for_ocr

logger = get_logger(__name__)


def prepare_derivative(evidence: EvidenceFile) -> tuple[str, dict]:
    """Load the original, correct orientation and write an OCR derivative.

    Returns the path that OCR should read and a metadata dictionary.  The
    original file is never touched.
    """
    original = Path(evidence.stored_path)
    if not original.exists():
        raise FileNotFoundError(f"Original evidence missing: {original}")

    loaded = load_image(original)
    bgr, meta = prepare_for_ocr(loaded.image, max_side=settings.ocr_max_side, enhance=True)

    if not evidence.thumbnail_path or not Path(evidence.thumbnail_path).exists():
        evidence.thumbnail_path = write_thumbnail(loaded.image, evidence.proof_id)

    evidence.width = loaded.width
    evidence.height = loaded.height
    if loaded.exif:
        evidence.exif_json = json.dumps(loaded.exif, ensure_ascii=False, default=str)

    needs_derivative = (
        meta.get("resized") or meta.get("enhanced") or meta.get("gamma")
        or loaded.orientation_applied or original.suffix.lower() in (".heic", ".heif")
    )
    if not needs_derivative and settings.ocr_max_side >= max(loaded.width, loaded.height):
        return str(original), {**meta, "derivative": False, "orientation_applied": loaded.orientation_applied}

    derivative_dir = settings.derivatives_dir / evidence.proof_id
    derivative_dir.mkdir(parents=True, exist_ok=True)
    target = derivative_dir / f"{evidence.proof_id}_ocr.jpg"
    ok, encoded = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
    if not ok:
        raise RuntimeError("Failed to encode OCR derivative")
    target.write_bytes(encoded.tobytes())
    evidence.derivative_path = str(target)
    return str(target), {**meta, "derivative": True, "orientation_applied": loaded.orientation_applied}
