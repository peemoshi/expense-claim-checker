"""Arithmetic checks. They only report problems and never change a value."""

from typing import Literal

from pydantic import BaseModel

from .schema import Receipt

TOLERANCE = 2  # rupiah, enough for rounded tax

Status = Literal["passed", "failed", "unchecked", "unreadable"]
# Checks that involve the total. If none of them ran, nothing confirms the total.
TOTAL_CHECKS = {"C3", "C4", "C5"}


class CheckResult(BaseModel):
    check: Literal["C1", "C2", "C3", "C4", "C5"]
    passed: bool
    message: str | None = None  # plain words, only when the check failed


def money(value: float) -> str:
    return f"{value:,.0f}"


def _close(a: float, b: float) -> bool:
    return abs(a - b) <= TOLERANCE


def run_checks(receipt: Receipt) -> list[CheckResult]:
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


def status_of(receipt: Receipt | None, results: list[CheckResult]) -> Status:
    if receipt is None:
        return "unreadable"
    if not results:
        return "unchecked"
    return "passed" if all(result.passed for result in results) else "failed"
