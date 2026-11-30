"""Human-facing identifier generation (PRF-000001, SALE-000001, ...)."""
from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session


def next_sequence(session: Session, model, column, prefix: str, width: int = 6) -> str:
    """Allocate the next identifier for a table based on the maximum existing suffix.

    Runs inside the caller's transaction.  IDs are cheap, human readable and
    never reused (the sequence is derived from stored rows only).
    """
    existing = session.execute(select(column).where(column.like(f"{prefix}-%"))).scalars().all()
    maximum = 0
    for value in existing:
        if not value:
            continue
        try:
            maximum = max(maximum, int(str(value).rsplit("-", 1)[1]))
        except (ValueError, IndexError):
            continue
    return f"{prefix}-{maximum + 1:0{width}d}"


def count_rows(session: Session, model, *conditions) -> int:
    stmt = select(func.count()).select_from(model)
    if conditions:
        stmt = stmt.where(*conditions)
    return int(session.execute(stmt).scalar_one())
