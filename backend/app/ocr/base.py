"""OCR engine contracts and shared data structures."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional, Protocol


class OCRError(RuntimeError):
    """Raised when an OCR engine cannot complete a request."""


@dataclass
class OCRBlockData:
    text: str
    confidence: Optional[float] = None
    x0: Optional[int] = None
    y0: Optional[int] = None
    x1: Optional[int] = None
    y1: Optional[int] = None
    polygon: Optional[list[list[int]]] = None
    line_number: Optional[int] = None
    page: int = 1


@dataclass
class OCROutput:
    engine: str
    engine_version: str = ""
    model_name: str = ""
    languages: str = ""
    text: str = ""
    mean_confidence: Optional[float] = None
    blocks: list[OCRBlockData] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)
    processing_ms: int = 0
    status: str = "completed"
    error: Optional[str] = None
    detected_script: Optional[str] = None


class OCREngine(Protocol):
    name: str

    def is_available(self) -> bool: ...

    def recognize(self, image_path: str, language: str = "auto", **kwargs) -> OCROutput: ...


SUPPORTED_LANGUAGES = ("auto", "en", "bn", "zh", "mixed")
