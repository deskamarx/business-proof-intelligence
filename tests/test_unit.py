"""Focused unit and integration checks beyond the 18 acceptance criteria."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from app.models import (
    EvidenceFile, EvidenceLink, OCRResult, Product, Sale, Transaction,
)
from conftest import image_bytes, make_zip


# ------------------------------------------------------------------- money
def test_money_round_trip_never_uses_floats():
    from app.core.money import format_money, from_minor, parse_amount, to_minor

    assert to_minor(Decimal("30000.00")) == 3_000_000
    assert to_minor(Decimal("0.01")) == 1
    assert str(from_minor(3_000_005)) == "30000.05"
    assert format_money(3_000_005) == "30,000.05 BDT"
    assert parse_amount("1,234.50")[0] == Decimal("1234.50")
    assert parse_amount("1.234.56")[1] == "ambiguous_decimal_separators"
    assert parse_amount("not money")[0] is None


def test_money_extraction_keeps_raw_and_currency():
    from app.core.money import extract_amounts

    amounts = extract_amounts("Total: BDT 12,500.75 only")
    assert amounts
    assert amounts[0]["raw"] == "12,500.75"
    assert amounts[0]["minor"] == 1_250_075
    assert amounts[0]["currency"] == "BDT"


# -------------------------------------------------------------- normalisers
def test_bengali_and_chinese_digits_normalise_for_parsing():
    from app.extraction.normalizers import normalize_digits, parse_date_candidates

    assert normalize_digits("৩০০০০") == "30000"
    assert normalize_digits("３０００") == "3000"
    dates = parse_date_candidates("তারিখ ১২/০৫/২০২৬")
    assert dates and dates[0]["iso"] == "2026-05-12"


def test_luhn_checksum_flags_invalid_imei():
    from app.extraction.normalizers import luhn_valid

    assert luhn_valid("356789012345672") is True
    assert luhn_valid("356789012345679") is False


# -------------------------------------------------------------------- ids
def test_sequence_identifiers_are_zero_padded_and_monotonic(db):
    from app.core.ids import next_sequence

    db.add(Sale(sale_code="SALE-000007", total_minor=100, currency="BDT"))
    db.flush()
    assert next_sequence(db, Sale, Sale.sale_code, "SALE") == "SALE-000008"


def test_perceptual_hash_bands_are_stable():
    from app.evidence.repository import hamming_distance, phash_bands

    bands = phash_bands("f0e1d2c3b4a5968778695a4b3c2d1e0f")
    assert len(bands) == 4
    assert phash_bands("f0e1d2c3b4a5968778695a4b3c2d1e0f") == bands
    assert hamming_distance("00", "ff") == 8


# -------------------------------------------------------------------- zip
def test_zip_file_count_limit_is_enforced(client, tmp_path, monkeypatch):
    from app.services.importer import ZipSafetyError, import_archive

    monkeypatch.setattr("app.config.settings.max_files_per_zip", 2)
    archive = make_zip(tmp_path / "too-many.zip", {
        "a.png": image_bytes(["A"]),
        "b.png": image_bytes(["B"]),
        "c.png": image_bytes(["C"]),
    })
    with pytest.raises(ZipSafetyError, match="above the configured limit"):
        from app.database.engine import SessionLocal

        with SessionLocal() as session:
            import_archive(archive, session)


def test_unsupported_and_corrupted_files_are_counted_not_dropped(client, tmp_path):
    from app.database.engine import SessionLocal
    from app.services.importer import import_archive

    archive = make_zip(tmp_path / "mixed.zip", {
        "good.png": image_bytes(["GOOD"]),
        "broken.jpg": b"this is not really a jpeg",
        "document.pdf": b"%PDF-1.4 not an image",
    })
    with SessionLocal() as session:
        batch = import_archive(archive, session)
        assert batch.imported_count == 1
        assert batch.corrupted_count == 1
        assert batch.unsupported_count == 1
        assert batch.status == "completed"
        statuses = sorted(row.status for row in session.query(EvidenceFile).all())
        assert statuses == ["corrupted", "queued", "unsupported"]


# --------------------------------------------------------- classification
def test_classifier_returns_multiple_candidates_with_reasons():
    from app.classification import classify

    results = classify(
        "bKash payment successful\nTrxID 8N7A2K1\nAmount 5000 Taka\nSender Rahim\n"
    )
    categories = {item.category for item in results}
    assert "mobile_financial_services" in categories
    assert all(item.reasons for item in results)


def test_low_confidence_classification_requires_review():
    from app.classification import classify
    from app.classification.classifier import needs_review

    results = classify("image of a wall")
    review, reason = needs_review(results, 0.2)
    assert review is True
    assert reason


# ------------------------------------------------------------- extraction
def test_extraction_preserves_imei_text_and_flags_bad_checksum(db, make_evidence):
    from app.extraction.extractor import build_imei_records, extract_fields

    evidence = make_evidence(image_bytes(["IMEI PROOF"]), "imei.png")
    text = "IMEI: 356789012345679\nModel: Samsung Galaxy A15"
    fields = extract_fields(text)
    assert fields.imeis == ["356789012345679"]
    records = build_imei_records(db, evidence.id, text, fields, 0.9)
    db.commit()
    assert records[0].imei1 == "356789012345679"
    assert records[0].checksum_valid is False
    from app.models import Discrepancy

    assert db.query(Discrepancy).count() == 1


# ----------------------------------------------------------------- search
def test_global_search_finds_records_and_verbatim_ocr_text(db, make_evidence):
    from app.services.search import global_search

    evidence = make_evidence(image_bytes(["SEARCH"]), "search.png")
    db.add(Sale(
        sale_code="SALE-000001", invoice_number="SEARCH-INV-9",
        customer_name="Search Customer", total_minor=100, currency="BDT",
    ))
    db.add(OCRResult(
        evidence_id=evidence.id, engine="paddle", text="UNIQUE-SEARCH-TOKEN inside",
        is_current=True,
    ))
    db.commit()

    result = global_search(db, "SEARCH-INV-9")
    assert result["results"]["sales"][0]["invoice"] == "SEARCH-INV-9"

    token = global_search(db, "UNIQUE-SEARCH-TOKEN")
    assert token["results"]["ocr_text"][0]["proof_id"] == evidence.proof_id


# --------------------------------------------------------------- settings
def test_secret_setting_is_encrypted_and_masked(db):
    from app.models import AppSetting
    from app.services.settings_store import all_settings, get_setting, set_setting

    set_setting(db, "cloud_ai_api_key", "super-secret-key")
    db.commit()
    row = db.get(AppSetting, "cloud_ai_api_key")
    assert "super-secret-key" not in row.value_json
    assert row.is_secret is True
    assert get_setting(db, "cloud_ai_api_key") == "super-secret-key"
    assert all_settings(db)["cloud_ai_api_key"] == "********"


# ----------------------------------------------------------------- backup
def test_backup_is_verified_and_restore_requires_confirmation(client):
    from app.services.backup import create_backup, list_backups, restore_backup

    result = create_backup("pytest")
    assert result["manifest"]["integrity_check"] == "ok"
    assert Path(result["path"]).exists()
    assert any(item["name"] == result["name"] for item in list_backups())

    with pytest.raises(ValueError, match="RESTORE"):
        restore_backup(result["name"], "nope")
    with pytest.raises(FileNotFoundError):
        restore_backup("does-not-exist.sqlite3", "RESTORE")


# -------------------------------------------------------------- dashboard
def test_dashboard_separates_verified_and_provisional_money(db):
    from app.services.dashboard import dashboard_summary

    db.add_all([
        Sale(sale_code="SALE-000001", total_minor=1_000_000, currency="BDT",
             verification_status="verified", payment_status="paid"),
        Sale(sale_code="SALE-000002", total_minor=2_000_000, currency="BDT",
             verification_status="unverified", payment_status="unknown"),
        Transaction(txn_code="TXN-000001", amount_minor=1_000_000, currency="BDT",
                    direction="in", verification_status="verified"),
    ])
    db.commit()
    summary = dashboard_summary(db)
    assert summary["records"]["sales"] == 2
    assert summary["financials"]["sales_verified_minor"] == 1_000_000
    assert summary["financials"]["sales_unverified_minor"] == 2_000_000
    assert summary["financials"]["sales_total_minor"] == 3_000_000


# -------------------------------------------------------------- API smoke
def test_api_smoke_endpoints_all_respond(client):
    paths = [
        "/api/health", "/api", "/api/system/info", "/api/dashboard",
        "/api/records/master/summary", "/api/records/sales", "/api/records/products",
        "/api/evidence", "/api/verification/queue", "/api/verification/stats",
        "/api/verification/discrepancies", "/api/reconciliation/summary",
        "/api/reconciliation/unmatched", "/api/settings", "/api/settings/cloud-ai",
        "/api/imports", "/api/processing/status", "/api/processing/jobs",
        "/api/backups", "/api/exports", "/api/search?q=proof", "/api/activity",
    ]
    for path in paths:
        response = client.get(path)
        assert response.status_code == 200, f"{path}: {response.status_code} {response.text[:200]}"


def test_api_serves_the_spa_and_security_headers(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "X-Content-Type-Options" in response.headers
    assert client.get("/verification").status_code == 200
    assert client.get("/api/does-not-exist").status_code == 404
    assert client.get("/api/health").json()["status"] == "ok"


def test_api_validation_rejects_bad_settings(client):
    response = client.patch("/api/settings", json={"values": {"ocr_engine": "magic"}})
    assert response.status_code == 400
    response = client.patch("/api/settings", json={"values": {"ocr_workers": 2}})
    assert response.status_code == 200
    assert response.json()["applied"]["ocr_workers"] == 2


# ------------------------------------------------------------ processing
def test_reprocessing_replaces_auto_records_but_keeps_verified_ones(client, monkeypatch):
    from app.services import pipeline
    from conftest import fake_ocr

    from app.database.engine import SessionLocal
    from app.evidence.repository import make_proof_id, proof_id_sequence, store_evidence_bytes

    with SessionLocal() as session:
        evidence = store_evidence_bytes(
            session, proof_id=make_proof_id(proof_id_sequence(session) + 1),
            original_filename="reprocess.png", data=image_bytes(["REPROCESS"]),
            archive_name="r.zip", archive_sha256="d" * 64, internal_path="reprocess.png",
        )
        session.commit()
        evidence_id = evidence.id

    text = "SALE INVOICE\nInvoice No: INV-9001\nCustomer: Repeat Customer\nTotal: 5000 BDT\n"
    monkeypatch.setattr(pipeline, "recognize", lambda *a, **k: fake_ocr(text, 0.9))
    pipeline.process_evidence(evidence_id)

    from app.models import Sale

    with SessionLocal() as session:
        sale = session.query(Sale).one()
        sale.verification_status = "verified"
        session.commit()

    pipeline.process_evidence(evidence_id, force=True)
    with SessionLocal() as session:
        sales = session.query(Sale).all()
        # Verified human work is never deleted by an automatic re-run.
        assert any(item.verification_status == "verified" for item in sales)
        assert session.query(OCRResult).filter_by(evidence_id=evidence_id, is_current=True).count() == 1
