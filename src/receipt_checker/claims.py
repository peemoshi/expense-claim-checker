"""Make synthetic expense claims with known problems, and check them."""

import random
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

from .checks import Receipt, money
from .cord import Label
from .images import photo_distance
from .results import Reading

SEED = 20261224
QUARTER_START = date(2026, 10, 1)
PLANTED = {"amount_mismatch": 6, "typo": 6, "duplicate": 4, "duplicate_cropped": 4}
PROBLEMS = (*PLANTED, "over_limit", "non_reimbursable")

Reason = Literal[
    "unreadable", "failed_checks", "total_not_confirmed", "amount_differs",
    "possible_typo", "duplicate", "over_limit", "non_reimbursable",
]
# The flag reason that correctly explains each problem.
RIGHT_REASON: dict[str, Reason] = {
    "amount_mismatch": "amount_differs",
    "typo": "possible_typo",
    "duplicate": "duplicate",
    "duplicate_cropped": "duplicate",
    "over_limit": "over_limit",
    "non_reimbursable": "non_reimbursable",
}


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limit_per_claim: int
    amount_tolerance: int
    non_reimbursable_items: dict[str, list[str]]
    duplicate_hash_distance: int

    def banned_item(self, receipt: Receipt) -> tuple[str, str] | None:
        """The first (item name, group) that can't be claimed."""
        for item in receipt.line_items:
            name = " ".join((item.name or "").lower().split())
            for group, words in self.non_reimbursable_items.items():
                if any(re.search(rf"\b{re.escape(word)}\b", name) for word in words):
                    return item.name, group
        return None


def load_policy(path: Path) -> Policy:
    return Policy.model_validate(yaml.safe_load(Path(path).read_text()))


class Claim(BaseModel):
    """What the checker sees. The true problems are kept apart from it."""

    claim_id: str
    employee_id: str
    receipt_id: str
    image_id: str  # differs from receipt_id for a cropped photo
    category: str
    amount: int
    submitted: date


class ClaimSet(BaseModel):
    claims: list[Claim]
    problems: dict[str, list[str]]  # claim_id -> true problems
    crops: dict[str, tuple[float, float, float, float]]  # image_id -> share cut from each edge


# ---------------------------------------------------------------- making claims


def is_one_digit_slip(a: int, b: int) -> bool:
    """True for one digit swapped with its neighbour, added, removed or changed."""
    x, y = str(a), str(b)
    if x == y:
        return False
    if len(x) == len(y):
        different = [i for i in range(len(x)) if x[i] != y[i]]
        if len(different) == 1:
            return True
        return (
            len(different) == 2
            and different[1] == different[0] + 1
            and x[different[0]] == y[different[1]]
            and x[different[1]] == y[different[0]]
        )
    short, long = sorted((x, y), key=len)
    return len(long) == len(short) + 1 and any(long[:i] + long[i + 1:] == short for i in range(len(long)))


def _mismatch(total: int, rng: random.Random) -> int:
    while True:
        amount = round(total * rng.uniform(1.1, 1.5) / 500) * 500
        if amount > total and not is_one_digit_slip(amount, total):
            return amount


def _typo(total: int, rng: random.Random) -> int:
    digits = str(total)
    options = {int(digits[:i] + digits[i] + digits[i:]) for i in range(len(digits))}
    for i in range(len(digits) - 1):
        swapped = digits[:i] + digits[i + 1] + digits[i] + digits[i + 2:]
        if swapped[0] != "0":
            options.add(int(swapped))
    return rng.choice(sorted(options - {total}))


def _category(receipt: Receipt) -> str:
    names = " ".join((item.name or "").lower() for item in receipt.line_items)
    return "groceries" if re.search(r"\b(sabun|beras|telur|minyak|gula|sayur|shampoo|tissue)\b", names) else "meals"


