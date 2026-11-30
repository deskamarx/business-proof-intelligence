"""Engine selection and language routing.

PaddleOCR is the primary engine for Latin and Han text.  Bengali is routed to
Tesseract because PaddleOCR 3.x ships no Bengali recogniser.  In ``auto`` mode a
fast Tesseract OSD pass detects the script first; if OSD is unavailable the
system falls back to PaddleOCR's Chinese+Latin model, which also recognises
English.
"""
from __future__ import annotations

from app.config import settings
from app.core.logging import get_logger
from app.ocr.base import OCREngine, OCRError, OCROutput
from app.ocr.paddle_engine import PaddleEngine
from app.ocr.tesseract_engine import TesseractEngine

logger = get_logger(__name__)

_paddle = PaddleEngine()
_tesseract = TesseractEngine()


def get_engine(name: str) -> OCREngine:
    normalized = (name or "").lower()
    if normalized in ("paddle", "paddleocr"):
        return _paddle
    if normalized in ("tesseract", "tess"):
        return _tesseract
    raise OCRError(f"Unknown OCR engine: {name}")


def available_engines() -> dict:
    paddle_ok = _paddle.is_available()
    tess_ok = _tesseract.is_available()
    return {
        "paddle": {
            "available": paddle_ok,
            "version": _paddle.version if paddle_ok else None,
            "languages": ["en", "zh", "auto"],
        },
        "tesseract": {
            "available": tess_ok,
            "version": _tesseract.version if tess_ok else None,
            "languages": _tesseract.list_languages() if tess_ok else [],
            "path": settings.resolved_tesseract_cmd if tess_ok else None,
        },
    }


def _route(image_path: str, language: str, preferred: str) -> tuple[str, str, str | None]:
    """Return (engine name, effective language, detected script)."""
    language = (language or "auto").lower()
    if language == "bn":
        return "tesseract", "bn", "Bengali"
    if language == "mixed":
        return "tesseract", "mixed", None
    if language == "zh":
        return ("paddle", "zh", "Han") if _paddle.is_available() else ("tesseract", "zh", "Han")
    if language == "en":
        return ("paddle", "en", "Latin") if _paddle.is_available() else ("tesseract", "en", "Latin")

    if not _paddle.is_available():
        return "tesseract", "auto", None
    if preferred == "tesseract":
        return "tesseract", "auto", None

    script = None
    if settings.auto_script_detection and _tesseract.is_available():
        script = _tesseract.detect_script(image_path)
    if script and "beng" in script.lower():
        return "tesseract", "bn", script
    if script and ("han" in script.lower() or "chinese" in script.lower()):
        return "paddle", "zh", script
    return "paddle", "en", script or "Latin (assumed)"


def recognize(image_path: str, language: str = "auto", preferred_engine: str = "paddle") -> OCROutput:
    engine_name, effective_language, script = _route(image_path, language, preferred_engine)
    engine = get_engine(engine_name)
    logger.info(
        "OCR route engine=%s language=%s script=%s", engine_name, effective_language, script
    )
    if not engine.is_available():
        fallback = _tesseract if engine_name == "paddle" else _paddle
        if fallback.is_available():
            logger.warning("Requested engine %s unavailable; using %s", engine_name, fallback.name)
            engine = fallback
            engine_name = fallback.name
        else:
            raise OCRError("No OCR engine is available. Re-run the installer.")
    output = engine.recognize(image_path, effective_language)
    if output.detected_script is None:
        output.detected_script = script
    if output.status != "failed":
        return output

    alternative = _tesseract if engine_name == "paddle" else _paddle
    if alternative.is_available():
        logger.warning("OCR engine %s failed; retrying with %s", engine_name, alternative.name)
        retry = alternative.recognize(image_path, effective_language)
        retry.raw["retry_of"] = engine_name
        retry.raw["first_error"] = output.error
        retry.detected_script = output.detected_script
        return retry
    return output
