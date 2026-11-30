"""Evidence, import batches and OCR storage models."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, utcnow


class ImportBatch(Base, TimestampMixin):
    __tablename__ = "import_batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    batch_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    archive_name: Mapped[str] = mapped_column(String(512), nullable=False)
    archive_path: Mapped[Optional[str]] = mapped_column(String(1024))
    archive_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    archive_size: Mapped[int] = mapped_column(Integer, default=0)
    file_count: Mapped[int] = mapped_column(Integer, default=0)
    imported_count: Mapped[int] = mapped_column(Integer, default=0)
    exact_duplicate_count: Mapped[int] = mapped_column(Integer, default=0)
    visual_duplicate_count: Mapped[int] = mapped_column(Integer, default=0)
    unsupported_count: Mapped[int] = mapped_column(Integer, default=0)
    corrupted_count: Mapped[int] = mapped_column(Integer, default=0)
    skipped_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    evidence_files: Mapped[list["EvidenceFile"]] = relationship(back_populates="batch")


class EvidenceFile(Base, TimestampMixin):
    __tablename__ = "evidence_files"
    __table_args__ = (
        UniqueConstraint("archive_sha256", "internal_path", name="uq_evidence_archive_path"),
        Index("ix_evidence_status_ocr", "status", "ocr_status"),
        Index("ix_evidence_phash_bands", "phash_b0", "phash_b1", "phash_b2", "phash_b3"),
        Index("ix_evidence_sha256", "sha256"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    proof_id: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    batch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("import_batches.id", ondelete="SET NULL"))

    original_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    archive_name: Mapped[str] = mapped_column(String(512), nullable=False)
    archive_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    internal_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    stored_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    thumbnail_path: Mapped[Optional[str]] = mapped_column(String(1024))
    derivative_path: Mapped[Optional[str]] = mapped_column(String(1024))

    sha256: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    file_ext: Mapped[Optional[str]] = mapped_column(String(16))
    mime_type: Mapped[Optional[str]] = mapped_column(String(64))
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    width: Mapped[Optional[int]] = mapped_column(Integer)
    height: Mapped[Optional[int]] = mapped_column(Integer)
    phash: Mapped[Optional[str]] = mapped_column(String(64))
    phash_b0: Mapped[Optional[int]] = mapped_column(Integer)
    phash_b1: Mapped[Optional[int]] = mapped_column(Integer)
    phash_b2: Mapped[Optional[int]] = mapped_column(Integer)
    phash_b3: Mapped[Optional[int]] = mapped_column(Integer)
    exif_json: Mapped[Optional[str]] = mapped_column(Text)

    status: Mapped[str] = mapped_column(String(24), default="imported", index=True)
    ocr_status: Mapped[str] = mapped_column(String(24), default="pending", index=True)
    verification_status: Mapped[str] = mapped_column(String(24), default="unverified", index=True)
    is_exact_duplicate: Mapped[bool] = mapped_column(Boolean, default=False)
    is_visual_duplicate: Mapped[bool] = mapped_column(Boolean, default=False)
    duplicate_of_id: Mapped[Optional[int]] = mapped_column(ForeignKey("evidence_files.id", ondelete="SET NULL"))
    duplicate_distance: Mapped[Optional[int]] = mapped_column(Integer)
    language_hint: Mapped[Optional[str]] = mapped_column(String(16))
    readable: Mapped[Optional[bool]] = mapped_column(Boolean)
    error_message: Mapped[Optional[str]] = mapped_column(Text)
    notes: Mapped[Optional[str]] = mapped_column(Text)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    batch: Mapped[Optional[ImportBatch]] = relationship(back_populates="evidence_files")
    duplicate_of: Mapped[Optional["EvidenceFile"]] = relationship(remote_side="EvidenceFile.id")
    ocr_results: Mapped[list["OCRResult"]] = relationship(
        back_populates="evidence", cascade="all, delete-orphan"
    )


class OCRResult(Base):
    __tablename__ = "ocr_results"
    __table_args__ = (
        Index("ix_ocr_evidence_current", "evidence_id", "is_current"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    evidence_id: Mapped[int] = mapped_column(ForeignKey("evidence_files.id", ondelete="CASCADE"), nullable=False)
    engine: Mapped[str] = mapped_column(String(32), nullable=False)
    engine_version: Mapped[Optional[str]] = mapped_column(String(64))
    model_name: Mapped[Optional[str]] = mapped_column(String(128))
    languages: Mapped[Optional[str]] = mapped_column(String(64))
    text: Mapped[str] = mapped_column(Text, default="")
    mean_confidence: Mapped[Optional[float]] = mapped_column(Float)
    block_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(24), default="completed", index=True)
    processing_ms: Mapped[Optional[int]] = mapped_column(Integer)
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    raw_json: Mapped[Optional[str]] = mapped_column(Text)
    error: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    evidence: Mapped[EvidenceFile] = relationship(back_populates="ocr_results")
    blocks: Mapped[list["OCRBlock"]] = relationship(
        back_populates="ocr_result", cascade="all, delete-orphan", order_by="OCRBlock.block_index"
    )


class OCRBlock(Base):
    __tablename__ = "ocr_blocks"

    id: Mapped[int] = mapped_column(primary_key=True)
    ocr_result_id: Mapped[int] = mapped_column(ForeignKey("ocr_results.id", ondelete="CASCADE"), nullable=False)
    block_index: Mapped[int] = mapped_column(Integer, default=0)
    line_number: Mapped[Optional[int]] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[Optional[float]] = mapped_column(Float)
    x0: Mapped[Optional[int]] = mapped_column(Integer)
    y0: Mapped[Optional[int]] = mapped_column(Integer)
    x1: Mapped[Optional[int]] = mapped_column(Integer)
    y1: Mapped[Optional[int]] = mapped_column(Integer)
    polygon_json: Mapped[Optional[str]] = mapped_column(Text)
    page: Mapped[int] = mapped_column(Integer, default=1)

    ocr_result: Mapped[OCRResult] = relationship(back_populates="blocks")
