"""Audit trail helper."""
from __future__ import annotations

import json

from sqlalchemy.orm import Session

from app.models import AuditLog


def audit(
    session: Session,
    action: str,
    entity_type: str,
    entity_id: str | int | None = None,
    before=None,
    after=None,
    actor: str = "local-user",
    ip_address: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        actor=actor,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        before_json=json.dumps(before, ensure_ascii=False, default=str) if before is not None else None,
        after_json=json.dumps(after, ensure_ascii=False, default=str) if after is not None else None,
        ip_address=ip_address,
    )
    session.add(entry)
    return entry
