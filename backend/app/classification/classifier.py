"""Rule-based document classifier.

Every decision keeps its reasons so a reviewer can see exactly why an image was
classified.  Low-confidence results are sent to the verification queue.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.extraction.normalizers import clean_text, normalize_digits
from app.extraction import patterns

CATEGORIES = [
    "sales", "purchases", "payments", "bank_transfers", "mobile_financial_services",
    "inventory", "stock_transfers", "imei_records", "supplier_invoices",
    "customer_invoices", "conversations", "refunds", "returns", "disputes", "miscellaneous",
]

KEYWORDS: dict[str, list[tuple[str, float]]] = {
    "sales": [
        ("sale", 1.4), ("sold", 1.2), ("sales", 1.4), ("selling", 1.0), ("bill", 1.1),
        ("customer", 1.2), ("invoice", 0.8), ("qty", 0.8), ("unit price", 1.0),
        ("বিক্রয়", 1.6), ("বিক্রি", 1.4), ("গ্রাহক", 1.3), ("বিল", 1.0), ("রসিদ", 0.8),
        ("销售", 1.6), ("出售", 1.4), ("客户", 1.2), ("发票", 0.8),
    ],
    "purchases": [
        ("purchase", 1.5), ("purchased", 1.4), ("supplier", 1.3), ("vendor", 1.2),
        ("cost price", 1.2), ("bill from", 1.1), ("procurement", 1.1),
        ("ক্রয়", 1.6), ("কেনা", 1.2), ("সরবরাহকারী", 1.4), ("供应商", 1.6), ("采购", 1.5),
    ],
    "payments": [
        ("payment", 1.2), ("paid", 1.0), ("received", 0.9), ("cash", 1.0), ("due", 0.7),
        ("পরিশোধ", 1.4), ("পেমেন্ট", 1.4), ("জমা", 1.0), ("付款", 1.3), ("已付", 1.0),
    ],
    "bank_transfers": [
        ("bank", 1.4), ("transfer", 1.3), ("account", 0.9), ("neft", 1.5), ("rtgs", 1.5),
        ("iban", 1.4), ("debited", 1.1), ("credited", 1.1), ("balance", 0.8),
        ("ব্যাংক", 1.6), ("স্থানান্তর", 1.2), ("银行", 1.5), ("转账", 1.3),
    ],
    "mobile_financial_services": [
        ("bkash", 2.0), ("nagad", 2.0), ("rocket", 1.6), ("upay", 1.6), ("mfs", 1.4),
        ("txnid", 1.3), ("trxid", 1.3), ("transaction id", 1.0), ("mobile banking", 1.5),
        ("বিকাশ", 2.0), ("নগদ", 2.0), ("রকেট", 1.5), ("মোবাইল ব্যাংকিং", 1.6),
    ],
    "inventory": [
        ("stock", 1.5), ("inventory", 1.5), ("quantity in hand", 1.5), ("warehouse", 1.0),
        ("godown", 1.0), ("স্টক", 1.5), ("মজুদ", 1.3), ("গুদাম", 1.0), ("库存", 1.6),
    ],
    "stock_transfers": [
        ("stock transfer", 2.0), ("branch transfer", 1.8), ("transfer to", 1.0),
        ("transferred", 1.2), ("স্টক ট্রান্সফার", 2.0), ("শাখা", 0.8), ("调拨", 1.8),
    ],
    "imei_records": [
        ("imei", 2.2), ("serial number", 1.5), ("serial no", 1.4), ("s/n", 1.2),
        ("আইএমইআই", 2.0), ("সিরিয়াল", 1.4), ("串号", 2.0), ("序列号", 1.5),
    ],
    "supplier_invoices": [
        ("supplier invoice", 2.2), ("purchase invoice", 2.0), ("bill from", 1.5),
        ("vendor invoice", 2.0), ("সরবরাহকারী ইনভয়েস", 2.0), ("供应商发票", 2.2),
    ],
    "customer_invoices": [
        ("customer invoice", 2.2), ("sales invoice", 2.0), ("tax invoice", 1.6),
        ("bill to", 1.2), ("গ্রাহক ইনভয়েস", 2.0), ("销售发票", 2.2),
    ],
    "conversations": [
        ("whatsapp", 2.4), ("messenger", 2.0), ("telegram", 2.0), ("wechat", 2.0),
        ("typing", 1.8), ("online", 1.0), ("last seen", 1.6), ("message", 0.8),
        ("আজ", 0.7), ("কাল", 0.7), ("ভাই", 1.0), ("微信", 2.0), ("聊天", 1.8),
    ],
    "refunds": [
        ("refund", 2.0), ("refunded", 2.0), ("money back", 1.6),
        ("রিফান্ড", 2.0), ("টাকা ফেরত", 1.8), ("退款", 2.0),
    ],
    "returns": [
        ("return", 1.6), ("returned", 1.8), ("exchange", 1.4), ("ফেরত", 1.7), ("退货", 1.8),
    ],
    "disputes": [
        ("dispute", 2.0), ("complaint", 1.8), ("complain", 1.7), ("wrong item", 1.8),
        ("damaged", 1.5), ("অভিযোগ", 2.0), ("ভুল", 1.2), ("নষ্ট", 1.4), ("投诉", 1.9),
    ],
}


@dataclass
class ClassificationResult:
    category: str
    confidence: float
    reasons: list[str]
    is_primary: bool = False


def _score_category(category: str, text: str, lowered: str) -> tuple[float, list[str]]:
    score = 0.0
    reasons: list[str] = []
    for keyword, weight in KEYWORDS.get(category, []):
        occurrences = lowered.count(keyword.lower())
        if occurrences:
            contribution = weight * min(occurrences, 3) / (1 + 0.15 * max(0, occurrences - 1))
            score += contribution
            reasons.append(f"keyword '{keyword}' x{occurrences} (+{contribution:.2f})")

    if category in ("sales", "customer_invoices", "supplier_invoices", "purchases"):
        invoice = patterns.INVOICE_NUMBER.search(text)
        if invoice:
            score += 1.0
            reasons.append(f"invoice number '{invoice.group(1)}' (+1.00)")
        if patterns.AMOUNT_LABEL.search(text):
            score += 0.5
            reasons.append("amount label (+0.50)")

    if category == "mobile_financial_services":
        method = patterns.MFS_METHODS.search(lowered)
        if method:
            score += 1.2
            reasons.append(f"MFS provider '{method.group(1)}' (+1.20)")
        if patterns.REFERENCE_NUMBER.search(text):
            score += 0.7
            reasons.append("transaction reference (+0.70)")

    if category == "bank_transfers" and patterns.BANK_METHODS.search(lowered):
        score += 0.8
        reasons.append("bank keyword (+0.80)")

    if category == "imei_records":
        from app.extraction.patterns import IMEI_LABEL

        if IMEI_LABEL.search(text):
            score += 1.5
            reasons.append("IMEI/serial label (+1.50)")

    if category == "inventory" and patterns.STOCK_WORDS.search(lowered):
        score += 0.8
        reasons.append("stock vocabulary (+0.80)")

    if category == "conversations":
        short_lines = sum(1 for line in text.splitlines() if 0 < len(line.strip()) <= 80)
        if short_lines >= 6:
            score += 0.6
            reasons.append(f"{short_lines} short lines (+0.60)")
        if patterns.CONVERSATION_WORDS.search(lowered):
            score += 0.5
            reasons.append("messaging UI vocabulary (+0.50)")

    if category == "returns" and patterns.REFUND_WORDS.search(lowered):
        score += 0.4
        reasons.append("refund vocabulary (+0.40)")

    return score, reasons


def classify(text: str) -> list[ClassificationResult]:
    clean = clean_text(text)
    if not clean:
        return [ClassificationResult("miscellaneous", 0.05, ["no OCR text"], True)]
    lowered = normalize_digits(clean).lower()
    scored: list[tuple[str, float, list[str]]] = []
    for category in CATEGORIES:
        if category == "miscellaneous":
            continue
        score, reasons = _score_category(category, clean, lowered)
        if score > 0:
            scored.append((category, score, reasons))

    if not scored:
        return [ClassificationResult("miscellaneous", 0.15, ["no business signals detected"], True)]

    scored.sort(key=lambda item: item[1], reverse=True)
    maximum = scored[0][1]
    results: list[ClassificationResult] = []
    for index, (category, score, reasons) in enumerate(scored):
        confidence = min(0.97, 0.25 + 0.55 * (score / max(maximum, 0.001)) - 0.01 * index)
        if index == 0:
            confidence = min(0.97, 0.3 + 0.5 * min(1.0, score / 4.0) + 0.15)
        if confidence < 0.3:
            continue
        results.append(
            ClassificationResult(category, round(confidence, 3), reasons, is_primary=(index == 0))
        )
    # Keep at most three categories; multiple categories are legitimate.
    results = results[:3]
    # Invoice-specific refinement of the primary sales/purchase category.
    if results:
        primary = results[0]
        lowered_all = lowered
        if primary.category in ("sales", "purchases"):
            invoice = patterns.INVOICE_NUMBER.search(clean)
            if invoice:
                if "supplier" in lowered_all or "bill from" in lowered_all or "vendor" in lowered_all:
                    primary.category = "supplier_invoices"
                elif primary.category == "sales" and ("customer" in lowered_all or "bill to" in lowered_all):
                    primary.category = "customer_invoices"
    return results


def needs_review(results: list[ClassificationResult], ocr_confidence: float | None) -> tuple[bool, str]:
    if not results:
        return True, "No classification produced"
    primary = results[0]
    if primary.category == "miscellaneous":
        return True, "Document could not be confidently classified"
    if primary.confidence < 0.55:
        return True, f"Low classification confidence ({primary.confidence:.2f})"
    if ocr_confidence is not None and ocr_confidence < 0.5:
        return True, f"Low OCR confidence ({ocr_confidence:.2f})"
    return False, ""
