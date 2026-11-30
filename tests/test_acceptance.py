"""Eighteen acceptance criteria, exercised against the real implementation.

OCR criteria use genuinely rendered images and the bundled engines.  When an
engine or its language pack is missing the test is skipped rather than faked.
"""
from __future__ import annotations

import hashlib
import json
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.config import settings
from app.database.engine import SessionLocal
from app.models import (
    AuditLog, EvidenceFile, EvidenceLink, IMEIRecord, ImportBatch, OCRResult,
    ProcessingJob, Product, ReconciliationMatch, Sale, Transaction, VerificationQueueItem,
)
from app.ocr.registry import available_engines, recognize

from conftest import fake_ocr, image_bytes, make_traversal_zip, make_zip, render_text


# ---------------------------------------------------------------------------
# 1. Schema
# ---------------------------------------------------------------------------
def test_01_schema_has_27_normalised_tables_with_constraints(client):
    from sqlalchemy import inspect

    from app.database.base import Base
    from app.database.engine import engine

    assert len(Base.metadata.tables) == 27
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    assert set(Base.metadata.tables) <= tables

    evidence_fks = inspector.get_foreign_keys("evidence_files")
    assert any(fk["referred_table"] == "import_batches" for fk in evidence_fks)

    link_indexes = {index["name"] for index in inspector.get_indexes("evidence_links")}
    assert "ix_link_record" in link_indexes

    # IMEIs are stored as text so leading zeros and 15-digit values survive.
    columns = {column["name"]: column for column in inspector.get_columns("imei_records")}
    assert "TEXT" in str(columns["imei1"]["type"]).upper()

    with engine.connect() as connection:
        pragma = connection.exec_driver_sql("PRAGMA foreign_keys").scalar()
    assert int(pragma) == 1


# ---------------------------------------------------------------------------
# 2 + 3. Import, Proof IDs, immutable originals, idempotent re-import
# ---------------------------------------------------------------------------
def test_02_zip_import_creates_permanent_sequential_proof_ids(client, tmp_path):
    from app.services.importer import import_archive

    archive = make_zip(tmp_path / "batch-one.zip", {
        "shop/day1/receipt-a.png": image_bytes(["SALE RECEIPT 1", "Total 500"]),
        "shop/day1/receipt-b.png": image_bytes(["SALE RECEIPT 2", "Total 700"]),
        "notes/readme.txt": b"unsupported but preserved in the count",
    })
    with SessionLocal() as session:
        batch = import_archive(archive, session)
        assert batch.status == "completed"
        assert batch.imported_count == 2
        assert batch.unsupported_count == 1
        evidence = session.query(EvidenceFile).order_by(EvidenceFile.id).all()
        assert [item.proof_id for item in evidence] == [
            "PRF-000001", "PRF-000002", "PRF-000003",
        ]
        images = [item for item in evidence if item.status != "unsupported"]
        assert len(images) == 2
        assert len({item.sha256 for item in images}) == 2
        for item in images:
            stored = Path(item.stored_path)
            assert stored.exists()
            assert stored.stat().st_size == item.file_size
            assert Path(item.thumbnail_path).exists()
            assert item.status == "queued"
        assert evidence[-1].status == "unsupported"
        assert evidence[-1].stored_path == ""


def test_03_reimport_is_idempotent_and_never_touches_originals(client, tmp_path):
    from app.services.importer import import_archive

    archive = make_zip(tmp_path / "repeat.zip", {
        "a.png": image_bytes(["ORIGINAL EVIDENCE"]),
    })
    with SessionLocal() as session:
        first = import_archive(archive, session)
        evidence = session.query(EvidenceFile).one()
        path = Path(evidence.stored_path)
        before = (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns)
        second = import_archive(archive, session)
        assert second.id == first.id
        assert session.query(EvidenceFile).count() == 1
    after = (hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns)
    assert after == before


# ---------------------------------------------------------------------------
# 4. ZIP traversal rejected
# ---------------------------------------------------------------------------
def test_04_zip_traversal_is_rejected_without_writing_files(client, tmp_path):
    from app.services.importer import ZipSafetyError, import_archive

    archive = make_traversal_zip(tmp_path / "evil.zip")
    with SessionLocal() as session:
        with pytest.raises(ZipSafetyError):
            import_archive(archive, session)
        batch = session.query(ImportBatch).one()
        assert batch.status == "rejected"
        assert "traversal" in (batch.error_message or "").lower()
        assert session.query(EvidenceFile).count() == 0
    assert not (tmp_path / ".." / "escaped.txt").resolve().exists()


