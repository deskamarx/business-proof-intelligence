"""SQLite backup and restore.

Backups use SQLite's online backup API.  Original evidence files are immutable
and are never rewritten by a restore; only the database is replaced.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from app.config import settings
from app.core.logging import get_logger
from app.database.engine import engine
from app.evidence.repository import sha256_file

logger = get_logger(__name__)


def _db_path() -> Path:
    return settings.database_path


def create_backup(label: str = "") -> dict:
    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    suffix = f"_{label}" if label else ""
    target = settings.backups_dir / f"bpi_{stamp}{suffix}.sqlite3"
    source = _db_path()
    if not source.exists():
        raise FileNotFoundError("Database does not exist yet")

    source_conn = sqlite3.connect(str(source))
    target_conn = sqlite3.connect(str(target))
    try:
        source_conn.backup(target_conn)
        target_conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        target_conn.close()
        source_conn.close()

    # Verify the backup before declaring success.
    check = sqlite3.connect(str(target))
    try:
        integrity = check.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        check.close()
    if integrity != "ok":
        target.unlink(missing_ok=True)
        raise RuntimeError(f"Backup integrity check failed: {integrity}")

    manifest = {
        "created_at": datetime.now(timezone.utc).isoformat(),
        "database_file": target.name,
        "sha256": sha256_file(target),
        "size_bytes": target.stat().st_size,
        "integrity_check": integrity,
        "originals_included": False,
        "note": "Original evidence is immutable and stored under storage/originals.",
    }
    manifest_path = target.with_suffix(".json")
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    logger.info("Backup created: %s", target.name)
    return {"name": target.name, "path": str(target), "manifest": manifest}


def list_backups() -> list[dict]:
    settings.backups_dir.mkdir(parents=True, exist_ok=True)
    result = []
    for path in sorted(settings.backups_dir.glob("*.sqlite3"), key=lambda p: p.stat().st_mtime, reverse=True):
        manifest_path = path.with_suffix(".json")
        manifest = {}
        if manifest_path.exists():
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            except ValueError:
                manifest = {}
        result.append({
            "name": path.name,
            "size_bytes": path.stat().st_size,
            "modified_at": datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(),
            "manifest": manifest,
        })
    return result


def restore_backup(name: str, confirmation: str) -> dict:
    if confirmation.strip().upper() != "RESTORE":
        raise ValueError("Restore requires the confirmation text RESTORE")
    safe_name = Path(name).name
    source = settings.backups_dir / safe_name
    if not source.exists() or source.suffix.lower() != ".sqlite3":
        raise FileNotFoundError(safe_name)

    check = sqlite3.connect(str(source))
    try:
        integrity = check.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        check.close()
    if integrity != "ok":
        raise RuntimeError(f"Backup integrity check failed: {integrity}")

    pre = create_backup("pre_restore")
    db_path = _db_path()
    engine.dispose()
    for suffix in ("-wal", "-shm"):
        Path(str(db_path) + suffix).unlink(missing_ok=True)
    shutil.copy2(source, db_path)
    logger.warning("Database restored from %s (pre-restore backup: %s)", safe_name, pre["name"])
    return {"restored": safe_name, "pre_restore_backup": pre["name"], "integrity_check": integrity}
