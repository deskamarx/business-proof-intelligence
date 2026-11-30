"""Structured application logging.

Logs are written as JSON lines to ``logs/app.log`` with rotation.  Console
output remains human readable during development.
"""
from __future__ import annotations

import json
import logging
import logging.handlers
import sys
from datetime import datetime, timezone
from pathlib import Path

from app.config import settings


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for key in ("evidence_id", "job_id", "proof_id", "event", "duration_ms"):
            value = getattr(record, key, None)
            if value is not None:
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_logging() -> None:
    settings.logs_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    if getattr(root, "_bpi_configured", False):
        return
    root.setLevel(logging.INFO)

    file_handler = logging.handlers.RotatingFileHandler(
        Path(settings.logs_dir) / "app.log",
        maxBytes=8 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(JsonFormatter())

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))

    root.addHandler(file_handler)
    root.addHandler(console)
    root._bpi_configured = True  # type: ignore[attr-defined]

    # Paddle is extremely chatty at INFO level.
    logging.getLogger("paddle").setLevel(logging.WARNING)
    logging.getLogger("paddlex").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