# ---------------------------------------------------------------------------
# 5 + 6. Duplicate detection
# ---------------------------------------------------------------------------
def test_05_exact_duplicates_are_linked_by_sha256(client, tmp_path):
    from app.services.importer import import_archive

    payload = image_bytes(["DUPLICATE PROOF"])
    archive = make_zip(tmp_path / "dupes.zip", {
        "first/copy.png": payload,
        "second/copy.png": payload,
    })
    with SessionLocal() as session:
        import_archive(archive, session)
        rows = session.query(EvidenceFile).order_by(EvidenceFile.id).all()
        assert len(rows) == 2
        assert rows[0].sha256 == rows[1].sha256
        assert rows[0].is_exact_duplicate is False
        assert rows[1].is_exact_duplicate is True
        assert rows[1].duplicate_of_id == rows[0].id
        assert rows[1].verification_status == "unverified"


def test_06_visually_similar_images_are_flagged(client, tmp_path):
    from app.services.importer import import_archive

    original = image_bytes(["VISUAL DUPLICATE 2026", "Invoice INV-900"], size=54)
    archive = make_zip(tmp_path / "visual.zip", {
        "original.png": original,
        # Different bytes, same visual content.
        "resaved.jpg": _jpeg_version(original),
    })
    with SessionLocal() as session:
        import_archive(archive, session)
        rows = session.query(EvidenceFile).order_by(EvidenceFile.id).all()
        assert len(rows) == 2
        assert rows[0].sha256 != rows[1].sha256
        assert rows[1].is_visual_duplicate is True
        assert rows[1].duplicate_of_id == rows[0].id
        assert rows[1].duplicate_distance is not None


def _jpeg_version(data: bytes) -> bytes:
    import io

    from PIL import Image

    with Image.open(io.BytesIO(data)) as image:
        buffer = io.BytesIO()
        image.convert("RGB").save(buffer, format="JPEG", quality=72)
        return buffer.getvalue()


# ---------------------------------------------------------------------------
# 7. Decimal-safe money
# ---------------------------------------------------------------------------
def test_07_money_is_integer_minor_units_and_edits_keep_original(client, monkeypatch):
    evidence_id, sale_id = _pipeline_sale(monkeypatch)

    with SessionLocal() as session:
        sale = session.get(Sale, sale_id)
        assert sale.total_minor == 3_000_000       # 30,000.00 BDT
        assert isinstance(sale.total_minor, int)

    response = client.patch(f"/api/records/sales/{sale_id}", json={"changes": {"total": "31500.25"}})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total_minor"] == 3_150_025

    with SessionLocal() as session:
        sale = session.get(Sale, sale_id)
        original = json.loads(sale.original_values_json or "{}")
        assert original["total_minor"] == 3_000_000
        assert session.query(AuditLog).filter(AuditLog.entity_type == "sales").count() >= 1


def _pipeline_sale(monkeypatch, text: str | None = None) -> tuple[int, int]:
    from app.services import pipeline
    from app.evidence.repository import make_proof_id, proof_id_sequence, store_evidence_bytes

    text = text or (
        "SALE INVOICE\n"
        "Invoice No: INV-1001\n"
        "Date: 12/05/2026\n"
        "Customer: Rahim Traders\n"
        "Product: Samsung Galaxy A15\n"
        "Qty: 2\n"
        "Unit Price: 15000\n"
        "Total: 30000 BDT\n"
    )
    with SessionLocal() as session:
        sequence = proof_id_sequence(session) + 1
        evidence = store_evidence_bytes(
            session,
            proof_id=make_proof_id(sequence),
            original_filename="invoice.png",
            data=image_bytes(["SALE INVOICE"]),
            archive_name="pipeline.zip",
            archive_sha256="b" * 64,
            internal_path=f"invoice-{sequence}.png",
        )
        session.commit()
        evidence_id = evidence.id

    monkeypatch.setattr(pipeline, "recognize", lambda *args, **kwargs: fake_ocr(text, 0.93))
    pipeline.process_evidence(evidence_id)

    with SessionLocal() as session:
        sale = session.query(Sale).one()
        return evidence_id, sale.id


