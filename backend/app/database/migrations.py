"""Schema creation and versioned migrations.

Version 1 represents the initial complete schema.  Future changes append a
``MIGRATIONS`` entry and the runner applies each missing version in order.
"""
from __future__ import annotations

from sqlalchemy import inspect, text

from app.config import settings
from app.database.engine import SessionLocal, create_all, engine
from app.core.logging import get_logger
from app.models.reference import AppSetting, SchemaMigration

logger = get_logger(__name__)

MIGRATIONS: list[tuple[int, str, str | None]] = [
    (1, "initial schema", None),
]


def _applied_versions() -> set[int]:
    inspector = inspect(engine)
    if "schema_migrations" not in inspector.get_table_names():
        return set()
    with engine.connect() as conn:
        return {row[0] for row in conn.execute(text("SELECT version FROM schema_migrations"))}


def run_migrations() -> dict:
    create_all()
    applied = _applied_versions()
    newly: list[int] = []
    with SessionLocal() as session:
        for version, name, sql in MIGRATIONS:
            if version in applied:
                continue
            if sql:
                session.execute(text(sql))
            session.add(SchemaMigration(version=version, name=name))
            newly.append(version)
        # Seed default settings that the UI can edit.
        defaults = {
            "ocr_engine": settings.ocr_engine,
            "ocr_language": settings.ocr_language,
            "image_workers": settings.image_workers,
            "ocr_workers": settings.ocr_workers,
            "auto_classify": settings.auto_classify,
            "auto_extract": settings.auto_extract,
            "auto_match": settings.auto_match,
            "cloud_ai_enabled": False,
            "cloud_ai_provider": "",
            "cloud_ai_base_url": "",
            "cloud_ai_model": "",
            "cloud_ai_api_key": "",
            "phash_distance": settings.phash_distance,
            "temp_cleanup_hours": settings.temp_cleanup_hours,
        }
        import json

        for key, value in defaults.items():
            if session.get(AppSetting, key) is None:
                session.add(
                    AppSetting(
                        key=key,
                        value_json=json.dumps(value),
                        is_secret=key == "cloud_ai_api_key",
                    )
                )
        session.commit()
    logger.info("Database migrations complete", extra={"event": "migrations"})
    return {"applied": sorted(applied | set(newly)), "new": newly}
