"""Turn printed Indonesian amounts and quantities into numbers.

Anything unclear returns None. These functions never guess.
"""

import re
from decimal import ROUND_HALF_UP, Decimal

_CURRENCY = re.compile(r"(?:rp|idr)\.?", re.IGNORECASE)
_NOISE = re.compile(r"[@:()+]")
_THOUSANDS = re.compile(r"(\d{1,3})(?:([., ])\d{3})(?:\2\d{3})*")
_DECIMALS = re.compile(r"(.+)([.,])(\d{1,2})")
_QUANTITY = re.compile(r"[x*@]?\s*(\d+(?:[.,]\d+)?|[.,]\d+)\s*[a-z]*\.?", re.IGNORECASE)


def _whole(text: str) -> int | None:
    if text.isascii() and text.isdigit():
        return int(text)
    if _THOUSANDS.fullmatch(text):
        return int(re.sub(r"[., ]", "", text))
    return None


def parse_amount(value: object) -> int | None:
    """Read an amount such as "108.900", "Rp 9,736" or "58000.00" as whole rupiah."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    text = _CURRENCY.sub("", str(value))
    text = _NOISE.sub(" ", text).strip()
    text = re.sub(r"[.,]-$", "", text)  # "45.500,-" is a common way to write 45.500
    negative = text.startswith("-") or text.endswith("-")
    text = re.sub(r"\s+", " ", text.strip("- "))

    whole = _whole(text)
    if whole is None:
        match = _DECIMALS.fullmatch(text)
        if match is None:
            return None
        head, separator, decimals = match.groups()
        # "12,34,5" must not pass: decimals need their own separator.
        if separator in head:
            return None
        head_value = _whole(head)
        if head_value is None:
            return None
        whole = int(Decimal(f"{head_value}.{decimals}").quantize(Decimal(1), ROUND_HALF_UP))
    return -whole if negative else whole


def parse_quantity(value: object) -> float | None:
    """Read a quantity such as "2 x", "x1", "1Prs", "1.00" or ".5"."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = _QUANTITY.fullmatch(str(value).strip())
    return float(match[1].replace(",", ".")) if match else None