# ---------------------------------------------------------------------------
# 8 + 9 + 10. Real multilingual OCR
# ---------------------------------------------------------------------------
def _require(engine: str) -> dict:
    engines = available_engines()
    if not engines.get(engine, {}).get("available"):
        pytest.skip(f"{engine} is not available in this environment")
    return engines


def test_08_english_ocr_reads_a_rendered_invoice(client, tmp_path):
    _require("paddle")
    image = render_text(tmp_path / "english.jpg", [
        "SALE INVOICE",
        "Invoice No: INV-2026-77",
        "Customer: Rahim Traders",
        "Total: 30000 BDT",
    ])
    output = recognize(str(image), language="en", preferred_engine="paddle")
    assert output.status == "completed", output.error
    upper = output.text.upper()
    assert "INVOICE" in upper
    assert "RAHIM" in upper
    assert "30000" in upper
    assert (output.mean_confidence or 0) > 0.5


def test_09_bengali_ocr_reads_rendered_bengali(client, tmp_path):
    _require("tesseract")
    image = render_text(tmp_path / "bengali.jpg", [
        "বিক্রয় রশিদ",
        "মোট ৩০০০০ টাকা",
        "গ্রাহক রহিম",
    ], language="bn")
    output = recognize(str(image), language="bn", preferred_engine="paddle")
    assert output.status == "completed", output.error
    assert output.engine == "tesseract"
    assert any("\u0980" <= char <= "\u09ff" for char in output.text), output.text
    assert any(char.isdigit() for char in output.text), output.text


def test_10_simplified_chinese_ocr_reads_rendered_chinese(client, tmp_path):
    _require("paddle")
    image = render_text(tmp_path / "chinese.jpg", [
        "销售发票",
        "客户：拉希姆商店",
        "总计：30000 元",
    ], language="zh")
    output = recognize(str(image), language="zh", preferred_engine="paddle")
    assert output.status == "completed", output.error
    assert output.engine == "paddle"
    assert "销售" in output.text or "发票" in output.text or "总计" in output.text, output.text


# ---------------------------------------------------------------------------
# 11. Routing
# ---------------------------------------------------------------------------
def test_11_script_routing_sends_bengali_to_tesseract(client, tmp_path):
    from app.ocr.registry import _route

    bengali = render_text(tmp_path / "route-bn.jpg", ["বিক্রয় রশিদ"], language="bn")
    latin = render_text(tmp_path / "route-en.jpg", ["SALE INVOICE"])

    engine, language, _ = _route(str(bengali), "bn", "paddle")
    assert (engine, language) == ("tesseract", "bn")

    engine, language, _ = _route(str(latin), "en", "tesseract")
    assert engine == ("paddle" if available_engines()["paddle"]["available"] else "tesseract")
    assert language == "en"


# ---------------------------------------------------------------------------
# 12. Classification with visible reasons
# ---------------------------------------------------------------------------
def test_12_classification_records_reasons_and_primary_category(client):
    from app.classification import classify

    results = classify(
        "SALE INVOICE\nCustomer: Rahim Traders\nProduct: Samsung Galaxy A15\n"
        "Qty: 2\nUnit Price: 15000\nTotal: 30000 BDT\n"
    )
    assert results
    assert results[0].is_primary is True
    assert results[0].reasons
    assert results[0].confidence > 0
    categories = {item.category for item in results}
    assert "sales" in categories or "customer_invoices" in categories

    chat = classify("WhatsApp\nRahim: bhai phone ta ki available?\nYou: ha, 15000 taka")
    assert any(item.category == "conversations" for item in chat)


# ---------------------------------------------------------------------------
# 13. Structured extraction with traceable links
# ---------------------------------------------------------------------------
def test_13_extraction_creates_provisional_linked_records(client, monkeypatch):
    evidence_id, sale_id = _pipeline_sale(monkeypatch)

    with SessionLocal() as session:
        sale = session.get(Sale, sale_id)
        assert sale.invoice_number == "INV-1001"
        assert sale.customer_name == "Rahim Traders"
        assert sale.quantity == 2
        assert sale.total_minor == 3_000_000
        assert sale.verification_status == "unverified"
        assert sale.payment_status == "unknown"
        assert sale.confidence > 0
        link = session.query(EvidenceLink).filter_by(
            record_type="sale", record_id=sale_id, evidence_id=evidence_id
        ).one()
        assert link.created_by == "system"


