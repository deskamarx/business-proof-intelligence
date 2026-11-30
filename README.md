# Business Proof Intelligence (BPI)

Local-first application for turning business evidence (invoices, receipts, chat
screenshots, bank slips, IMEI photos) into structured, verified, reconciled and
auditable records. Every record is traceable to a permanent Proof ID.

## Quick start (Windows 11, no admin)

1. Extract the release ZIP.
2. Run `scripts\install_bpi.ps1` once (creates `.venv`, installs dependencies).
3. Run `scripts\start_bpi.bat` (starts server on http://127.0.0.1:8730 and opens browser).

## Tests

```
set PYTHONPATH=backend
.venv\Scripts\python.exe -m pytest -q
```

37 tests (18 acceptance + 19 unit). Real OCR tests use the bundled engines.

## Features

- 27 normalised SQLite tables, foreign keys, indexes
- Proof IDs `PRF-000001` ... with many-to-many evidence links
- CPU OCR: English/Chinese (PaddleOCR), Bengali (Tesseract)
- ZIP ingestion with traversal/bomb protection, SHA-256 + perceptual duplicates
- Structured extraction, conservative record creation, verification workbench
- Reconciliation proposals (never auto-approved)
- 17 required Excel sheets (+ Product Catalogue + Audit Trail = 19 tabs)
- Backups, audit logs, global search, dashboard

## Limitations

- OCR accuracy depends on image quality and language; low-confidence results are
  flagged for human verification rather than auto-corrected.
- Cloud AI is disabled by default and requires explicit consent.
- No git repository is included.