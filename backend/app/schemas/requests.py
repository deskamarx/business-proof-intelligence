"""Request bodies for the API."""
from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ImportPathRequest(BaseModel):
    path: str = Field(min_length=3)
    original_filename: str | None = None


class ProcessRequest(BaseModel):
    evidence_ids: list[int] | None = None
    engine: Literal["paddle", "tesseract"] | None = None
    language: Literal["auto", "en", "bn", "zh", "mixed"] | None = None
    force: bool = False
    include_processed: bool = False
    start: bool = True


class EvidenceUpdateRequest(BaseModel):
    notes: str | None = None
    verification_status: Literal["unverified", "verified", "disputed", "rejected"] | None = None
    readable: bool | None = None
    language_hint: str | None = None


class RecordUpdateRequest(BaseModel):
    changes: dict[str, Any]


class VerifyRequest(BaseModel):
    notes: str | None = None


class LinkRequest(BaseModel):
    record_type: str
    record_id: int
    role: str = "supports"


class DuplicateRequest(BaseModel):
    duplicate_of_proof: str = Field(min_length=4)


class VerificationActionRequest(BaseModel):
    action: Literal[
        "approve", "reject", "edit", "unreadable", "duplicate", "link", "note", "reprocess", "dispute"
    ]
    record_type: str | None = None
    changes: dict[str, Any] | None = None
    notes: str | None = None
    duplicate_of_proof: str | None = None
    link_record_type: str | None = None
    link_record_id: int | None = None
    engine: Literal["paddle", "tesseract"] | None = None
    language: Literal["auto", "en", "bn", "zh", "mixed"] | None = None


class MatchActionRequest(BaseModel):
    notes: str | None = None


class DiscrepancyUpdateRequest(BaseModel):
    status: Literal["open", "resolved", "ignored"]
    notes: str | None = None


class SettingsUpdateRequest(BaseModel):
    values: dict[str, Any]


class CloudProcessRequest(BaseModel):
    evidence_id: int
    consent: bool = False
    include_image: bool = False
    instruction: str = ""


class CloudPreviewRequest(BaseModel):
    evidence_id: int
    include_image: bool = False


class ExportRequest(BaseModel):
    filename: str | None = None


class BackupRequest(BaseModel):
    label: str = "manual"


class RestoreRequest(BaseModel):
    name: str
    confirmation: str
