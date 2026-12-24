"""Read the answers that came back from Colab."""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from .checks import TOTAL_CHECKS, CheckResult, Receipt, check_answer, fresh_note, parse_answer, retry_message


class ResultsError(RuntimeError):
    pass


class Attempt(BaseModel):
    raw_text: str
    seconds: float
    truncated: bool = False
    checks: list[CheckResult]


class Retry(Attempt):
    message: str


class Row(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    receipt_id: str
    split: str
    model: str
    model_revision: str
    prompt_version: str
    prompt_hash: str
    settings: dict
    created_at: str
    first: Attempt
    retry: Retry | None  # sees its previous answer
    fresh_retry: Retry | None = None  # starts again without seeing it

    def setup(self) -> tuple:
        return (self.split, self.model, self.model_revision, self.prompt_hash, str(self.settings))


@dataclass(frozen=True)
class Reading:
    """The answer that counts for one receipt. A receipt of None means unreadable."""

    receipt: Receipt | None
    checks: list[CheckResult]
    seconds: float = 0.0

    @property
    def failed(self) -> bool:
        return any(not check.passed for check in self.checks)

    @property
    def total_checked(self) -> bool:
        return any(check.check in TOTAL_CHECKS for check in self.checks)


def verify(row: Row) -> None:
    """Run the checks again here. A difference means Colab used other code."""
    for attempt in filter(None, (row.first, row.retry, row.fresh_retry)):
        if check_answer(attempt.raw_text) != attempt.checks:
            raise ResultsError(f"{row.receipt_id}: Colab's check results differ from this repo's.")
    if retry_message(row.first.checks) != (row.retry.message if row.retry else None):
        raise ResultsError(f"{row.receipt_id}: Colab's retry message differs from this repo's.")


def _verify_fresh(row: Row) -> None:
    expected = fresh_note(row.first.checks) if "fresh" in row.settings.get("retries", []) else None
    if expected != (row.fresh_retry.message if row.fresh_retry else None):
        raise ResultsError(f"{row.receipt_id}: Colab's fresh retry message differs from this repo's.")


def load_rows(path: Path, expected_ids: set[str], prompt: str) -> dict[str, Row]:
    if not Path(path).exists():
        raise ResultsError(f"{path} is missing. RUN_COLAB.md explains how to make it.")
    rows = [Row.model_validate_json(line) for line in Path(path).read_text().splitlines() if line.strip()]
    ids = [row.receipt_id for row in rows]
    if len(set(ids)) != len(ids):
        raise ResultsError(f"{path} has the same receipt more than once.")
    if set(ids) != expected_ids:
        missing, extra = sorted(expected_ids - set(ids)), sorted(set(ids) - expected_ids)
        raise ResultsError(f"{path}: {len(missing)} receipts missing {missing[:3]}, {len(extra)} unknown {extra[:3]}.")
    if len({row.setup() for row in rows}) > 1:
        raise ResultsError(f"{path} mixes different setups.")
    if rows[0].prompt_hash != hashlib.sha256(prompt.encode()).hexdigest():
        raise ResultsError(f"{path} was made with a different prompt than the one in this repo.")
    for row in rows:
        verify(row)
        _verify_fresh(row)
    return {row.receipt_id: row for row in sorted(rows, key=lambda row: row.receipt_id)}


def reading(row: Row, self_correction: bool = True) -> Reading:
    """The retry replaces the first answer, unless the retry is unreadable."""
    first = Reading(parse_answer(row.first.raw_text), row.first.checks, row.first.seconds)
    if not (self_correction and row.retry):
        return first
    seconds = row.first.seconds + row.retry.seconds
    second = parse_answer(row.retry.raw_text)
    if second is None:
        return Reading(first.receipt, first.checks, seconds)
    return Reading(second, row.retry.checks, seconds)


def fresh_reading(row: Row) -> Reading:
    """The fresh retry counts only if it passes the checks. Otherwise the first answer stays, and stays flagged."""
    first = reading(row, self_correction=False)
    if row.fresh_retry is None:
        return first
    seconds = row.first.seconds + row.fresh_retry.seconds
    second = Reading(parse_answer(row.fresh_retry.raw_text), row.fresh_retry.checks, seconds)
    if second.receipt is not None and second.checks and not second.failed:
        return second
    return Reading(first.receipt, first.checks, seconds)
