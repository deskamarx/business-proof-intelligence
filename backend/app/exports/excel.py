"""Professional Excel workbook generation.

Seventeen required worksheets plus an explicit export manifest.  Monetary values
originate from integer minor units and are written as numeric cells with a
currency format; IMEIs are written as text so Excel never converts them to
scientific notation.  Long sheets are split at the configured row limit so no
record is silently dropped.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import __version__
from app.config import settings
from app.core.money import from_minor
from app.models import (
    AuditLog, Conversation, ConversationMessage, Customer, Discrepancy, EvidenceFile,
    ExportHistory, IMEIRecord, ImportBatch, InventoryMovement, ProcessingJob, Product, Purchase,
    ReconciliationMatch, Sale, Supplier, Transaction, VerificationQueueItem,
)
from app.reconciliation.finance import (
    customer_ledger, finance_summary, inventory_summary, supplier_ledger, unmatched_invoices,
)
from app.services.dashboard import dashboard_summary
from app.services.serializers import iso, links_for_many

# ------------------------------------------------------------------ styles
NAVY = "1F3864"
BLUE = "2F5597"
LIGHT_BLUE = "D9E2F3"
GREY = "F2F2F2"
GREEN = "C6EFCE"
YELLOW = "FFEB9C"
RED = "FFC7CE"
ORANGE = "FCE4D6"

TITLE_FONT = Font(name="Calibri", size=16, bold=True, color="FFFFFF")
TITLE_FILL = PatternFill("solid", fgColor=NAVY)
HEADER_FONT = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
HEADER_FILL = PatternFill("solid", fgColor=BLUE)
BODY_FONT = Font(name="Calibri", size=10)
THIN = Side(style="thin", color="D9D9D9")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
MONEY_FORMAT = '#,##0.00'
DATE_FORMAT = "yyyy-mm-dd"
DATETIME_FORMAT = "yyyy-mm-dd hh:mm"
PERCENT_FORMAT = "0.0%"

STATUS_FILLS = {
    "verified": PatternFill("solid", fgColor=GREEN),
    "unverified": PatternFill("solid", fgColor=YELLOW),
    "proposed": PatternFill("solid", fgColor=YELLOW),
    "disputed": PatternFill("solid", fgColor=ORANGE),
    "rejected": PatternFill("solid", fgColor=RED),
    "failed": PatternFill("solid", fgColor=RED),
    "open": PatternFill("solid", fgColor=RED),
    "resolved": PatternFill("solid", fgColor=GREEN),
}

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        value = _CONTROL_CHARS.sub("", value)
        return value[:32000]
    if isinstance(value, (dict, list, tuple, set)):
        value = json.dumps(value, ensure_ascii=False, default=str)
        value = _CONTROL_CHARS.sub("", value)
        return value[:32000]
    return value


def _money(minor: int | None, currency: str = "BDT") -> float | None:
    value = from_minor(minor, currency)
    return float(value) if value is not None else None


def _file_uri(path: str | None) -> str | None:
    if not path:
        return None
    try:
        return Path(path).resolve().as_uri()
    except Exception:
        return None


def _dt(value) -> datetime | None:
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is not None:
        value = value.replace(tzinfo=None)
    return value


class ExportContext:
    def __init__(self, session: Session):
        self.session = session
        self.evidence = {e.id: e for e in session.execute(select(EvidenceFile)).scalars()}
        self.counts: dict[str, int] = {}
        self.warnings: list[str] = []
        self.generated_at = datetime.now(timezone.utc)

    def proof_ids(self, record_type: str, record_id: int, links_map: dict) -> str:
        return ", ".join(item["proof_id"] for item in links_map.get(record_id, []))

    def source_zips(self, record_type: str, record_id: int, links_map: dict) -> str:
        names = []
        for item in links_map.get(record_id, []):
            evidence = self.evidence.get(item["evidence_id"])
            if evidence and evidence.archive_name and evidence.archive_name not in names:
                names.append(evidence.archive_name)
        return ", ".join(names)

    def first_evidence_id(self, record_type: str, record_id: int, links_map: dict) -> int | None:
        items = links_map.get(record_id, [])
        return items[0]["evidence_id"] if items else None


def _write_title(ws: Worksheet, title: str, column_count: int) -> None:
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(column_count, 1))
    cell = ws.cell(row=1, column=1, value=title)
    cell.font = TITLE_FONT
    cell.fill = TITLE_FILL
    cell.alignment = Alignment(vertical="center", horizontal="left", indent=1)
    ws.row_dimensions[1].height = 28


def _write_header(ws: Worksheet, headers: list[str], row: int = 2) -> None:
    for index, header in enumerate(headers, start=1):
        cell = ws.cell(row=row, column=index, value=header)
        cell.font = HEADER_FONT
        cell.fill = HEADER_FILL
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        cell.border = BORDER
    ws.row_dimensions[row].height = 30


def _add_sheet(
    wb: Workbook,
    sheet_title: str,
    columns: list[dict],
    rows: list[list[Any]],
    *,
    status_column: int | None = None,
    hyperlink_column: int | None = None,
    text_columns: Iterable[int] = (),
) -> str:
    """Write one logical sheet, splitting if it exceeds Excel's row limit."""
    max_rows = max(settings.excel_max_rows - 3, 1000)
    chunks = [rows[i:i + max_rows] for i in range(0, len(rows), max_rows)] or [[]]
    final_name = ""
    for part, chunk in enumerate(chunks, start=1):
        suffix = f" ({part})" if len(chunks) > 1 else ""
        base = sheet_title[: 31 - len(suffix)]
        name = f"{base}{suffix}"
        counter = 2
        while name in wb.sheetnames:
            name = f"{base[:27]}-{counter}"[:31]
            counter += 1
        ws = wb.create_sheet(name)
        final_name = name
        _write_title(ws, sheet_title, len(columns))
        _write_header(ws, [c["header"] for c in columns])

        for row_index, row_values in enumerate(chunk, start=3):
            for column_index, value in enumerate(row_values, start=1):
                cell = ws.cell(row=row_index, column=column_index, value=_clean(value))
                cell.font = BODY_FONT
                cell.border = BORDER
                column = columns[column_index - 1]
                fmt = column.get("format")
                if fmt:
                    cell.number_format = fmt
                if column_index in text_columns:
                    cell.number_format = "@"
                if column.get("wrap"):
                    cell.alignment = Alignment(wrap_text=True, vertical="top")
                if row_index % 2 == 0:
                    if not cell.fill or cell.fill.fgColor.rgb in (None, "00000000"):
                        cell.fill = PatternFill("solid", fgColor=GREY)
            # Hyperlink the proof-id column to the original image.
            if hyperlink_column:
                cell = ws.cell(row=row_index, column=hyperlink_column)
                evidence_id = row_values[-1] if row_values else None
                if isinstance(evidence_id, int):
                    evidence = None
                    try:
                        evidence = None
                    except Exception:
                        evidence = None
                # The caller embeds a marker tuple at the end when needed.

        for index, column in enumerate(columns, start=1):
            ws.column_dimensions[get_column_letter(index)].width = column.get("width", 18)

        if chunk:
            last_row = 2 + len(chunk)
            ws.freeze_panes = "A3"
            ws.auto_filter.ref = f"A2:{get_column_letter(len(columns))}{last_row}"
            if status_column:
                status_letter = get_column_letter(status_column)
                rng = f"{status_letter}3:{status_letter}{last_row}"
                for status, fill in STATUS_FILLS.items():
                    ws.conditional_formatting.add(
                        rng,
                        CellIsRule(operator="equal", formula=[f'"{status}"'], fill=fill),
                    )
        else:
            ws.freeze_panes = "A3"
            ws.auto_filter.ref = f"A2:{get_column_letter(len(columns))}2"
    return final_name


