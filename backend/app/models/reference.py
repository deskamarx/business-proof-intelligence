"""Evidence links, reconciliation, verification, exports and settings."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean, DateTime, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, utcnow


class EvidenceLink(Base):
    __tablename__ = "evidence_links"
    __table_args__ = (
        UniqueConstraint("evidence_id", "record_type", "record_id", "role", name="uq_evidence_link"),
        Index("ix_link_record", "record_type", "record_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    evidence_id: Mapped[int] = mapped_column(ForeignKey("evidence_files.id", ondelete="CASCADE"), nullable=False)
    record_type: Mapped[str] = mapped_column(String(32), nullable=False)
    record_id: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String(32), default="supports")
    created_by: Mapped[str] = mapped_column(String(64), default="system")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ReconciliationMatch(Base, TimestampMixin):
    __tablename__ = "reconciliation_matches"
    __table_args__ = (
        Index("ix_match_status", "status"),
        Index("ix_match_left", "left_type", "left_id"),
        Index("ix_match_right", "right_type", "right_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    match_code: Mapped[str] = mapped_column(String(32), unique=True)
    match_type: Mapped[str] = mapped_column(String(48), nullable=False)
    left_type: Mapped[str] = mapped_column(String(32), nullable=False)
    left_id: Mapped[int] = mapped_column(Integer, nullable=False)
    right_type: Mapped[str] = mapped_column(String(32), nullable=False)
    right_id: Mapped[int] = mapped_column(Integer, nullable=False)
    score: Mapped[float] = mapped_column(Float, default=0.0)
    criteria_json: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="proposed", index=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[Optional[str]] = mapped_column(String(64))
    notes: Mapped[Optional[str]] = mapped_column(Text)


class Discrepancy(Base, TimestampMixin):
    __tablename__ = "discrepancies"
    __table_args__ = (Index("ix_disc_status", "status"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    discrepancy_code: Mapped[str] = mapped_column(String(32), unique=True)
    discrepancy_type: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), default="medium")
    description: Mapped[str] = mapped_column(Text, nullable=False)
    record_type: Mapped[Optional[str]] = mapped_column(String(32))
    record_id: Mapped[Optional[int]] = mapped_column(Integer)
    evidence_id: Mapped[Optional[int]] = mapped_column(ForeignKey("evidence_files.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(24), default="open", index=True)
    details_json: Mapped[Optional[str]] = mapped_column(Text)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class VerificationQueueItem(Base, TimestampMixin):
    __tablename__ = "verification_queue"
    __table_args__ = (Index("ix_vq_status_priority", "status", "priority"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    item_type: Mapped[str] = mapped_column(String(32), nullable=False)
    item_id: Mapped[int] = mapped_column(Integer, nullable=False)
    evidence_id: Mapped[Optional[int]] = mapped_column(ForeignKey("evidence_files.id", ondelete="CASCADE"))
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=100)
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True)
    assigned_to: Mapped[Optional[str]] = mapped_column(String(64))
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    resolution_note: Mapped[Optional[str]] = mapped_column(Text)


class ExportHistory(Base):
    __tablename__ = "export_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    path: Mapped[str] = mapped_column(String(1024), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="running")
    sheet_counts_json: Mapped[Optional[str]] = mapped_column(Text)
    record_counts_json: Mapped[Optional[str]] = mapped_column(Text)
    manifest_json: Mapped[Optional[str]] = mapped_column(Text)
    file_size: Mapped[Optional[int]] = mapped_column(Integer)
    error: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    value_json: Mapped[str] = mapped_column(Text, default="null")
    is_secret: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SchemaMigration(Base):
    __tablename__ = "schema_migrations"

    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
