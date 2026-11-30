"""Reconciliation summaries and ledgers."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.engine import get_db
from app.reconciliation.finance import (
    customer_ledger, finance_summary, inventory_summary, supplier_ledger, unmatched_invoices,
)

router = APIRouter(prefix="/api/reconciliation", tags=["reconciliation"])


@router.get("/summary")
def summary(db: Session = Depends(get_db)):
    return finance_summary(db)


@router.get("/customers")
def customers(db: Session = Depends(get_db)):
    return {"items": customer_ledger(db)}


@router.get("/suppliers")
def suppliers(db: Session = Depends(get_db)):
    return {"items": supplier_ledger(db)}


@router.get("/unmatched")
def unmatched(db: Session = Depends(get_db)):
    return unmatched_invoices(db)


@router.get("/inventory")
def inventory(db: Session = Depends(get_db)):
    return inventory_summary(db)