# ---------------------------------------------------------------------------
# 14. Verbatim OCR text and no fabricated values
# ---------------------------------------------------------------------------
def test_14_ocr_text_is_verbatim_and_nothing_is_auto_verified(client, monkeypatch):
    text = (
        "SALE INVOICE\n"
        "Invoice No: INV-2002\n"
        "Customer: Karim Store\n"
        "Total: 125,500 BDT\n"
        "Thank you, come again\n"
    )
    evidence_id, sale_id = _pipeline_sale(monkeypatch, text)

    with SessionLocal() as session:
        ocr = session.query(OCRResult).filter_by(evidence_id=evidence_id).one()
        assert ocr.text == text
        sale = session.get(Sale, sale_id)
        # 1,25,500 parses to 125,500.00, stored exactly in minor units.
        assert sale.total_minor == 12_550_000
        assert sale.verification_status == "unverified"
        raw = json.loads(sale.raw_json)
        assert "Thank you, come again" in raw["excerpt"]
        for record in (Sale, Transaction):
            for row in session.query(record).all():
                assert row.verification_status != "verified"


# ---------------------------------------------------------------------------
# 15. Resumable jobs
# ---------------------------------------------------------------------------
def test_15_jobs_are_persistent_and_stale_runs_are_recovered(client, tmp_path):
    from app.services.jobs import enqueue_processing, recover_stale_jobs, worker_manager

    archive = make_zip(tmp_path / "jobs.zip", {"a.png": image_bytes(["JOB PROOF"])})
    from app.services.importer import import_archive

    with SessionLocal() as session:
        import_archive(archive, session)
    queued = enqueue_processing()
    assert queued["queued"] == 1

    with SessionLocal() as session:
        job = session.query(ProcessingJob).one()
        job.status = "running"
        job.started_at = datetime.now(timezone.utc) - timedelta(hours=2)
        job.heartbeat_at = datetime.now(timezone.utc) - timedelta(hours=2)
        evidence = session.query(EvidenceFile).one()
        evidence.status = "processing"
        session.commit()

    recovered = recover_stale_jobs()
    assert recovered["recovered_jobs"] == 1
    with SessionLocal() as session:
        job = session.query(ProcessingJob).one()
        assert job.status == "pending"
        assert session.query(EvidenceFile).one().status == "queued"

    worker_manager.pause()
    assert worker_manager.status()["paused"] is True
    worker_manager.stop(wait=False)
    assert worker_manager.status()["paused"] is False


# ---------------------------------------------------------------------------
# 16. Verification workbench
# ---------------------------------------------------------------------------
def test_16_workbench_approval_updates_record_and_audit_log(client, monkeypatch):
    evidence_id, sale_id = _pipeline_sale(monkeypatch)

    with SessionLocal() as session:
        item = VerificationQueueItem(
            item_type="record", item_id=sale_id, evidence_id=evidence_id,
            reason="Amount requires human confirmation", priority=10,
        )
        session.add(item)
        session.commit()
        item_id = item.id

    response = client.post(
        f"/api/verification/queue/{item_id}/action",
        json={"action": "approve", "notes": "Checked against the original receipt"},
    )
    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["record"]["verification_status"] == "verified"
    assert payload["item"]["status"] == "resolved"

    with SessionLocal() as session:
        sale = session.get(Sale, sale_id)
        assert sale.verification_status == "verified"
        assert sale.verified_by == "local-user"
        assert session.get(VerificationQueueItem, item_id).status == "resolved"
        actions = [row.action for row in session.query(AuditLog).all()]
        assert "update" in actions


