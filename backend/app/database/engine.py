"""Database engine, session factory and SQLite pragmas."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.database.base import Base
import app.models  # noqa: F401  (register all tables)


def _sqlite_url(path=None) -> str:
    return f"sqlite:///{path or settings.database_path}"


engine = create_engine(
    _sqlite_url(),
    connect_args={"check_same_thread": False, "timeout": 30},
    future=True,
    pool_pre_ping=True,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, _connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.execute("PRAGMA busy_timeout=30000")
    cursor.execute("PRAGMA temp_store=MEMORY")
    cursor.execute("PRAGMA cache_size=-64000")
    cursor.close()


SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False, future=True)


def create_all() -> None:
    Base.metadata.create_all(bind=engine)


def database_stats() -> dict:
    with engine.connect() as conn:
        page_count = conn.execute(text("PRAGMA page_count")).scalar_one()
        page_size = conn.execute(text("PRAGMA page_size")).scalar_one()
        journal = conn.execute(text("PRAGMA journal_mode")).scalar_one()
    return {"size_bytes": int(page_count) * int(page_size), "journal_mode": str(journal)}


@contextmanager
def session_scope() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    """FastAPI dependency."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
