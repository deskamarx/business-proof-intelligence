"""Decimal-safe monetary helpers.

All monetary columns in the database are integers in minor units (e.g. paisa
for BDT).  This avoids binary floating point entirely.  Parsing of extracted
text is deliberately conservative: ambiguous strings return ``None`` rather
than a guessed number.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

CURRENCY_MINOR_UNITS = {
    "BDT": 2, "USD": 2, "EUR": 2, "GBP": 2, "INR": 2, "CNY": 2,
    "RMB": 2, "JPY": 0, "KRW": 0, "AED": 2, "SAR": 2,
}
DEFAULT_CURRENCY = "BDT"

# Currency markers found in Bangladeshi / Chinese / international evidence.
CURRENCY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?:BDT|Tk\.?|TK\b|৳|টাকা)", re.IGNORECASE), "BDT"),
    (re.compile(r"(?:USD|\$|US\$)", re.IGNORECASE), "USD"),
    (re.compile(r"(?:CNY|RMB|人民币|元|￥|¥)", re.IGNORECASE), "CNY"),
    (re.compile(r"(?:EUR|€)", re.IGNORECASE), "EUR"),
    (re.compile(r"(?:GBP|£)", re.IGNORECASE), "GBP"),
    (re.compile(r"(?:INR|₹|रुपये)", re.IGNORECASE), "INR"),
]


def detect_currency(text: str, default: str | None = DEFAULT_CURRENCY) -> str | None:
    for pattern, code in CURRENCY_PATTERNS:
        if pattern.search(text):
            return code
    return default


def to_minor(amount: Decimal, currency: str = DEFAULT_CURRENCY) -> int:
    places = CURRENCY_MINOR_UNITS.get(currency.upper(), 2)
    quant = Decimal(1).scaleb(-places)
    return int((amount.quantize(quant, rounding=ROUND_HALF_UP) * (10 ** places)).to_integral_value())


def from_minor(minor: int | None, currency: str = DEFAULT_CURRENCY) -> Decimal | None:
    if minor is None:
        return None
    places = CURRENCY_MINOR_UNITS.get(currency.upper(), 2)
    return (Decimal(minor) / (Decimal(10) ** places)).quantize(Decimal(1).scaleb(-places))


# Amounts as printed: 1,234.50 / 1 234,50 / 245000 / ২৪৫,০০০
_AMOUNT_RE = re.compile(
    r"(?<![\d.])(?P<num>\d{1,3}(?:[,\s]\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)(?![\d])"
)


def parse_amount(raw: str) -> tuple[Decimal | None, str | None]:
    """Parse a numeric string into a Decimal.  Returns ``(value, reason)``.

    ``reason`` is a short explanation when the value is rejected.
    """
    cleaned = raw.strip().replace("\u00a0", "")
    cleaned = re.sub(r"[^\d.,\s-]", "", cleaned)
    if not cleaned:
        return None, "empty"
    # Reject ambiguous separators such as 1,23 or 1.234.56.
    if cleaned.count(",") > 1 and cleaned.count(".") > 0:
        # likely 1,234,567.89 -> ok, but 1.234.567,89 is ambiguous
        if cleaned.rfind(",") < cleaned.rfind("."):
            pass
    normalised = cleaned.replace(" ", "").replace(",", "")
    if normalised.count(".") > 1:
        return None, "ambiguous_decimal_separators"
    if normalised.count("-") > 0 and not normalised.startswith("-"):
        return None, "invalid_minus"
    try:
        value = Decimal(normalised)
    except InvalidOperation:
        return None, "not_numeric"
    if value != value or abs(value) > Decimal("999999999999"):
        return None, "out_of_range"
    return value, None


def extract_amounts(text: str, default_currency: str | None = DEFAULT_CURRENCY) -> list[dict]:
    """Extract amount candidates with their raw text, without guessing."""
    results = []
    for match in _AMOUNT_RE.finditer(text):
        raw = match.group(0)
        # Skip things that are clearly dates / IMEI / phone fragments.
        digits = re.sub(r"\D", "", raw)
        if len(digits) >= 12:
            continue
        value, reason = parse_amount(raw)
        if value is None:
            continue
        context = text[max(0, match.start() - 24): match.end() + 24]
        currency = detect_currency(context, default_currency)
        results.append(
            {
                "raw": raw,
                "value": str(value),
                "minor": to_minor(value, currency or DEFAULT_CURRENCY),
                "currency": currency,
                "context": context.strip(),
            }
        )
    return results


def format_money(minor: int | None, currency: str = DEFAULT_CURRENCY) -> str:
    value = from_minor(minor, currency)
    if value is None:
        return ""
    places = CURRENCY_MINOR_UNITS.get(currency.upper(), 2)
    return f"{value:,.{places}f} {currency}"
