"""PaddleOCR (CPU) engine wrapper.

The engine is a process-wide singleton per language because model loading is
expensive and the underlying predictor is not thread safe.  All calls are
serialised by a lock; the processing queue therefore runs OCR with one worker
by default, which also keeps memory within the target hardware budget.
"""
from __future__ import annotations

import os
import threading
import time
from typing import Optional

from app.config import settings
from app.core.logging import get_logger
from app.ocr.base import OCRBlockData, OCRError, OCROutput

logger = get_logger(__name__)

# Must be set before paddlex resolves its cache directory.
os.environ.setdefault("PADDLE_PDX_CACHE_HOME", str(settings.models_dir / "paddlex"))
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")

_LOCK = threading.RLock()
_CACHE: dict[str, object] = {}


def _rec_model_for(language: str) -> tuple[str, str]:
    """Return (paddle lang, recognition model name)."""
    if language in ("zh", "ch", "chinese"):
        return "ch", settings.paddle_rec_model_ch
    return "en", settings.paddle_rec_model_en


class PaddleEngine:
    name = "paddle"

    def is_available(self) -> bool:
        try:
            import paddleocr  # noqa: F401
            import paddle  # noqa: F401

            return True
        except Exception as exc:  # pragma: no cover
            logger.warning("PaddleOCR unavailable: %s", exc)
            return False

    @property
    def version(self) -> str:
        try:
            import paddle
            import paddleocr

            return f"paddleocr {paddleocr.__version__} / paddle {paddle.__version__}"
        except Exception:
            return "unknown"

    def _get_pipeline(self, language: str):
        paddle_lang, rec_model = _rec_model_for(language)
        key = f"{paddle_lang}:{rec_model}"
        with _LOCK:
            if key in _CACHE:
                return _CACHE[key]
            from paddleocr import PaddleOCR

            logger.info("Loading PaddleOCR model %s (this can take a minute)", key)
            pipeline = PaddleOCR(
                lang=paddle_lang,
                ocr_version="PP-OCRv5",
                text_detection_model_name=settings.paddle_det_model,
                text_recognition_model_name=rec_model,
                use_doc_orientation_classify=False,
                use_doc_unwarping=False,
                use_textline_orientation=False,
                enable_mkldnn=False,
                text_det_limit_side_len=settings.ocr_max_side,
                text_det_limit_type="max",
                text_rec_score_thresh=0.0,
            )
            _CACHE[key] = pipeline
            return pipeline

    def recognize(self, image_path: str, language: str = "auto", **kwargs) -> OCROutput:
        started = time.perf_counter()
        lang = language if language in ("en", "zh") else "en"
        if language in ("auto", "mixed"):
            # PP-OCRv5 Chinese recogniser covers Chinese + Latin; used for auto.
            lang = "zh"
        try:
            with _LOCK:
                pipeline = self._get_pipeline(lang)
                results = pipeline.predict(input=image_path)
                summary = None
                for result in results:
                    payload = result.json if hasattr(result, "json") else result
                    summary = payload.get("res", payload) if isinstance(payload, dict) else None
                    break
            if not summary:
                raise OCRError("PaddleOCR returned no result payload")
            texts = [str(t) for t in (summary.get("rec_texts") or [])]
            scores = [float(s) for s in (summary.get("rec_scores") or [])]
            boxes = summary.get("rec_boxes") or []
            polygons = summary.get("rec_polys") or []
            blocks: list[OCRBlockData] = []
            for index, text in enumerate(texts):
                box = boxes[index] if index < len(boxes) else None
                polygon = polygons[index] if index < len(polygons) else None
                blocks.append(
                    OCRBlockData(
                        text=text,
                        confidence=round(scores[index], 4) if index < len(scores) else None,
                        x0=int(box[0]) if box is not None and len(box) >= 4 else None,
                        y0=int(box[1]) if box is not None and len(box) >= 4 else None,
                        x1=int(box[2]) if box is not None and len(box) >= 4 else None,
                        y1=int(box[3]) if box is not None and len(box) >= 4 else None,
                        polygon=(
                            [[int(p[0]), int(p[1])] for p in polygon]
                            if polygon is not None and len(polygon) > 0
                            else None
                        ),
                        line_number=index,
                    )
                )
            mean_conf = round(sum(scores) / len(scores), 4) if scores else None
            return OCROutput(
                engine=self.name,
                engine_version=self.version,
                model_name=f"{settings.paddle_det_model}+{_rec_model_for(lang)[1]}",
                languages="zh" if lang == "zh" else "en",
                text="\n".join(t for t in texts if t.strip()),
                mean_confidence=mean_conf,
                blocks=blocks,
                raw={"texts": texts, "scores": scores},
                processing_ms=int((time.perf_counter() - started) * 1000),
                detected_script="han" if lang == "zh" else "latin",
            )
        except Exception as exc:
            logger.exception("PaddleOCR failed")
            return OCROutput(
                engine=self.name,
                engine_version=self.version,
                languages=lang,
                status="failed",
                error=str(exc),
                processing_ms=int((time.perf_counter() - started) * 1000),
            )
