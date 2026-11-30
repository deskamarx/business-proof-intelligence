"""Image loading, orientation correction and OCR-oriented normalisation.

Original files are never modified.  Everything here operates on in-memory
copies or files under ``storage/derivatives``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import cv2
import numpy as np
from PIL import ExifTags, Image, ImageOps

try:  # HEIC support is optional depending on the platform wheel.
    import pillow_heif

    pillow_heif.register_heif_opener()
    HEIF_AVAILABLE = True
except Exception:  # pragma: no cover - optional dependency
    HEIF_AVAILABLE = False


@dataclass
class LoadedImage:
    image: Image.Image
    width: int
    height: int
    mode: str
    exif: dict[str, Any] = field(default_factory=dict)
    orientation_applied: bool = False


class ImageLoadError(RuntimeError):
    pass


def load_image(path: str | Path) -> LoadedImage:
    path = Path(path)
    if not path.exists():
        raise ImageLoadError(f"file not found: {path}")
    try:
        with Image.open(path) as opened:
            opened.load()
            exif_raw = opened.getexif()
            exif = {}
            if exif_raw:
                for tag_id, value in exif_raw.items():
                    tag = ExifTags.TAGS.get(tag_id, str(tag_id))
                    if isinstance(value, bytes):
                        try:
                            value = value.decode("utf-8", errors="replace")[:500]
                        except Exception:
                            value = "<binary>"
                    exif[str(tag)] = value if isinstance(value, (str, int, float)) else str(value)
            orientation = int(exif_raw.get(274, 1)) if exif_raw else 1
            image = ImageOps.exif_transpose(opened)
            image = image.convert("RGB")
            return LoadedImage(
                image=image,
                width=image.width,
                height=image.height,
                mode=image.mode,
                exif=exif,
                orientation_applied=orientation not in (None, 1),
            )
    except ImageLoadError:
        raise
    except Exception as exc:  # corrupted / unsupported
        raise ImageLoadError(str(exc)) from exc


def pil_to_bgr(image: Image.Image) -> np.ndarray:
    return cv2.cvtColor(np.asarray(image, dtype=np.uint8), cv2.COLOR_RGB2BGR)


def _contrast_score(gray: np.ndarray) -> float:
    return float(np.std(gray))


def prepare_for_ocr(
    image: Image.Image,
    max_side: int = 2000,
    enhance: bool = True,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Return a BGR array sized for OCR plus a description of what changed."""
    meta: dict[str, Any] = {"resized": False, "enhanced": False, "scale": 1.0}
    bgr = pil_to_bgr(image)
    height, width = bgr.shape[:2]
    longest = max(height, width)
    if max_side and longest > max_side:
        scale = max_side / float(longest)
        bgr = cv2.resize(bgr, (max(1, int(width * scale)), max(1, int(height * scale))), interpolation=cv2.INTER_AREA)
        meta.update(resized=True, scale=round(scale, 4))

    if enhance:
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        if _contrast_score(gray) < 45.0:
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            enhanced_gray = clahe.apply(gray)
            bgr = cv2.cvtColor(enhanced_gray, cv2.COLOR_GRAY2BGR)
            meta["enhanced"] = True
        if gray.mean() < 50:  # very dark screenshots: gentle gamma correction
            gamma = 1.5
            table = np.array([((i / 255.0) ** (1 / gamma)) * 255 for i in range(256)]).astype("uint8")
            bgr = cv2.LUT(bgr, table)
            meta["gamma"] = gamma
    return bgr, meta


def deskew_angle(bgr: np.ndarray) -> float:
    """Estimate small skew angles from text-like connected components."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    gray = cv2.bitwise_not(gray)
    thresh = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
    coords = np.column_stack(np.where(thresh > 0))
    if coords.shape[0] < 500:
        return 0.0
    angle = cv2.minAreaRect(coords)[-1]
    if angle < -45:
        angle = 90 + angle
    if -45 <= angle < -45:
        return 0.0
    if abs(angle) > 15:
        return 0.0
    return float(angle)


def rotate(bgr: np.ndarray, angle: float) -> np.ndarray:
    if abs(angle) < 0.5:
        return bgr
    height, width = bgr.shape[:2]
    center = (width // 2, height // 2)
    matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
    return cv2.warpAffine(
        bgr, matrix, (width, height), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE
    )


def make_thumbnail(image: Image.Image, max_side: int = 480) -> Image.Image:
    thumb = image.copy()
    thumb.thumbnail((max_side, max_side), Image.LANCZOS)
    return thumb


def perceptual_hash(image: Image.Image) -> str:
    import imagehash

    return str(imagehash.phash(image))
