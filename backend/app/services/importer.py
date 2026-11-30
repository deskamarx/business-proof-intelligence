"""Safe ZIP archive ingestion.

Security properties:
* path traversal, absolute paths and drive letters are rejected;
* encrypted entries are recorded as unsupported;
* declared uncompressed size, per-file size, entry count and compression ratio
  are bounded;
* free disk space is checked before extraction;
* original archives are never modified or deleted.

Re-importing the same archive is idempotent thanks to the unique
(archive_sha256, internal_path) constraint and per-entry existence checks.
"""
from __future__ import annotations

import json
import threading
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.core.logging import get_logger
from app.evidence.repository import (
    disk_free_gb, make_proof_id, proof_id_sequence, sha256_file, store_evidence_bytes,
)
from app.models import EvidenceFile, ImportBatch

logger = get_logger(__name__)

IMPORT_LOCK = threading.Lock()

IMAGE_EXTENSIONS = set(settings.allowed_image_extensions)


class ZipSafetyError(RuntimeError):
    pass


def _normalise_member(name: str) -> str:
    return name.replace("\\", "/")


def _validate_member(name: str) -> str:
    normalised = _normalise_member(name)
    if "\x00" in normalised:
        raise ZipSafetyError("Archive contains a filename with a null byte")
    if normalised.startswith("/"):
        raise ZipSafetyError(f"Absolute path in archive: {name}")
    parts = normalised.split("/")
    if any(part == ".." for part in parts):
        raise ZipSafetyError(f"Path traversal attempt in archive: {name}")
    if len(parts[0]) >= 2 and parts[0][1] == ":":
        raise ZipSafetyError(f"Drive-letter path in archive: {name}")
    return normalised


def _next_batch_code(session: Session) -> str:
    from sqlalchemy import func

    value = session.execute(func.max(ImportBatch.batch_code)).scalar_one_or_none()
    if not value:
        return "BATCH-000001"
    try:
        return f"BATCH-{int(str(value).rsplit('-', 1)[1]) + 1:06d}"
    except (ValueError, IndexError):
        return f"BATCH-{int(datetime.now(timezone.utc).timestamp())}"


def validate_archive(zf: zipfile.ZipFile) -> dict:
    infos = zf.infolist()
    files = [i for i in infos if not i.is_dir()]
    if len(files) > settings.max_files_per_zip:
        raise ZipSafetyError(
            f"Archive has {len(files)} files, above the configured limit of {settings.max_files_per_zip}"
        )
    total_uncompressed = sum(i.file_size for i in files)
    total_compressed = sum(max(i.compress_size, 1) for i in files)
    if total_uncompressed > settings.max_extracted_gb * (1024 ** 3):
        raise ZipSafetyError(
            f"Archive would expand to {total_uncompressed / (1024**3):.1f} GB, above the "
            f"limit of {settings.max_extracted_gb} GB"
        )
    ratio = total_uncompressed / max(total_compressed, 1)
    if ratio > settings.max_compression_ratio and total_uncompressed > 50 * 1024 * 1024:
        raise ZipSafetyError(
            f"Suspicious compression ratio ({ratio:.0f}:1). Possible ZIP bomb."
        )
    for info in files:
        _validate_member(info.filename)
    free = disk_free_gb(settings.originals_dir)
    needed = total_uncompressed / (1024 ** 3) + settings.min_free_gb_after_extract
    if free < needed:
        raise ZipSafetyError(
            f"Not enough free disk space: {free:.1f} GB available, {needed:.1f} GB required"
        )
    return {
        "files": len(files),
        "total_uncompressed": total_uncompressed,
        "total_compressed": total_compressed,
        "ratio": round(ratio, 2),
        "free_gb": round(free, 2),
    }