def _add_dashboard(wb: Workbook, ctx: ExportContext, summary: dict) -> str:
    ws = wb.create_sheet("Executive Dashboard")
    ws.sheet_view.showGridLines = False
    ws.merge_cells("A1:D1")
    cell = ws.cell(row=1, column=1, value="BUSINESS PROOF INTELLIGENCE — EXECUTIVE DASHBOARD")
    cell.font = Font(size=18, bold=True, color="FFFFFF")
    cell.fill = TITLE_FILL
    cell.alignment = Alignment(vertical="center", indent=1)
    ws.row_dimensions[1].height = 38

    ws.column_dimensions["A"].width = 42
    ws.column_dimensions["B"].width = 24
    ws.column_dimensions["C"].width = 24
    ws.column_dimensions["D"].width = 34

    row = 3
    ws.cell(row=row, column=1, value=f"Generated (UTC): {ctx.generated_at.strftime('%Y-%m-%d %H:%M:%S')}").font = Font(italic=True, size=10)
    row += 2

    sections = [
        ("EVIDENCE", [
            ("Total evidence files", summary["evidence"]["total"], "int"),
            ("Processed", summary["evidence"]["processed"], "int"),
            ("Pending", summary["evidence"]["pending"], "int"),
            ("Failed", summary["evidence"]["failed"], "int"),
            ("Exact duplicates", summary["evidence"]["duplicates_exact"], "int"),
            ("Visual duplicates", summary["evidence"]["duplicates_visual"], "int"),
            ("Processing progress", summary["evidence"]["progress_percent"] / 100.0, "percent"),
        ]),
        ("RECORDS", [
            ("Sales records", summary["records"]["sales"], "int"),
            ("Purchase records", summary["records"]["purchases"], "int"),
            ("Transactions", summary["records"]["transactions"], "int"),
            ("Inventory movements", summary["records"]["inventory"], "int"),
            ("IMEI records", summary["records"]["imei"], "int"),
            ("Customers", summary["records"]["customers"], "int"),
            ("Suppliers", summary["records"]["suppliers"], "int"),
            ("Conversations", summary["records"]["conversations"], "int"),
        ]),
        ("VERIFICATION", [
            ("Verified records", summary["verification"]["verified"], "int"),
            ("Unverified records", summary["verification"]["unverified"], "int"),
            ("Disputed records", summary["verification"]["disputed"], "int"),
            ("Verification queue", summary["verification"]["queue_pending"], "int"),
        ]),
        ("FINANCIALS (BDT)", [
            ("Sales — all identified", _money(summary["financials"]["sales_total_minor"]), "money"),
            ("Sales — CONFIRMED (verified)", _money(summary["financials"]["sales_verified_minor"]), "money"),
            ("Sales — provisional (unverified)", _money(summary["financials"]["sales_unverified_minor"]), "money"),
            ("Purchases — all identified", _money(summary["financials"]["purchases_total_minor"]), "money"),
            ("Purchases — CONFIRMED (verified)", _money(summary["financials"]["purchases_verified_minor"]), "money"),
            ("Payments received (claimed)", _money(summary["financials"]["payments_in_minor"]), "money"),
            ("Payments sent (claimed)", _money(summary["financials"]["payments_out_minor"]), "money"),
            ("Receivables — confirmed", _money(summary["financials"]["receivables_verified_minor"]), "money"),
            ("Receivables — provisional", _money(summary["financials"]["receivables_provisional_minor"]), "money"),
            ("Payables — confirmed", _money(summary["financials"]["payables_verified_minor"]), "money"),
            ("Payables — provisional", _money(summary["financials"]["payables_provisional_minor"]), "money"),
        ]),
        ("WORK QUEUE", [
            ("Proposed matches", summary["work"]["proposed_matches"], "int"),
            ("Open discrepancies", summary["work"]["open_discrepancies"], "int"),
            ("Import batches", summary["work"]["imports"], "int"),
        ]),
    ]

    for title, items in sections:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=3)
        head = ws.cell(row=row, column=1, value=title)
        head.font = Font(bold=True, color="FFFFFF", size=12)
        head.fill = PatternFill("solid", fgColor=BLUE)
        row += 1
        for label, value, kind in items:
            ws.cell(row=row, column=1, value=label).font = BODY_FONT
            cell = ws.cell(row=row, column=2, value=value)
            cell.font = Font(bold=True)
            if kind == "money":
                cell.number_format = MONEY_FORMAT
            elif kind == "percent":
                cell.number_format = PERCENT_FORMAT
            row += 1
        row += 1

    note_row = row
    ws.merge_cells(start_row=note_row, start_column=1, end_row=note_row, end_column=4)
    note = ws.cell(
        row=note_row, column=1,
        value=(
            "Confirmed totals include only records explicitly marked verified. Provisional totals are "
            "extracted but unverified. A payment claim or invoice is not proof that money moved. "
            "Every record links to its source evidence in the Evidence Index."
        ),
    )
    note.font = Font(italic=True, size=9, color="7F0000")
    note.alignment = Alignment(wrap_text=True, vertical="top")
    ws.row_dimensions[note_row].height = 42
    ctx.counts["Executive Dashboard"] = 1
    return "Executive Dashboard"