def make_claims(labels: dict[str, Label], policy: Policy) -> ClaimSet:
    rng = random.Random(SEED)
    totals = {
        receipt_id: label.receipt.total
        for receipt_id, label in sorted(labels.items())
        if label.receipt.total and "total" not in label.unscorable
    }
    clean = [
        receipt_id
        for receipt_id, total in totals.items()
        if total <= policy.limit_per_claim and not policy.banned_item(labels[receipt_id].receipt)
    ]
    kinds = [kind for kind, count in PLANTED.items() for _ in range(count)]
    planted = dict(zip(rng.sample(clean, len(kinds)), kinds, strict=True))

    drafts: list[tuple[dict, list[str]]] = []
    crops = {}
    for receipt_id, total in totals.items():
        kind = planted.get(receipt_id)
        receipt = labels[receipt_id].receipt
        submitted = QUARTER_START + timedelta(days=rng.randrange(75))
        draft = {
            "employee_id": f"E{rng.randrange(1, 31):03d}",
            "receipt_id": receipt_id,
            "image_id": receipt_id,
            "category": _category(receipt),
            "amount": total,
            "submitted": submitted,
        }
        problems = []
        if kind in ("amount_mismatch", "typo"):
            draft["amount"] = _mismatch(total, rng) if kind == "amount_mismatch" else _typo(total, rng)
            problems.append(kind)
        if max(total, draft["amount"]) > policy.limit_per_claim:
            problems.append("over_limit")
        if policy.banned_item(receipt):
            problems.append("non_reimbursable")
        drafts.append((draft, problems))

        if kind in ("duplicate", "duplicate_cropped"):
            again = {**draft, "submitted": submitted + timedelta(days=rng.randrange(1, 15))}
            if kind == "duplicate_cropped":
                again["image_id"] = f"{receipt_id}_crop"
                crops[again["image_id"]] = tuple(round(rng.uniform(0.02, 0.04), 4) for _ in range(4))
            drafts.append((again, [kind]))

    drafts.sort(key=lambda draft: (draft[0]["submitted"], draft[0]["receipt_id"]))
    claims, problems = [], {}
    for number, (draft, truth) in enumerate(drafts, start=1):
        claim = Claim(claim_id=f"C{number:03d}", **draft)
        claims.append(claim)
        problems[claim.claim_id] = truth
    return ClaimSet(claims=claims, problems=problems, crops=crops)


# ---------------------------------------------------------------- checking claims


class Decision(BaseModel):
    claim_id: str
    reasons: dict[Reason, str]  # empty means approved

    @property
    def flagged(self) -> bool:
        return bool(self.reasons)


def check_claims(
    claims: list[Claim], readings: dict[str, Reading], hashes: dict[str, tuple[int, ...]], policy: Policy
) -> dict[str, Decision]:
    """Approve or flag each claim from the model's reading and the photo. No labels are used."""
    decisions, earlier = {}, []
    for claim in sorted(claims, key=lambda c: (c.submitted, c.claim_id)):
        reading = readings[claim.receipt_id]
        receipt = reading.receipt
        reasons: dict[Reason, str] = {}

        if receipt is None or receipt.total is None:
            reasons["unreadable"] = "No total could be read from the receipt."
        elif not reading.total_checked:
            reasons["total_not_confirmed"] = "The receipt has too few numbers to confirm the total."
        if reading.failed:
            reasons["failed_checks"] = " ".join(c.message for c in reading.checks if not c.passed)

        if receipt and receipt.total is not None and abs(claim.amount - receipt.total) > policy.amount_tolerance:
            slip = is_one_digit_slip(claim.amount, receipt.total)
            reasons["possible_typo" if slip else "amount_differs"] = (
                f"Claimed {money(claim.amount)} but the receipt total reads {money(receipt.total)}."
            )

        photo = hashes[claim.image_id]
        for other in earlier:
            if photo_distance(photo, hashes[other.image_id]) <= policy.duplicate_hash_distance:
                reasons["duplicate"] = f"Same photo as claim {other.claim_id}."
                break

        highest = max(claim.amount, receipt.total or 0) if receipt else claim.amount
        if highest > policy.limit_per_claim:
            reasons["over_limit"] = f"{money(highest)} is over the limit of {money(policy.limit_per_claim)}."
        if receipt and (banned := policy.banned_item(receipt)):
            reasons["non_reimbursable"] = f'"{banned[0]}" can\'t be claimed ({banned[1].replace("_", " ")}).'

        decisions[claim.claim_id] = Decision(claim_id=claim.claim_id, reasons=reasons)
        earlier.append(claim)
    return decisions