# ---------------------------------------------------------------------------
# 17. Reconciliation proposes but never approves
# ---------------------------------------------------------------------------
def test_17_reconciliation_proposes_a_scored_match_without_auto_approval(client):
    with SessionLocal() as session:
        sale = Sale(
            sale_code="SALE-000001", sale_date=datetime(2026, 5, 12, tzinfo=timezone.utc),
            invoice_number="INV-5001", customer_name="Rahim Traders",
            total_minor=3_000_000, currency="BDT", payment_status="unknown",
            verification_status="verified",
        )
        txn = Transaction(
            txn_code="TXN-000001", txn_date=datetime(2026, 5, 12, tzinfo=timezone.utc),
            sender="Rahim Traders", receiver="Our Shop", amount_minor=3_000_000,
            currency="BDT", reference_number="INV-5001", direction="in",
            method="bkash", verification_status="verified",
        )
        session.add_all([sale, txn])
        session.commit()
        sale_id, txn_id = sale.id, txn.id

    from app.reconciliation.matcher import run_matching

    with SessionLocal() as session:
        result = run_matching(session)
        session.commit()
        assert result["proposed_matches"] >= 1
        match = session.query(ReconciliationMatch).one()
        assert match.status == "proposed"
        assert match.score >= 75
        assert session.get(Sale, sale_id).payment_status == "unknown"
        match_id = match.id

    response = client.post(f"/api/verification/matches/{match_id}/approve", json={})
    assert response.status_code == 200, response.text

    with SessionLocal() as session:
        assert session.query(ReconciliationMatch).one().status == "approved"
        assert session.get(Sale, sale_id).payment_status == "paid"


# ---------------------------------------------------------------------------
# 18. Excel workbook
# ---------------------------------------------------------------------------
REQUIRED_SHEETS = {
    "Sales Register", "Purchase Register", "Transaction Ledger", "Inventory Master",
    "IMEI Register", "Customer Database", "Supplier Database", "Conversation Records",
    "Outstanding Balances", "Duplicate Records", "Discrepancy Report",
    "Reconciliation Results", "Verification Queue", "Evidence Index",
    "Processing Statistics", "Export Manifest", "Executive Dashboard",
}


def test_18_excel_export_has_required_sheets_proofs_and_numeric_money(client):
    from openpyxl import load_workbook

    from app.exports import generate_workbook
    from app.evidence.repository import make_proof_id, proof_id_sequence, store_evidence_bytes

    with SessionLocal() as session:
        sequence = proof_id_sequence(session) + 1
        evidence = store_evidence_bytes(
            session,
            proof_id=make_proof_id(sequence),
            original_filename="export-proof.png",
            data=image_bytes(["EXPORT PROOF"]),
            archive_name="exports.zip",
            archive_sha256="c" * 64,
            internal_path=f"export-{sequence}.png",
        )
        session.flush()
        sale = Sale(
            sale_code="SALE-000001", invoice_number="INV-EXPORT", customer_name="Export Customer",
            total_minor=3_150_025, currency="BDT", payment_status="unknown",
            verification_status="verified",
        )
        session.add(sale)
        session.flush()
        session.add(EvidenceLink(
            evidence_id=evidence.id, record_type="sale", record_id=sale.id, created_by="system",
        ))
        session.add(IMEIRecord(
            imei_code="IMEI-000001", imei1="356789012345678",
            verification_status="unverified",
        ))
        session.commit()
        result = generate_workbook(session, "acceptance.xlsx")
        session.commit()

    path = Path(result["path"])
    assert path.exists()
    workbook = load_workbook(path)
    assert REQUIRED_SHEETS <= set(workbook.sheetnames)
    assert "Product Catalogue" in workbook.sheetnames
    assert "Audit Trail" in workbook.sheetnames

    sales = workbook["Sales Register"]
    headers = [cell.value for cell in sales[2]]
    proof_column = headers.index("Proof IDs") + 1
    assert sales.cell(row=3, column=proof_column).value == "PRF-000001"
    total_cell = sales.cell(row=3, column=headers.index("Total") + 1)
    assert total_cell.value == 31500.25
    assert "BDT" in total_cell.number_format or "#,##0" in total_cell.number_format

    imei = workbook["IMEI Register"]
    imei_headers = [cell.value for cell in imei[2]]
    cell = imei.cell(row=3, column=imei_headers.index("IMEI 1") + 1)
    assert cell.value == "356789012345678"
    assert isinstance(cell.value, str)

    evidence_sheet = workbook["Evidence Index"]
    link_cell = evidence_sheet.cell(row=3, column=17)
    assert link_cell.value.startswith("file://")
    assert link_cell.hyperlink is not None

    manifest = workbook["Export Manifest"]
    manifest_text = " ".join(
        str(cell.value) for row in manifest.iter_rows() for cell in row if cell.value
    )
    assert "Sales Register" in manifest_text
    assert "Rows: Sales Register" in manifest_text
    assert "Integrity note" in manifest_text