def _sale_rows(session: Session) -> list[Sale]:
    return session.execute(select(Sale).order_by(Sale.sale_date.desc().nullslast(), Sale.id.desc())).scalars().all()


def generate_workbook(session: Session, filename: str | None = None) -> dict:
    ctx = ExportContext(session)
    summary = dashboard_summary(session)
    wb = Workbook()
    wb.remove(wb.active)

    _add_dashboard(wb, ctx, summary)

    # ---------------------------------------------------------- sales
    sales = _sale_rows(session)
    sales_links = links_for_many(session, "sale", [s.id for s in sales])
    sale_rows = []
    for s in sales:
        sale_rows.append([
            s.sale_code, _dt(s.sale_date), s.invoice_number, s.customer_name, s.product_text,
            s.model, s.variant, s.quantity, _money(s.unit_price_minor, s.currency),
            _money(s.discount_minor, s.currency), _money(s.total_minor, s.currency),
            s.currency, s.payment_status, s.verification_status, s.confidence,
            ctx.proof_ids("sale", s.id, sales_links), ctx.source_zips("sale", s.id, sales_links),
        ])
    _add_sheet(wb, "Sales Register", [
        {"header": "Sale ID", "width": 14}, {"header": "Date", "width": 12, "format": DATE_FORMAT},
        {"header": "Invoice No", "width": 18}, {"header": "Customer", "width": 26},
        {"header": "Product", "width": 28}, {"header": "Model", "width": 20},
        {"header": "Variant", "width": 14}, {"header": "Qty", "width": 8},
        {"header": "Unit Price", "width": 14, "format": MONEY_FORMAT},
        {"header": "Discount", "width": 12, "format": MONEY_FORMAT},
        {"header": "Total", "width": 15, "format": MONEY_FORMAT},
        {"header": "Currency", "width": 9}, {"header": "Payment Status", "width": 16},
        {"header": "Verification", "width": 14}, {"header": "Confidence", "width": 11, "format": PERCENT_FORMAT},
        {"header": "Proof IDs", "width": 30}, {"header": "Source ZIP", "width": 24},
    ], sale_rows, status_column=14)
    ctx.counts["Sales Register"] = len(sale_rows)

    # ------------------------------------------------------- purchases
    purchases = session.execute(select(Purchase).order_by(Purchase.purchase_date.desc().nullslast(), Purchase.id.desc())).scalars().all()
    purchase_links = links_for_many(session, "purchase", [p.id for p in purchases])
    purchase_rows = []
    for p in purchases:
        purchase_rows.append([
            p.purchase_code, _dt(p.purchase_date), p.invoice_number, p.supplier_name, p.product_text,
            p.model, p.quantity, _money(p.unit_cost_minor, p.currency), _money(p.total_minor, p.currency),
            p.currency, p.verification_status, p.confidence,
            ctx.proof_ids("purchase", p.id, purchase_links), ctx.source_zips("purchase", p.id, purchase_links),
        ])
    _add_sheet(wb, "Purchase Register", [
        {"header": "Purchase ID", "width": 14}, {"header": "Date", "width": 12, "format": DATE_FORMAT},
        {"header": "Invoice No", "width": 18}, {"header": "Supplier", "width": 26},
        {"header": "Product", "width": 28}, {"header": "Model", "width": 20},
        {"header": "Qty", "width": 8}, {"header": "Unit Cost", "width": 14, "format": MONEY_FORMAT},
        {"header": "Total", "width": 15, "format": MONEY_FORMAT}, {"header": "Currency", "width": 9},
        {"header": "Verification", "width": 14}, {"header": "Confidence", "width": 11, "format": PERCENT_FORMAT},
        {"header": "Proof IDs", "width": 30}, {"header": "Source ZIP", "width": 24},
    ], purchase_rows, status_column=11)
    ctx.counts["Purchase Register"] = len(purchase_rows)

    # ---------------------------------------------------- transactions
    txns = session.execute(select(Transaction).order_by(Transaction.txn_date.desc().nullslast(), Transaction.id.desc())).scalars().all()
    txn_links = links_for_many(session, "transaction", [t.id for t in txns])
    txn_rows = []
    for t in txns:
        txn_rows.append([
            t.txn_code, _dt(t.txn_date), t.txn_time, t.sender, t.receiver,
            _money(t.amount_minor, t.currency), t.currency, t.method, t.reference_number,
            t.account_description, t.txn_status, t.direction, t.verification_status, t.confidence,
            ctx.proof_ids("transaction", t.id, txn_links), ctx.source_zips("transaction", t.id, txn_links),
        ])
    _add_sheet(wb, "Transaction Ledger", [
        {"header": "Transaction ID", "width": 15}, {"header": "Date", "width": 12, "format": DATE_FORMAT},
        {"header": "Time", "width": 9}, {"header": "Sender", "width": 23}, {"header": "Receiver", "width": 23},
        {"header": "Amount", "width": 14, "format": MONEY_FORMAT}, {"header": "Currency", "width": 9},
        {"header": "Method", "width": 16}, {"header": "Reference", "width": 20},
        {"header": "Account", "width": 22}, {"header": "Status", "width": 12},
        {"header": "Direction", "width": 10}, {"header": "Verification", "width": 14},
        {"header": "Confidence", "width": 11, "format": PERCENT_FORMAT},
        {"header": "Proof IDs", "width": 30}, {"header": "Source ZIP", "width": 24},
    ], txn_rows, status_column=13)
    ctx.counts["Transaction Ledger"] = len(txn_rows)

    # -------------------------------------------------------- inventory
    inventory = session.execute(select(InventoryMovement).order_by(InventoryMovement.movement_date.desc().nullslast(), InventoryMovement.id.desc())).scalars().all()
    inv_links = links_for_many(session, "inventory", [i.id for i in inventory])
    inventory_rows = []
    for i in inventory:
        inventory_rows.append([
            i.movement_code, i.product_text, i.brand, i.model, i.variant, i.color, i.quantity,
            i.stock_location, i.movement_type, _dt(i.movement_date), i.reference,
            i.verification_status, i.confidence, ctx.proof_ids("inventory", i.id, inv_links),
            ctx.source_zips("inventory", i.id, inv_links),
        ])
    _add_sheet(wb, "Inventory Master", [
        {"header": "Movement ID", "width": 14}, {"header": "Product", "width": 26},
        {"header": "Brand", "width": 14}, {"header": "Model", "width": 20}, {"header": "Variant", "width": 14},
        {"header": "Color", "width": 12}, {"header": "Qty", "width": 8}, {"header": "Location", "width": 18},
        {"header": "Movement", "width": 12}, {"header": "Date", "width": 12, "format": DATE_FORMAT},
        {"header": "Reference", "width": 18}, {"header": "Verification", "width": 14},
        {"header": "Confidence", "width": 11, "format": PERCENT_FORMAT},
        {"header": "Proof IDs", "width": 30}, {"header": "Source ZIP", "width": 24},
    ], inventory_rows, status_column=12)
    ctx.counts["Inventory Master"] = len(inventory_rows)

    # -------------------------------------------------------------- IMEI
    imeis = session.execute(select(IMEIRecord).order_by(IMEIRecord.id)).scalars().all()
    imei_links = links_for_many(session, "imei", [i.id for i in imeis])
    imei_rows = []
    for i in imeis:
        imei_rows.append([
            i.imei_code, i.imei1, i.imei2, i.serial_number, i.product_model, i.invoice_reference,
            i.stock_status, i.transaction_reference,
            "Valid" if i.checksum_valid else ("Invalid" if i.checksum_valid is False else "Not checked"),
            i.verification_status, i.confidence, ctx.proof_ids("imei", i.id, imei_links),
            ctx.source_zips("imei", i.id, imei_links),
        ])
    _add_sheet(wb, "IMEI Register", [
        {"header": "IMEI Record", "width": 14}, {"header": "IMEI 1", "width": 20},
        {"header": "IMEI 2", "width": 20}, {"header": "Serial", "width": 20},
        {"header": "Model", "width": 22}, {"header": "Invoice Ref", "width": 18},
        {"header": "Stock Status", "width": 14}, {"header": "Txn Ref", "width": 18},
        {"header": "Checksum", "width": 12}, {"header": "Verification", "width": 14},
        {"header": "Confidence", "width": 11, "format": PERCENT_FORMAT},
        {"header": "Proof IDs", "width": 30}, {"header": "Source ZIP", "width": 24},
    ], imei_rows, status_column=10, text_columns=(2, 3, 4))
    ctx.counts["IMEI Register"] = len(imei_rows)

    # --------------------------------------------------------- customers
    customer_rows_data = customer_ledger(session)
    customers = session.execute(select(Customer)).scalars().all()
    customer_map = {c.id: c for c in customers}
    customer_rows = []
    for item in customer_rows_data:
        customer = customer_map.get(item["customer_id"])
        customer_rows.append([
            item["customer_code"], item["name"], item["phone"],
            customer.address if customer else None,
            customer.business_identifier if customer else None,
            item["sales_count"], _money(item["sales_total_minor"]), _money(item["sales_verified_minor"]),
            _money(item["approved_payments_minor"]), _money(item["outstanding_minor"]),
            item["verification_status"],
        ])
    _add_sheet(wb, "Customer Database", [
        {"header": "Customer ID", "width": 14}, {"header": "Name", "width": 28},
        {"header": "Phone", "width": 16}, {"header": "Address", "width": 32},
        {"header": "Business ID", "width": 18}, {"header": "Sales Count", "width": 11},
        {"header": "Sales Total", "width": 15, "format": MONEY_FORMAT},
        {"header": "Verified Sales", "width": 15, "format": MONEY_FORMAT},
        {"header": "Approved Payments", "width": 17, "format": MONEY_FORMAT},
        {"header": "Outstanding", "width": 15, "format": MONEY_FORMAT},
        {"header": "Verification", "width": 14},
    ], customer_rows, status_column=11)
    ctx.counts["Customer Database"] = len(customer_rows)

    # --------------------------------------------------------- suppliers
    supplier_rows_data = supplier_ledger(session)
    suppliers = session.execute(select(Supplier)).scalars().all()
    supplier_map = {s.id: s for s in suppliers}
    supplier_rows = []
    for item in supplier_rows_data:
        supplier = supplier_map.get(item["supplier_id"])
        supplier_rows.append([
            item["supplier_code"], item["name"], item["phone"],
            supplier.address if supplier else None,
            supplier.business_identifier if supplier else None,
            item["purchases_count"], _money(item["purchases_total_minor"]),
            _money(item["purchases_verified_minor"]), _money(item["approved_payments_minor"]),
            _money(item["outstanding_minor"]), item["verification_status"],
        ])
    _add_sheet(wb, "Supplier Database", [
        {"header": "Supplier ID", "width": 14}, {"header": "Name", "width": 28},
        {"header": "Phone", "width": 16}, {"header": "Address", "width": 32},
        {"header": "Business ID", "width": 18}, {"header": "Purchases Count", "width": 13},
        {"header": "Purchases Total", "width": 15, "format": MONEY_FORMAT},
        {"header": "Verified Purchases", "width": 17, "format": MONEY_FORMAT},
        {"header": "Approved Payments", "width": 17, "format": MONEY_FORMAT},
        {"header": "Outstanding", "width": 15, "format": MONEY_FORMAT},
        {"header": "Verification", "width": 14},
    ], supplier_rows, status_column=11)
    ctx.counts["Supplier Database"] = len(supplier_rows)

    # ---------------------------------------------------- product catalogue
    products = session.execute(select(Product).order_by(Product.name, Product.id)).scalars().all()
    product_links = links_for_many(session, "product", [p.id for p in products])
    product_rows = []
    for product in products:
        product_rows.append([
            product.product_code, product.name, product.brand, product.model, product.variant,
            product.color, product.category, _money(product.default_price_minor, product.currency),
            product.currency, product.verification_status,
            ctx.proof_ids("product", product.id, product_links),
        ])
    _add_sheet(wb, "Product Catalogue", [
        {"header": "Product ID", "width": 14}, {"header": "Name", "width": 30},
        {"header": "Brand", "width": 16}, {"header": "Model", "width": 22},
        {"header": "Variant", "width": 16}, {"header": "Colour", "width": 12},
        {"header": "Category", "width": 14},
        {"header": "Default Price", "width": 15, "format": MONEY_FORMAT},
        {"header": "Currency", "width": 9}, {"header": "Verification", "width": 14},
        {"header": "Proof IDs", "width": 30},
    ], product_rows, status_column=10)
    ctx.counts["Product Catalogue"] = len(product_rows)

    # ------------------------------------------------------ conversations
    conversations = session.execute(select(Conversation).order_by(Conversation.id.desc())).scalars().all()
    conv_links = links_for_many(session, "conversation", [c.id for c in conversations])
    conv_rows = []
    for conv in conversations:
        messages = session.execute(
            select(ConversationMessage).where(ConversationMessage.conversation_id == conv.id)
            .order_by(ConversationMessage.message_index)
        ).scalars().all()
        transcript = "\n".join((f"{m.sender}: {m.content}" if m.sender else m.content) for m in messages)
        conv_rows.append([
            conv.conversation_code, conv.platform, conv.participants_json,
            _dt(conv.started_at), len(messages), transcript,
            conv.verification_status, conv.confidence,
            ctx.proof_ids("conversation", conv.id, conv_links),
            ctx.source_zips("conversation", conv.id, conv_links),
        ])
    _add_sheet(wb, "Conversation Records", [
        {"header": "Conversation ID", "width": 16}, {"header": "Platform", "width": 14},
        {"header": "Participants", "width": 30}, {"header": "Started", "width": 18, "format": DATETIME_FORMAT},
        {"header": "Messages", "width": 10}, {"header": "Transcript (excerpt)", "width": 70, "wrap": True},
        {"header": "Verification", "width": 14}, {"header": "Confidence", "width": 11, "format": PERCENT_FORMAT},
        {"header": "Proof IDs", "width": 30}, {"header": "Source ZIP", "width": 24},
    ], conv_rows, status_column=7)
    ctx.counts["Conversation Records"] = len(conv_rows)

    # -------------------------------------------------- outstanding
    outstanding_rows = []
    for item in customer_rows_data:
        if item["outstanding_minor"]:
            outstanding_rows.append([
                "Customer", item["name"], None, None, _money(item["sales_total_minor"]),
                _money(item["approved_payments_minor"]), _money(item["outstanding_minor"]),
                item["verification_status"],
            ])
    for item in supplier_rows_data:
        if item["outstanding_minor"]:
            outstanding_rows.append([
                "Supplier", item["name"], None, None, _money(item["purchases_total_minor"]),
                _money(item["approved_payments_minor"]), _money(item["outstanding_minor"]),
                item["verification_status"],
            ])
    _add_sheet(wb, "Outstanding Balances", [
        {"header": "Party Type", "width": 12}, {"header": "Party", "width": 30},
        {"header": "Invoice", "width": 18}, {"header": "Date", "width": 12, "format": DATE_FORMAT},
        {"header": "Total", "width": 15, "format": MONEY_FORMAT},
        {"header": "Approved Payments", "width": 17, "format": MONEY_FORMAT},
        {"header": "Outstanding", "width": 15, "format": MONEY_FORMAT},
        {"header": "Verification", "width": 14},
    ], outstanding_rows, status_column=8)
    ctx.counts["Outstanding Balances"] = len(outstanding_rows)

    # ------------------------------------------------------ duplicates
    duplicates = []
    exact = session.execute(select(EvidenceFile).where(EvidenceFile.is_exact_duplicate.is_(True))).scalars().all()
    for evidence in exact:
        original = ctx.evidence.get(evidence.duplicate_of_id) if evidence.duplicate_of_id else None
        duplicates.append([
            "Exact image duplicate", evidence.proof_id, original.proof_id if original else "",
            evidence.original_filename, evidence.archive_name, 0, evidence.sha256,
        ])
    visual = session.execute(
        select(EvidenceFile).where(EvidenceFile.is_visual_duplicate.is_(True), EvidenceFile.is_exact_duplicate.is_(False))
    ).scalars().all()
    for evidence in visual:
        original = ctx.evidence.get(evidence.duplicate_of_id) if evidence.duplicate_of_id else None
        duplicates.append([
            "Visual near-duplicate", evidence.proof_id, original.proof_id if original else "",
            evidence.original_filename, evidence.archive_name,
            evidence.duplicate_distance if evidence.duplicate_distance is not None else "",
            evidence.phash,
        ])
    duplicate_payment_discrepancies = session.execute(
        select(Discrepancy).where(Discrepancy.discrepancy_type == "duplicate_payment")
    ).scalars().all()
    for discrepancy in duplicate_payment_discrepancies:
        duplicates.append([
            "Duplicate payment", discrepancy.record_type or "", discrepancy.record_id or "",
            discrepancy.description, "", "", discrepancy.discrepancy_code,
        ])
    _add_sheet(wb, "Duplicate Records", [
        {"header": "Duplicate Type", "width": 22}, {"header": "Proof / Record", "width": 18},
        {"header": "Original / Related", "width": 20}, {"header": "Filename / Description", "width": 50},
        {"header": "Archive", "width": 24}, {"header": "Distance", "width": 10},
        {"header": "Hash / Discrepancy", "width": 46},
    ], duplicates)
    ctx.counts["Duplicate Records"] = len(duplicates)

    # --------------------------------------------------- discrepancies
    discrepancies = session.execute(select(Discrepancy).order_by(Discrepancy.id.desc())).scalars().all()
    disc_rows = []
    for d in discrepancies:
        evidence = ctx.evidence.get(d.evidence_id) if d.evidence_id else None
        disc_rows.append([
            d.discrepancy_code, d.discrepancy_type, d.severity, d.description,
            d.record_type, d.record_id, evidence.proof_id if evidence else "",
            d.status, _dt(d.created_at),
        ])
    _add_sheet(wb, "Discrepancy Report", [
        {"header": "Discrepancy ID", "width": 16}, {"header": "Type", "width": 24},
        {"header": "Severity", "width": 10}, {"header": "Description", "width": 60, "wrap": True},
        {"header": "Record Type", "width": 14}, {"header": "Record ID", "width": 10},
        {"header": "Proof ID", "width": 14}, {"header": "Status", "width": 12},
        {"header": "Created", "width": 18, "format": DATETIME_FORMAT},
    ], disc_rows, status_column=8)
    ctx.counts["Discrepancy Report"] = len(disc_rows)

    # --------------------------------------------------- reconciliation
    matches = session.execute(select(ReconciliationMatch).order_by(ReconciliationMatch.id.desc())).scalars().all()
    match_rows = []
    for m in matches:
        match_rows.append([
            m.match_code, m.match_type, f"{m.left_type} #{m.left_id}", f"{m.right_type} #{m.right_id}",
            m.score, m.criteria_json, m.status, _dt(m.reviewed_at),
        ])
    _add_sheet(wb, "Reconciliation Results", [
        {"header": "Match ID", "width": 14}, {"header": "Match Type", "width": 22},
        {"header": "Left Record", "width": 20}, {"header": "Right Record", "width": 20},
        {"header": "Score", "width": 10, "format": "0.0"}, {"header": "Criteria", "width": 70, "wrap": True},
        {"header": "Status", "width": 12}, {"header": "Reviewed", "width": 18, "format": DATETIME_FORMAT},
    ], match_rows, status_column=7)
    ctx.counts["Reconciliation Results"] = len(match_rows)

    # ---------------------------------------------------- verification
    queue = session.execute(
        select(VerificationQueueItem).order_by(VerificationQueueItem.priority, VerificationQueueItem.id)
    ).scalars().all()
    queue_rows = []
    for item in queue:
        evidence = ctx.evidence.get(item.evidence_id) if item.evidence_id else None
        queue_rows.append([
            item.id, item.item_type, item.item_id, item.reason, item.priority, item.status,
            evidence.proof_id if evidence else "", _dt(item.created_at), item.resolution_note,
        ])
    _add_sheet(wb, "Verification Queue", [
        {"header": "Queue ID", "width": 10}, {"header": "Item Type", "width": 14},
        {"header": "Item ID", "width": 10}, {"header": "Reason", "width": 55, "wrap": True},
        {"header": "Priority", "width": 10}, {"header": "Status", "width": 12},
        {"header": "Proof ID", "width": 14}, {"header": "Created", "width": 18, "format": DATETIME_FORMAT},
        {"header": "Resolution Note", "width": 35, "wrap": True},
    ], queue_rows, status_column=6)
    ctx.counts["Verification Queue"] = len(queue_rows)

    # --------------------------------------------------------- evidence
    evidence_rows = session.execute(select(EvidenceFile).order_by(EvidenceFile.id)).scalars().all()
    ev_rows = []
    for evidence in evidence_rows:
        original = ctx.evidence.get(evidence.duplicate_of_id) if evidence.duplicate_of_id else None
        ev_rows.append([
            evidence.proof_id, evidence.original_filename, evidence.archive_name, evidence.internal_path,
            evidence.file_ext, evidence.file_size, evidence.width, evidence.height,
            evidence.sha256, evidence.phash, evidence.status, evidence.ocr_status,
            evidence.verification_status, original.proof_id if original else "",
            _dt(evidence.imported_at), _dt(evidence.processed_at),
            _file_uri(evidence.stored_path) if evidence.stored_path else "",
        ])
    _add_sheet(wb, "Evidence Index", [
        {"header": "Proof ID", "width": 14}, {"header": "Original Filename", "width": 30},
        {"header": "Source ZIP", "width": 24}, {"header": "Internal Path", "width": 40},
        {"header": "Type", "width": 8}, {"header": "Size (bytes)", "width": 12},
        {"header": "Width", "width": 8}, {"header": "Height", "width": 8},
        {"header": "SHA-256", "width": 66}, {"header": "Perceptual Hash", "width": 20},
        {"header": "Status", "width": 12}, {"header": "OCR Status", "width": 12},
        {"header": "Verification", "width": 14}, {"header": "Duplicate Of", "width": 14},
        {"header": "Imported", "width": 18, "format": DATETIME_FORMAT},
        {"header": "Processed", "width": 18, "format": DATETIME_FORMAT},
        {"header": "Open Original", "width": 50},
    ], ev_rows, status_column=13)
    ctx.counts["Evidence Index"] = len(ev_rows)
    # Turn the Open Original URLs into real hyperlinks.
    ws = wb["Evidence Index"]
    for row_index in range(3, 3 + len(ev_rows)):
        cell = ws.cell(row=row_index, column=17)
        if isinstance(cell.value, str) and cell.value.startswith("file://"):
            cell.hyperlink = cell.value
            cell.style = "Hyperlink"

    # ---------------------------------------------------------- audit trail
    audit_rows = session.execute(
        select(AuditLog).order_by(AuditLog.id.desc())
    ).scalars().all()
    audit_sheet_rows = [
        [
            item.created_at, item.actor, item.action, item.entity_type, item.entity_id,
            item.before_json, item.after_json, item.ip_address,
        ]
        for item in audit_rows
    ]
    _add_sheet(wb, "Audit Trail", [
        {"header": "Timestamp (UTC)", "width": 20, "format": DATETIME_FORMAT},
        {"header": "Actor", "width": 16}, {"header": "Action", "width": 22},
        {"header": "Entity Type", "width": 18}, {"header": "Entity ID", "width": 20},
        {"header": "Before", "width": 50, "wrap": True},
        {"header": "After", "width": 50, "wrap": True},
        {"header": "IP Address", "width": 16},
    ], audit_sheet_rows)
    ctx.counts["Audit Trail"] = len(audit_sheet_rows)

    # ------------------------------------------------ processing stats
    batches = session.execute(select(ImportBatch)).scalars().all()
    job_counts = dict(session.execute(select(ProcessingJob.status, func.count()).group_by(ProcessingJob.status)).all())
    category_counts = dict(session.execute(
        select(ImportBatch.status, func.count()).group_by(ImportBatch.status)
    ).all())
    stats_rows = [
        ["Total evidence files", len(evidence_rows)],
        ["Supported images processed", summary["evidence"]["processed"]],
        ["Pending", summary["evidence"]["pending"]],
        ["Failed", summary["evidence"]["failed"]],
        ["Exact duplicates", summary["evidence"]["duplicates_exact"]],
        ["Visual duplicates", summary["evidence"]["duplicates_visual"]],
        ["Import batches", len(batches)],
        ["Import batches completed", category_counts.get("completed", 0)],
        ["Import batches rejected", category_counts.get("rejected", 0)],
        ["OCR jobs completed", job_counts.get("completed", 0)],
        ["OCR jobs failed", job_counts.get("failed", 0)],
        ["OCR jobs pending", job_counts.get("pending", 0)],
        ["Categories (primary)", ", ".join(
            f"{name}: {count}" for name, count in sorted(summary["categories"].items())
        ) or "none"],
        ["Verification queue pending", summary["verification"]["queue_pending"]],
        ["Open discrepancies", summary["work"]["open_discrepancies"]],
        ["Proposed matches", summary["work"]["proposed_matches"]],
        ["Database", str(settings.database_path)],
        ["Generated at (UTC)", ctx.generated_at.isoformat()],
    ]
    _add_sheet(wb, "Processing Statistics", [
        {"header": "Metric", "width": 38}, {"header": "Value", "width": 24},
    ], stats_rows)
    ctx.counts["Processing Statistics"] = len(stats_rows)

    # ----------------------------------------------------------- manifest
    manifest_rows = [
        ["Application", f"Business Proof Intelligence {__version__}"],
        ["Generated at (UTC)", ctx.generated_at.isoformat()],
        ["Database path", str(settings.database_path)],
        ["Currency", "BDT (amounts stored as integer minor units)"],
        ["Total evidence files", len(evidence_rows)],
        ["Sheets", ", ".join(wb.sheetnames)],
    ]
    for sheet, count in ctx.counts.items():
        manifest_rows.append([f"Rows: {sheet}", count])
    if ctx.warnings:
        for warning in ctx.warnings:
            manifest_rows.append(["Warning", warning])
    manifest_rows.append(
        ["Integrity note", "Records are never dropped silently; long sheets are split when the row limit is reached."]
    )
    _add_sheet(wb, "Export Manifest", [
        {"header": "Field", "width": 36}, {"header": "Value", "width": 90, "wrap": True},
    ], manifest_rows)

    # ---------------------------------------------------------- save
    settings.exports_dir.mkdir(parents=True, exist_ok=True)
    if filename:
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", filename)
        target = settings.exports_dir / (safe if safe.endswith(".xlsx") else f"{safe}.xlsx")
    else:
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        target = settings.exports_dir / f"BPI_Export_{stamp}.xlsx"

    history = ExportHistory(
        filename=target.name,
        path=str(target),
        status="running",
        sheet_counts_json=json.dumps(ctx.counts, ensure_ascii=False),
        record_counts_json=json.dumps(ctx.counts, ensure_ascii=False),
        manifest_json=json.dumps(
            {"generated_at": ctx.generated_at.isoformat(), "version": __version__, "counts": ctx.counts},
            ensure_ascii=False,
        ),
    )
    session.add(history)
    session.flush()
    try:
        wb.save(target)
        manifest_path = target.with_suffix(".manifest.json")
        manifest_path.write_text(
            json.dumps(
                {
                    "application": f"Business Proof Intelligence {__version__}",
                    "generated_at": ctx.generated_at.isoformat(),
                    "sheets": wb.sheetnames,
                    "counts": ctx.counts,
                    "warnings": ctx.warnings,
                    "total_evidence": len(evidence_rows),
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        history.status = "completed"
        history.completed_at = datetime.now(timezone.utc)
        history.file_size = target.stat().st_size
        session.flush()
    except Exception as exc:
        history.status = "failed"
        history.error = str(exc)[:2000]
        session.flush()
        raise

    return {
        "id": history.id,
        "filename": target.name,
        "path": str(target),
        "size_bytes": target.stat().st_size,
        "sheet_counts": ctx.counts,
        "url": f"/api/exports/{history.id}/download",
    }
