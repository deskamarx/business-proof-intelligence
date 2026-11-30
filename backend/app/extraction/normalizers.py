"""Language-aware text normalisation.

Parsing helpers convert Bengali/Chinese numerals to ASCII *for parsing only*.
The original OCR text is always preserved untouched in ``ocr_results.text``.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime
from typing import Optional

BENGALI_DIGITS = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
CHINESE_DIGITS = str.maketrans("〇一二三四五六七八九", "0123456789")
FULLWIDTH_DIGITS = str.maketrans("０１２３４５６７８９", "0123456789")
ARABIC_INDIC = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}


def normalize_digits(text: str) -> str:
    return (
        text.translate(BENGALI_DIGITS)
        .translate(CHINESE_DIGITS)
        .translate(FULLWIDTH_DIGITS)
        .translate(ARABIC_INDIC)
    )


def clean_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "")
    text = text.replace("\u00a0", " ").replace("\u200b", "")
    text = re.sub(r"[ \t]+", " ", text)
    return "\n".join(line.strip() for line in text.splitlines()).strip()


def parse_date_candidates(text: str) -> list[dict]:
    """Extract date candidates.  Raw text is retained; ambiguous values are flagged."""
    normalised = normalize_digits(text)
    found: list[dict] = []
    seen: set[str] = set()

    def add(raw: str, value: date, confidence: float, ambiguous: bool = False):
        iso = value.isoformat()
        if iso in seen:
            return
        seen.add(iso)
        found.append({"raw": raw, "iso": iso, "confidence": confidence, "ambiguous": ambiguous})

    for match in re.finditer(r"(?<!\d)(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)", normalised):
        try:
            value = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
            add(match.group(0), value, 0.95)
        except ValueError:
            continue

    for match in re.finditer(r"(?<!\d)(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})(?!\d)", normalised):
        day, month, year = (int(match.group(i)) for i in (1, 2, 3))
        if year < 100:
            year += 2000
        if not (1 <= day <= 31 and 1 <= month <= 12):
            continue
        ambiguous = day <= 12 and month <= 12 and day != month
        try:
            value = date(year, month, day)
        except ValueError:
            continue
        add(match.group(0), value, 0.8 if not ambiguous else 0.62, ambiguous)

    for match in re.finditer(r"(?<!\d)(\d{1,2})[\s-]+([A-Za-z]{3,9})[\s,-]+(20\d{2})", normalised):
        month = MONTHS.get(match.group(2).lower())
        if not month:
            continue
        try:
            add(match.group(0), date(int(match.group(3)), month, int(match.group(1))), 0.92)
        except ValueError:
            continue

    for match in re.finditer(r"([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(20\d{2})", normalised):
        month = MONTHS.get(match.group(1).lower())
        if not month:
            continue
        try:
            add(match.group(0), date(int(match.group(3)), month, int(match.group(2))), 0.92)
        except ValueError:
            continue

    for match in re.finditer(r"(20\d{2})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", normalised):
        try:
            add(match.group(0), date(int(match.group(1)), int(match.group(2)), int(match.group(3))), 0.95)
        except ValueError:
            continue

    for match in re.finditer(r"(?<!\d)(14|15|16|17|18|19|20)\d{11}(?!\d)", normalised):
        # 14-digit NID-like numbers are not dates; skip.
        continue
    found.sort(key=lambda item: item["confidence"], reverse=True)
    return found


_TIME_RE = re.compile(
    r"(?<!\d)(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(am|pm)?(?!\d)", re.IGNORECASE
)


def parse_times(text: str) -> list[dict]:
    normalised = normalize_digits(text)
    results = []
    for match in _TIME_RE.finditer(normalised):
        hour, minute = int(match.group(1)), int(match.group(2))
        ampm = (match.group(4) or "").lower()
        if ampm:
            if not 1 <= hour <= 12:
                continue
            if ampm == "pm" and hour != 12:
                hour += 12
            if ampm == "am" and hour == 12:
                hour = 0
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            continue
        results.append(
            {
                "raw": match.group(0),
                "value": f"{hour:02d}:{minute:02d}" + (f":{match.group(3)}" if match.group(3) else ""),
                "confidence": 0.9 if ampm else 0.7,
            }
        )
    return results


def luhn_valid(number: str) -> bool:
    digits = [int(c) for c in number if c.isdigit()]
    if not digits:
        return False
    checksum = 0
    parity = len(digits) % 2
    for index, digit in enumerate(digits):
        if index % 2 == parity:
            digit *= 2
            if digit > 9:
                digit -= 9
        checksum += digit
    return checksum % 10 == 0


def title_name(raw: str) -> str:
    raw = re.sub(r"\s+", " ", raw).strip(" :：-|")
    return raw[:200]


def normalise_identifier(raw: str) -> str:
    return re.sub(r"[^A-Za-z0-9\-_/.]", "", raw).strip()