def import_archive(
    archive_path: str | Path,
    session: Session,
    original_filename: str | None = None,
    batch_id: int | None = None,
    archive_sha: str | None = None,
) -> ImportBatch:
    archive_path = Path(archive_path)
    if not archive_path.exists():
        raise FileNotFoundError(archive_path)
    original_filename = original_filename or archive_path.name
    archive_sha = archive_sha or sha256_file(archive_path)
    archive_size = archive_path.stat().st_size

    with IMPORT_LOCK:
        if batch_id is not None:
            batch = session.get(ImportBatch, batch_id)
            if batch is None:
                raise LookupError(f"Import batch {batch_id} not found")
            batch.archive_path = str(archive_path)
            batch.archive_sha256 = archive_sha
            batch.archive_size = archive_size
            batch.status = "importing"
            session.commit()
        else:
            existing = session.execute(
                select(ImportBatch).where(
                    ImportBatch.archive_sha256 == archive_sha,
                    ImportBatch.status == "completed",
                )
            ).scalars().first()
            if existing is not None:
                logger.info("Archive already imported; returning existing batch %s", existing.batch_code)
                return existing

            batch = ImportBatch(
                batch_code=_next_batch_code(session),
                archive_name=original_filename,
                archive_path=str(archive_path),
                archive_sha256=archive_sha,
                archive_size=archive_size,
                status="importing",
            )
            session.add(batch)
            session.commit()

        try:
            return _import_entries(archive_path, archive_sha, batch, session)
        except ZipSafetyError as exc:
            batch.status = "rejected"
            batch.error_message = str(exc)
            batch.completed_at = datetime.now(timezone.utc)
            session.commit()
            logger.warning("Archive rejected: %s", exc)
            raise
        except Exception as exc:
            batch.status = "failed"
            batch.error_message = str(exc)[:2000]
            batch.completed_at = datetime.now(timezone.utc)
            session.commit()
            logger.exception("Archive import failed")
            raise


