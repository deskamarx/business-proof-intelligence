# Dependency and Model Manifest

## Python
- Python 3.12.16 (bundled via uv; system 3.15 unsupported due to wheel availability)
- requirements.lock.txt (98 entries)

## OCR engines
- PaddleOCR 3.7.0 + PaddlePaddle 3.3.1 (CPU, mkldnn disabled)
  - Models: PP-OCRv5_mobile_det, en_PP-OCRv5_mobile_rec, PP-OCRv5_server_rec
  - Cache: models/paddlex/official_models
- Tesseract 5.4.0 portable (tools/tesseract)
  - Languages: eng, ben, chi_sim, osd

## Frontend
- Node 20+, React 19, TypeScript, Vite 6, react-router-dom 7, lucide-react

## System
- Windows 11, CPU-only, no admin rights required
- SQLite (bundled with Python)
- Optional cloud AI only with explicit consent + DPAPI-protected key