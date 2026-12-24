"""Schema, number reading, answer parsing, arithmetic checks and the retry message.

This is one file on purpose. You upload it to Colab, so the notebook and this repo run the
same code. It needs only pydantic and must not import anything else from this project.

Nothing here corrects a value. The checks only report problems.
"""

import json
import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------- schema

AMOUNT_FIELDS = ("subtotal", "tax", "service_charge", "discount", "total", "cash_paid", "change")


class LineItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = None
    quantity: float | None = None
    unit_price: int | None = None
    line_price: int | None = None


class Receipt(BaseModel):
    """Money is in whole rupiah. Null means the value is not on the receipt."""

    model_config = ConfigDict(extra="forbid")

    line_items: list[LineItem] = Field(default_factory=list)
    subtotal: int | None = None
    tax: int | None = None
    service_charge: int | None = None
    discount: int | None = None
    total: int | None = None
    cash_paid: int | None = None
    change: int | None = None


# ---------------------------------------------------------------- numbers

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
    """Read "108.900", "Rp 9,736" or "58000.00" as whole rupiah. Unclear text gives None."""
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
        if separator in head:  # "12,34,5" is unclear
            return None
        head_value = _whole(head)
        if head_value is None:
            return None
        whole = int(Decimal(f"{head_value}.{decimals}").quantize(Decimal(1), ROUND_HALF_UP))
    return -whole if negative else whole


def parse_quantity(value: object) -> float | None:
    """Read "2 x", "x1", "1Prs", "1.00" or ".5". Unclear text gives None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = _QUANTITY.fullmatch(str(value).strip())
    return float(match[1].replace(",", ".")) if match else None


# ---------------------------------------------------------------- reading the model's answer


def _block_end(text: str, start: int) -> int | None:
    """Index just after the brace that closes the one at start, or None if it never closes."""
    depth, in_string, escaped = 0, False, False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
        elif char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return index + 1
    return None


def _last_json_object(text: str) -> dict | None:
    """The last complete top-level object. Pieces of a cut-off object are never used."""
    found, position = None, 0
    while (start := text.find("{", position)) != -1:
        end = _block_end(text, start)
        if end is None:
            break
        try:
            # Keep decimals as text: 108.900 would otherwise become 108.9.
            found = json.loads(text[start:end], parse_float=str)
        except json.JSONDecodeError:
            pass
        position = end
    return found


def parse_answer(text: str) -> Receipt | None:
    """Turn the model's text into a receipt, or None when the answer is unreadable."""
    value = _last_json_object(text)
    if value is None or not value.keys() & Receipt.model_fields.keys():
        return None
    raw_items = value.get("line_items")
    if raw_items is None:
        raw_items = []
    if not isinstance(raw_items, list) or not all(isinstance(item, dict) for item in raw_items):
        return None

    items = []
    for raw in raw_items:
        name = raw.get("name")
        items.append(
            LineItem(
                name=(str(name).strip() or None) if name is not None else None,
                quantity=parse_quantity(raw.get("quantity")),
                unit_price=parse_amount(raw.get("unit_price")),
                line_price=parse_amount(raw.get("line_price")),
            )
        )
    amounts = {field: parse_amount(value.get(field)) for field in AMOUNT_FIELDS}
    for field in ("discount", "change"):  # stored as positive numbers
        if amounts[field] is not None:
            amounts[field] = abs(amounts[field])
    return Receipt(line_items=items, **amounts)


# ---------------------------------------------------------------- arithmetic checks

TOLERANCE = 2  # rupiah, enough for rounded tax
TOTAL_CHECKS = {"C3", "C4", "C5"}  # if none of these ran, nothing confirms the total


class CheckResult(BaseModel):
    check: Literal["C1", "C2", "C3", "C4", "C5"]
    passed: bool
    message: str | None = None  # plain words, only when the check failed


def money(value: float) -> str:
    return f"{value:,.0f}"


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= TOLERANCE


