"""Tesseract 5 engine wrapper (Bengali + secondary engine).

Uses the portable Tesseract build in ``tools/tesseract`` by default.  The
engine executes Tesseract as a subprocess with TSV output so word-level
confidence and bounding boxes are preserved.
"""
from __future__ import annotations

import os
import re
import subprocess
import time
from functools import lru_cache
from pathlib import Path
from typing import Optional

from app.config import settings
from app.core.logging import get_logger
from app.ocr.base import OCRBlockData, OCROutput

logger = get_logger(__name__)

_LANG_MAP = {
    "en": "eng",
    "bn": "ben",
    "zh": "chi_sim",
    "auto": "eng+ben+chi_sim",
    "mixed": "eng+ben+chi_sim",
}


def _tesseract_paths() -> tuple[str, Optional[str]]:
    command = str(Path(settings.resolved_tesseract_cmd).resolve()) if os.path.sep in settings.resolved_tesseract_cmd else settings.resolved_tesseract_cmd
    tessdata = Path(command).parent / "tessdata"
    prefix = str(tessdata) if tessdata.exists() else os.environ.get("TESSDATA_PREFIX")
    return command, prefix


class TesseractEngine:
    name = "tesseract"

    def is_available(self) -> bool:
        command, _ = _tesseract_paths()
        try:
            proc = subprocess.run(
                [command, "--version"],
                capture_output=True, text=True, timeout=20,
                cwd=str(Path(command).parent),
            )
            return proc.returncode == 0
        except Exception:
            return False

    @property
    def version(self) -> str:
        command, _ = _tesseract_paths()
        try:
            proc = subprocess.run(
                [command, "--version"], capture_output=True, text=True, timeout=20,
                cwd=str(Path(command).parent),
            )
            first = (proc.stdout or proc.stderr).splitlines()[0]
            return first.strip()
        except Exception:
            return "unknown"

    @lru_cache(maxsize=1)
    def list_languages(self) -> list[str]:
        command, _ = _tesseract_paths()
        try:
            proc = subprocess.run(
                [command, "--list-langs"], capture_output=True, text=True, timeout=20,
                cwd=str(Path(command).parent),
            )
            return [line.strip() for line in (proc.stdout or "").splitlines()[1:] if line.strip()]
        except Exception:
            return []

    def detect_script(self, image_path: str) -> Optional[str]:
        """Best-effort script detection via Tesseract OSD (may return None)."""
        command, prefix = _tesseract_paths()
        if not self.is_available():
            return None
        if "osd" not in self.list_languages():
            return None
        env = os.environ.copy()
        if prefix:
            env["TESSDATA_PREFIX"] = prefix
        try:
            proc = subprocess.run(
                [command, str(Path(image_path).resolve()), "stdout", "--psm", "0"],
                capture_output=True, text=True, timeout=25, encoding="utf-8", errors="replace",
                cwd=str(Path(command).parent), env=env,
            )
            output = (proc.stdout or "") + (proc.stderr or "")
            match = re.search(r"Script:\s*([A-Za-z]+)", output)
            if match:
                return match.group(1)
        except Exception as exc:
            logger.debug("OSD failed: %s", exc)
        return None

    def recognize(self, image_path: str, language: str = "auto", psm: Optional[int] = None, **kwargs) -> OCROutput:
        started = time.perf_counter()
        command, prefix = _tesseract_paths()
        tesseract_lang = _LANG_MAP.get(language, "eng")
        psm_value = str(psm or settings.tesseract_psm)
        env = os.environ.copy()
        if prefix:
            env["TESSDATA_PREFIX"] = prefix
        try:
            proc = subprocess.run(
                [command, str(Path(image_path).resolve()), "stdout", "-l", tesseract_lang, "--psm", psm_value, "tsv"],
                capture_output=True, text=True, timeout=180, encoding="utf-8", errors="replace",
                cwd=str(Path(command).parent), env=env,
            )
        except Exception as exc:
            return OCROutput(engine=self.name, engine_version=self.version, languages=tesseract_lang,
                             status="failed", error=str(exc),
                             processing_ms=int((time.perf_counter() - started) * 1000))
        if proc.returncode != 0:
            return OCROutput(engine=self.name, engine_version=self.version, languages=tesseract_lang,
                             status="failed", error=(proc.stderr or "tesseract failed")[:1000],
                             processing_ms=int((time.perf_counter() - started) * 1000))

        lines: dict[tuple[int, int, int, int], list[dict]] = {}
        for raw_line in proc.stdout.splitlines():
            parts = raw_line.split("\t")
            if len(parts) < 12 or parts[0] != "5":
                continue
            try:
                page = int(parts[1]); block = int(parts[2]); par = int(parts[3]); line = int(parts[4])
                left = int(parts[6]); top = int(parts[7]); width = int(parts[8]); height = int(parts[9])
                conf = float(parts[10])
            except ValueError:
                continue
            text = parts[11].strip()
            if not text:
                continue
            key = (page, block, par, line)
            lines.setdefault(key, []).append(
                {"text": text, "conf": conf, "x0": left, "y0": top, "x1": left + width, "y1": top + height}
            )

        blocks: list[OCRBlockData] = []
        confidences: list[float] = []
        for index, (key, words) in enumerate(sorted(lines.items())):
            text = " ".join(w["text"] for w in words)
            confs = [w["conf"] for w in words if w["conf"] >= 0]
            confidence = (sum(confs) / len(confs) / 100.0) if confs else None
            if confidence is not None:
                confidences.append(confidence)
            blocks.append(
                OCRBlockData(
                    text=text,
                    confidence=round(confidence, 4) if confidence is not None else None,
                    x0=min(w["x0"] for w in words),
                    y0=min(w["y0"] for w in words),
                    x1=max(w["x1"] for w in words),
                    y1=max(w["y1"] for w in words),
                    line_number=index,
                    page=key[0],
                )
            )
        text = "\n".join(b.text for b in blocks)
        return OCROutput(
            engine=self.name,
            engine_version=self.version,
            model_name=f"tesseract {tesseract_lang} psm{psm_value}",
            languages=tesseract_lang,
            text=text,
            mean_confidence=round(sum(confidences) / len(confidences), 4) if confidences else None,
            blocks=blocks,
            raw={"lang": tesseract_lang, "psm": psm_value},
            processing_ms=int((time.perf_counter() - started) * 1000),
        )