def _import_entries(archive_path: Path, archive_sha: str, batch: ImportBatch, session: Session) -> ImportBatch:
    try:
        zf = zipfile.ZipFile(archive_path)
    except zipfile.BadZipFile as exc:
        raise ZipSafetyError(f"Not a valid ZIP archive: {exc}") from exc

    with zf:
        stats = validate_archive(zf)
        batch.file_count = stats["files"]
        session.commit()

        proof_counter = proof_id_sequence(session)
        imported = exact_dups = visual_dups = unsupported = corrupted = skipped = 0

        for info in zf.infolist():
            if info.is_dir():
                continue
            internal_path = _normalise_member(info.filename)
            try:
                _validate_member(info.filename)
            except ZipSafetyError:
                raise
            filename = internal_path.rsplit("/", 1)[-1]
            extension = Path(filename).suffix.lower()

            already = session.execute(
                select(EvidenceFile.id).where(
                    EvidenceFile.archive_sha256 == archive_sha,
                    EvidenceFile.internal_path == internal_path,
                )
            ).scalar_one_or_none()
            if already:
                skipped += 1
                continue

            proof_counter += 1
            proof_id = make_proof_id(proof_counter)

            if extension not in IMAGE_EXTENSIONS:
                unsupported += 1
                session.add(
                    EvidenceFile(
                        proof_id=proof_id,
                        batch_id=batch.id,
                        original_filename=filename,
                        archive_name=batch.archive_name,
                        archive_sha256=archive_sha,
                        internal_path=internal_path,
                        stored_path="",
                        file_ext=extension,
                        file_size=info.file_size,
                        status="unsupported",
                        ocr_status="skipped",
                        error_message="Unsupported file type",
                    )
                )
                _checkpoint(session, batch, imported, exact_dups, visual_dups, unsupported, corrupted, skipped)
                continue

            if info.file_size > settings.max_single_file_mb * 1024 * 1024:
                unsupported += 1
                session.add(
                    EvidenceFile(
                        proof_id=proof_id, batch_id=batch.id, original_filename=filename,
                        archive_name=batch.archive_name, archive_sha256=archive_sha,
                        internal_path=internal_path, stored_path="", file_ext=extension,
                        file_size=info.file_size, status="unsupported", ocr_status="skipped",
                        error_message=f"File exceeds the {settings.max_single_file_mb} MB per-file limit",
                    )
                )
                _checkpoint(session, batch, imported, exact_dups, visual_dups, unsupported, corrupted, skipped)
                continue

            if info.flag_bits & 0x1:
                unsupported += 1
                session.add(
                    EvidenceFile(
                        proof_id=proof_id, batch_id=batch.id, original_filename=filename,
                        archive_name=batch.archive_name, archive_sha256=archive_sha,
                        internal_path=internal_path, stored_path="", file_ext=extension,
                        file_size=info.file_size, status="unsupported", ocr_status="skipped",
                        error_message="Encrypted ZIP entry is not supported",
                    )
                )
                _checkpoint(session, batch, imported, exact_dups, visual_dups, unsupported, corrupted, skipped)
                continue

            try:
                with zf.open(info, "r") as stream:
                    data = stream.read(settings.max_single_file_mb * 1024 * 1024 + 1)
                if len(data) > settings.max_single_file_mb * 1024 * 1024:
                    raise ZipSafetyError(f"Entry {internal_path} exceeded the per-file size limit")
            except (RuntimeError, zipfile.BadZipFile, OSError) as exc:
                corrupted += 1
                session.add(
                    EvidenceFile(
                        proof_id=proof_id, batch_id=batch.id, original_filename=filename,
                        archive_name=batch.archive_name, archive_sha256=archive_sha,
                        internal_path=internal_path, stored_path="", file_ext=extension,
                        file_size=info.file_size, status="corrupted", ocr_status="skipped",
                        error_message=f"Could not extract: {exc}",
                    )
                )
                _checkpoint(session, batch, imported, exact_dups, visual_dups, unsupported, corrupted, skipped)
                continue

            try:
                record = store_evidence_bytes(
                    session,
                    proof_id=proof_id,
                    original_filename=filename,
                    data=data,
                    archive_name=batch.archive_name,
                    archive_sha256=archive_sha,
                    internal_path=internal_path,
                    batch_id=batch.id,
                )
                if record.status == "corrupted":
                    corrupted += 1
                else:
                    imported += 1
                    if record.is_exact_duplicate:
                        exact_dups += 1
                    if record.is_visual_duplicate:
                        visual_dups += 1
                session.commit()
            except IntegrityError:
                session.rollback()
                skipped += 1
            except Exception as exc:
                session.rollback()
                corrupted += 1
                logger.exception("Failed to store %s", internal_path)
                session.add(
                    EvidenceFile(
                        proof_id=proof_id, batch_id=batch.id, original_filename=filename,
                        archive_name=batch.archive_name, archive_sha256=archive_sha,
                        internal_path=internal_path, stored_path="", file_ext=extension,
                        file_size=info.file_size, status="corrupted", ocr_status="skipped",
                        error_message=f"Storage error: {exc}"[:1000],
                    )
                )
                session.commit()

            _checkpoint(session, batch, imported, exact_dups, visual_dups, unsupported, corrupted, skipped)

        batch.status = "completed"
        batch.imported_count = imported
        batch.exact_duplicate_count = exact_dups
        batch.visual_duplicate_count = visual_dups
        batch.unsupported_count = unsupported
        batch.corrupted_count = corrupted
        batch.skipped_count = skipped
        batch.completed_at = datetime.now(timezone.utc)
        batch.error_message = None
        session.commit()
        logger.info(
            "Import completed batch=%s imported=%s duplicates=%s unsupported=%s corrupted=%s",
            batch.batch_code, imported, exact_dups + visual_dups, unsupported, corrupted,
        )
        return batch


def _checkpoint(session, batch, imported, exact_dups, visual_dups, unsupported, corrupted, skipped) -> None:
    batch.imported_count = imported
    batch.exact_duplicate_count = exact_dups
    batch.visual_duplicate_count = visual_dups
    batch.unsupported_count = unsupported
    batch.corrupted_count = corrupted
    batch.skipped_count = skipped
    session.commit()
