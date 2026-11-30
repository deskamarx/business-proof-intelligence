"""Dashboard metrics and trends."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.engine import get_db
from app.models import EvidenceFile, ExportHistory, ImportBatch, OCRResult, Sale, Transaction
from app.services.dashboard import dashboard_summary
from app.services.serializers import iso

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("")
def summary(db: Session = Depends(get_db), days: int = Query(30, ge=1, le=365)):
    data = dashboard_summary(db)
    start = datetime.now(timezone.utc) - timedelta(days=days - 1)

    def daily(column) -> dict[str, int]:
        rows = db.execute(
            select(func.date(column), func.count())
            .where(column >= start)
            .group_by(func.date(column))
        ).all()
        return {str(day): int(count) for day, count in rows if day}

    evidence_trend = daily(EvidenceFile.imported_at)
    processed_trend = daily(EvidenceFile.processed_at)
    sales_trend: dict[str, int] = {}
    sales_amount: dict[str, int] = {}
    for day, count, total in db.execute(
        select(func.date(Sale.sale_date), func.count(), func.coalesce(func.sum(Sale.total_minor), 0))
        .where(Sale.sale_date >= start)
        .group_by(func.date(Sale.sale_date))
    ).all():
        if day:
            sales_trend[str(day)] = int(count)
            sales_amount[str(day)] = int(total or 0)
    payments_trend: dict[str, int] = {}
    for day, count, total in db.execute(
        select(func.date(Transaction.txn_date), func.count(), func.coalesce(func.sum(Transaction.amount_minor), 0))
        .where(Transaction.txn_date >= start)
        .group_by(func.date(Transaction.txn_date))
    ).all():
        if day:
            payments_trend[str(day)] = int(count)

    today = datetime.now(timezone.utc).date()
    trend = []
    for offset in range(days - 1, -1, -1):
        day = (today - timedelta(days=offset)).isoformat()
        trend.append({
            "date": day,
            "imported": evidence_trend.get(day, 0),
            "processed": processed_trend.get(day, 0),
            "sales": sales_trend.get(day, 0),
            "sales_minor": sales_amount.get(day, 0),
            "payments": payments_trend.get(day, 0),
        })

    recent_imports = db.execute(
        select(ImportBatch).order_by(ImportBatch.id.desc()).limit(5)
    ).scalars().all()
    recent_exports = db.execute(
        select(ExportHistory).order_by(ExportHistory.id.desc()).limit(5)
    ).scalars().all()
    evidence_with_ocr = int(db.execute(
        select(func.count()).select_from(OCRResult).where(OCRResult.is_current.is_(True))
    ).scalar_one())

    return {
        **data,
        "trend": trend,
        "ocr_results": evidence_with_ocr,
        "recent_imports": [
            {"id": batch.id, "code": batch.batch_code, "archive": batch.archive_name,
             "status": batch.status, "files": batch.file_count, "imported": batch.imported_count,
             "created_at": iso(batch.created_at)}
            for batch in recent_imports
        ],
        "recent_exports": [
            {"id": item.id, "filename": item.filename, "status": item.status,
             "size_bytes": item.file_size, "created_at": iso(item.created_at)}
            for item in recent_exports
        ],
    }
