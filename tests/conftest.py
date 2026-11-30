"""Shared pytest fixtures for Business Proof Intelligence.

The application reads its configuration at import time, so the environment is
prepared *before* any ``app.*`` module is imported.  Every test receives a
fresh schema in a throw-away directory; the real project database and storage
are never touched.
"""
from __future__ import annotations

import io
import os
import shutil
import tempfile
import zipfile
from pathlib import Path

import pytest

TEST_ROOT = Path(tempfile.mkdtemp(prefix="bpi-pytest-"))
for variable, subdirectory in (
    ("BPI_DATABASE_DIR", "database"),
    ("BPI_STORAGE_DIR", "storage"),
    ("BPI_EXPORTS_DIR", "exports"),
    ("BPI_BACKUPS_DIR", "backups"),
    ("BPI_LOGS_DIR", "logs"),
):
    (TEST_ROOT / subdirectory).mkdir(parents=True, exist_ok=True)
    os.environ[variable] = str(TEST_ROOT / subdirectory)
os.environ["BPI_DISABLE_WORKER"] = "1"
os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"
os.environ.setdefault("PYTHONIOENCODING", "utf-8")

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app.database.base import Base  # noqa: E402
from app.database.engine import SessionLocal, engine  # noqa: E402
from app.database.migrations import run_migrations  # noqa: E402
from app.ocr.base import OCRBlockData, OCROutput  # noqa: E402

FONT_DIR = Path(r"C:\Windows\Fonts")


def pytest_sessionfinish(session, exitstatus):  # noqa: ARG001
    shutil.rmtree(TEST_ROOT, ignore_errors=True)


@pytest.fixture()
def fresh_db():
    """Recreate the whole schema for one test."""
    engine.dispose()
    Base.metadata.drop_all(bind=engine)
    run_migrations()
    yield
    engine.dispose()


@pytest.fixture()
def db(fresh_db):
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(fresh_db):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        yield test_client


# --------------------------------------------------------------------- files
def font_for(language: str = "en") -> str:
    candidates = {
        "bn": ["Nirmala.ttc", "Nirmala.ttf", "vrinda.ttf"],
        "zh": ["msyh.ttc", "simsun.ttc", "simhei.ttf"],
        "en": ["arial.ttf", "segoeui.ttf", "calibri.ttf"],
    }[language]
    for name in candidates:
        path = FONT_DIR / name
        if path.exists():
            return str(path)
    raise pytest.skip(f"No system font available for {language}")


def render_text(
    path: Path,
    lines: list[str],
    *,
    language: str = "en",
    size: int = 56,
    width: int = 1500,
    height: int = 900,
) -> Path:
    """Render clean text onto a white page; good enough for a real OCR check."""
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(font_for(language), size)
    y = 48
    for line in lines:
        draw.text((56, y), line, fill="black", font=font)
        y += int(size * 1.65)
    image.save(path, format="JPEG", quality=95)
    return path


def image_bytes(lines: list[str], *, language: str = "en", size: int = 48) -> bytes:
    buffer = io.BytesIO()
    height = 80 + int(size * 1.65) * len(lines)
    image = Image.new("RGB", (1400, max(height, 400)), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(font_for(language), size)
    y = 30
    for line in lines:
        draw.text((30, y), line, fill="black", font=font)
        y += int(size * 1.65)
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def make_zip(path: Path, entries: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return path


def make_traversal_zip(path: Path) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("../../escaped.txt", b"should never be written")
        archive.writestr("images/ok.png", image_bytes(["hello"]))
    return path


def fake_ocr(text: str, confidence: float = 0.91) -> OCROutput:
    lines = [line for line in text.splitlines() if line.strip()]
    blocks = [
        OCRBlockData(text=line, confidence=confidence, line_number=index + 1,
                     x0=10, y0=10 + index * 20, x1=400, y1=30 + index * 20)
        for index, line in enumerate(lines)
    ]
    return OCROutput(
        engine="paddle", engine_version="test", model_name="test-model",
        languages="en", text=text, mean_confidence=confidence, blocks=blocks,
        raw={"test": True}, processing_ms=1, detected_script="Latin",
    )


@pytest.fixture()
def make_evidence(db):
    """Create one evidence row from raw image bytes without touching a ZIP."""
    from app.evidence.repository import make_proof_id, proof_id_sequence, store_evidence_bytes

    counter = {"value": proof_id_sequence(db)}

    def _make(data: bytes, filename: str = "sample.png", path: str = "sample.png"):
        counter["value"] += 1
        proof_id = make_proof_id(counter["value"])
        record = store_evidence_bytes(
            db,
            proof_id=proof_id,
            original_filename=filename,
            data=data,
            archive_name="test.zip",
            archive_sha256="a" * 64,
            internal_path=f"{path}-{counter['value']}",
        )
        db.commit()
        return record

    return _make
