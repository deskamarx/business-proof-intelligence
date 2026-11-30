"""Application settings persisted in SQLite (values may be secrets)."""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.secrets import protect, unprotect
from app.models import AppSetting

SECRET_KEYS = {"cloud_ai_api_key"}


def get_setting(session: Session, key: str, default: Any = None) -> Any:
    row = session.get(AppSetting, key)
    if row is None:
        return default
    try:
        value = json.loads(row.value_json)
    except (ValueError, TypeError):
        value = row.value_json
    if key in SECRET_KEYS and isinstance(value, str) and value:
        return unprotect(value)
    return value


def set_setting(session: Session, key: str, value: Any, secret: bool | None = None) -> None:
    is_secret = key in SECRET_KEYS if secret is None else secret
    if key in SECRET_KEYS and isinstance(value, str) and value:
        stored = protect(value)
    else:
        stored = value
    row = session.get(AppSetting, key)
    if row is None:
        row = AppSetting(key=key, value_json=json.dumps(stored, ensure_ascii=False), is_secret=is_secret)
        session.add(row)
    else:
        row.value_json = json.dumps(stored, ensure_ascii=False)
        row.is_secret = is_secret
    session.flush()


def all_settings(session: Session, include_secrets: bool = False) -> dict:
    output = {}
    for row in session.execute(select(AppSetting)).scalars():
        try:
            value = json.loads(row.value_json)
        except (ValueError, TypeError):
            value = row.value_json
        if row.key in SECRET_KEYS and not include_secrets:
            output[row.key] = "********" if value else ""
        else:
            output[row.key] = value
    return output


def public_settings(session: Session) -> dict:
    output = all_settings(session, include_secrets=False)
    # Never leak the ciphertext either.
    if output.get("cloud_ai_api_key") not in ("", "********", None):
        output["cloud_ai_api_key"] = "********"
    return output
