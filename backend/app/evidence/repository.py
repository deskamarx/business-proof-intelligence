"""Evidence storage: proof IDs, hashing, thumbnails and duplicate detection."""
from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
from pathlib import Path
from typing import Optional

from PIL import Image
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.config import settings
from app.core.logging import get_logger
from app.models import EvidenceFile
from app.ocr.preprocessing import ImageLoadError, load_image, make_thumbnail, perceptual_hash

logger = get_logger(__name__)

_WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10)),
}


def sanitize_filename(name: str, fallback: str = "evidence") -> str:
    name = (name or "").replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\x00-\x1f<>:\"|?*]", "_", name).strip(" .")
    if not name:
        return fallback
    stem, dot, ext = name.rpartition(".")
    if not dot:
        stem, ext = name, ""
    if stem.upper() in _WINDOWS_RESERVED:
        stem = f"_{stem}"
    stem = stem[:160]
    ext = ext[:16]
    return f"{stem}.{ext}" if ext else stem


def sha256_file(path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_stream(stream, chunk_size: int = 1024 * 1024) -> tuple[str, int]:
    digest = hashlib.sha256()
    total = 0
    while True:
        chunk = stream.read(chunk_size)
        if not chunk:
            break
        total += len(chunk)
        digest.update(chunk)
    return digest.hexdigest(), total


def phash_bands(phash_hex: str) -> tuple[int, int, int, int]:
    value = int(phash_hex, 16) if phash_hex else 0
    return (
        (value >> 48) & 0xFFFF,
        (value >> 32) & 0xFFFF,
        (value >> 16) & 0xFFFF,
        value & 0xFFFF,
    )


def hamming_distance(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def proof_id_sequence(session: Session) -> int:
    value = session.execute(
        select(func.max(EvidenceFile.proof_id)).where(EvidenceFile.proof_id.like("PRF-%"))
    ).scalar_one_or_none()
    if not value:
        return 0
    try:
        return int(str(value).rsplit("-", 1)[1])
    except (ValueError, IndexError):
        return 0


def make_proof_id(sequence: int) -> str:
    return f"PRF-{sequence:06d}"


def evidence_dir(proof_id: str) -> Path:
    path = settings.originals_dir / proof_id
    path.mkdir(parents=True, exist_ok=True)
    return path


def thumbnail_path_for(proof_id: str) -> Path:
    directory = settings.thumbnails_dir / proof_id[:7]
    directory.mkdir(parents=True, exist_ok=True)
    return directory / f"{proof_id}.jpg"


def write_thumbnail(image: Image.Image, proof_id: str) -> str:
    target = thumbnail_path_for(proof_id)
    thumb = make_thumbnail(image)
    thumb.save(target, format="JPEG", quality=82, optimize=True)
    return str(target)


def inspect_image(path: Path) -> dict:
    """Return dimensions, EXIF and perceptual hash. Raises ImageLoadError."""
    loaded = load_image(path)
    return {
        "width": loaded.width,
        "height": loaded.height,
        "exif": loaded.exif,
        "orientation_applied": loaded.orientation_applied,
        "phash": perceptual_hash(loaded.image),
        "thumbnail_source": loaded.image,
    }


def find_exact_duplicate(session: Session, sha: str, exclude_id: int | None = None) -> Optional[EvidenceFile]:
    if not sha:
        return None
    stmt = (
        select(EvidenceFile)
        .where(EvidenceFile.sha256 == sha, EvidenceFile.status.in_(("imported", "processed", "queued")))
        .order_by(EvidenceFile.id)
    )
    if exclude_id:
        stmt = stmt.where(EvidenceFile.id != exclude_id)
    return session.execute(stmt).scalars().first()


def find_visual_duplicate(
    session: Session, phash_hex: str, threshold: int | None = None, exclude_id: int | None = None
) -> Optional[tuple[EvidenceFile, int]]:
    if not phash_hex:
        return None
    threshold = settings.phash_distance if threshold is None else threshold
    b0, b1, b2, b3 = phash_bands(phash_hex)
    stmt = select(EvidenceFile).where(
        EvidenceFile.phash.is_not(None),
        or_(
            EvidenceFile.phash_b0 == b0,
            EvidenceFile.phash_b1 == b1,
            EvidenceFile.phash_b2 == b2,
            EvidenceFile.phash_b3 == b3,
        ),
    )
    if exclude_id:
        stmt = stmt.where(EvidenceFile.id != exclude_id)
    best: tuple[EvidenceFile, int] | None = None
    for candidate in session.execute(stmt).scalars():
        if not candidate.phash:
            continue
        distance = hamming_distance(phash_hex, candidate.phash)
        if distance <= threshold and (best is None or distance < best[1]):
            best = (candidate, distance)
    return best


def store_evidence_bytes(
    session: Session,
    *,
    proof_id: str,
    original_filename: str,
    data: bytes,
    archive_name: str,
    archive_sha256: str,
    internal_path: str,
    batch_id: int | None = None,
    sha: str | None = None,
) -> EvidenceFile:
    """Persist bytes for one evidence file and detect duplicates."""
    import json

    safe_name = sanitize_filename(original_filename, fallback=proof_id)
    directory = evidence_dir(proof_id)
    target = directory / f"{proof_id}__{safe_name}"
    target.write_bytes(data)
    sha = sha or hashlib.sha256(data).hexdigest()

    exact = find_exact_duplicate(session, sha)
    record = EvidenceFile(
        proof_id=proof_id,
        batch_id=batch_id,
        original_filename=original_filename,
        archive_name=archive_name,
        archive_sha256=archive_sha256,
        internal_path=internal_path,
        stored_path=str(target),
        sha256=sha,
        file_ext=Path(original_filename).suffix.lower(),
        file_size=len(data),
        status="imported",
        ocr_status="pending",
        verification_status="unverified",
    )

    if exact is not None:
        record.is_exact_duplicate = True
        record.duplicate_of_id = exact.id
        # Share bytes via a hard link to avoid duplicating large archives.
        try:
            target.unlink(missing_ok=True)
            os.link(exact.stored_path, target)
        except OSError:
            target.write_bytes(data)

    try:
        info = inspect_image(target)
        record.width = info["width"]
        record.height = info["height"]
        record.phash = info["phash"]
        record.phash_b0, record.phash_b1, record.phash_b2, record.phash_b3 = phash_bands(info["phash"])
        record.exif_json = json.dumps(info["exif"], ensure_ascii=False, default=str)
        session.add(record)
        session.flush()
        record.thumbnail_path = write_thumbnail(info["thumbnail_source"], proof_id)
        if exact is None:
            visual = find_visual_duplicate(session, info["phash"], exclude_id=record.id)
            if visual:
                record.is_visual_duplicate = True
                record.duplicate_of_id = record.duplicate_of_id or visual[0].id
                record.duplicate_distance = visual[1]
        record.status = "queued"
    except ImageLoadError as exc:
        record.status = "corrupted"
        record.ocr_status = "skipped"
        record.error_message = f"Unreadable image: {exc}"
        session.add(record)
        session.flush()
    return record


def delete_derived_files(evidence: EvidenceFile) -> None:
    """Remove derivatives only; never original evidence."""
    for candidate in (evidence.derivative_path, evidence.thumbnail_path):
        if candidate:
            try:
                Path(candidate).unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove derivative %s", candidate)


def disk_free_gb(path: Path | None = None) -> float:
    usage = shutil.disk_usage(path or settings.project_root)
    return usage.free / (1024 ** 3)


def format_bytes(size: int) -> str:
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(size)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"