def run_checks(receipt: Receipt) -> list[CheckResult]:
    """Run every check whose values are present."""
    r = receipt
    results: list[CheckResult] = []

    def add(check: str, passed: bool, message: str) -> None:
        results.append(CheckResult(check=check, passed=passed, message=None if passed else message))

    for item in r.line_items:
        if None not in (item.quantity, item.unit_price, item.line_price):
            expected = item.quantity * item.unit_price
            add(
                "C1",
                _close(expected, item.line_price),
                f'For "{item.name or "unnamed item"}", {item.quantity:g} x {money(item.unit_price)} is '
                f"{money(expected)} but you read the line price as {money(item.line_price)}.",
            )

    prices = [item.line_price for item in r.line_items]
    lines = sum(prices) if prices and None not in prices else None

    if lines is not None and r.subtotal is not None:
        tax_included = r.tax is not None and _close(lines, r.subtotal + r.tax)
        add(
            "C2",
            _close(lines, r.subtotal) or tax_included,
            f"The line items add up to {money(lines)} but you read the subtotal as {money(r.subtotal)}.",
        )

    if r.subtotal is not None and r.total is not None:
        expected = r.subtotal + (r.tax or 0) + (r.service_charge or 0) - (r.discount or 0)
        parts = f"Subtotal {money(r.subtotal)}"
        if r.tax is not None:
            parts += f" plus tax {money(r.tax)}"
        if r.service_charge is not None:
            parts += f" plus service {money(r.service_charge)}"
        if r.discount is not None:
            parts += f" minus discount {money(r.discount)}"
        add(
            "C3",
            _close(expected, r.total),
            f"{parts} is {money(expected)} but you read the total as {money(r.total)}.",
        )

    if None not in (r.cash_paid, r.total, r.change):
        expected = r.cash_paid - r.total
        add(
            "C4",
            _close(expected, r.change),
            f"Cash {money(r.cash_paid)} minus total {money(r.total)} is {money(expected)} "
            f"but you read the change as {money(r.change)}.",
        )

    no_breakdown = all(v is None for v in (r.subtotal, r.tax, r.service_charge, r.discount))
    if lines is not None and r.total is not None and no_breakdown:
        add(
            "C5",
            _close(lines, r.total),
            f"The line items add up to {money(lines)} but you read the total as {money(r.total)}.",
        )
    return results


def check_answer(text: str) -> list[CheckResult]:
    receipt = parse_answer(text)
    return run_checks(receipt) if receipt else []


# ---------------------------------------------------------------- retries

_RETRY = """Some numbers in your answer do not add up:
{failures}

Look at the photo again and re-read these numbers. One or more may be misread, or a line may be missing or repeated. Do not change a number just to make the sums work: if the receipt really prints these values, keep them. Return the complete answer again in the same format."""


_DOUBTFUL = {
    "C1": "the quantity, unit price and line price of an item",
    "C2": "the line prices and the subtotal",
    "C3": "the subtotal, tax, service charge, discount and total",
    "C4": "the total, the cash paid and the change",
    "C5": "the line prices and the total",
}
_FRESH = """

An earlier reading of this receipt had numbers that did not agree with each other:
{doubtful}

Read those numbers from the photo again with extra care, digit by digit, and check which line each one belongs to. Do not calculate or change a number to make the sums work."""


def fresh_note(results: list[CheckResult]) -> str | None:
    """Added to the prompt for a new reading. It names the doubtful fields but shows no earlier value,
    so the model can't repeat its old answer. None means no retry is needed."""
    failed = dict.fromkeys(result.check for result in results if not result.passed)
    return _FRESH.format(doubtful="\n".join(f"- {_DOUBTFUL[check]}" for check in failed)) if failed else None


def retry_message(results: list[CheckResult]) -> str | None:
    """Built from failed checks only, never from labels. None means no retry is needed."""
    failures = [f"- {result.message}" for result in results if not result.passed]
    return _RETRY.format(failures="\n".join(failures)) if failures else None
