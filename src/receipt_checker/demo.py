"""Build the static demo page. Every decision on it is made here, by the real checker."""

import json
import random
from datetime import date
from pathlib import Path

from .checks import AMOUNT_FIELDS, run_checks
from .claims import SEED, Claim, Policy, _mismatch, _typo, check_claims
from .cord import Label, crop_image
from .images import photo_hashes
from .report import _small_image, words
from .results import Reading

TEMPLATE = Path(__file__).with_name("demo_template.html")
CHECK_NAMES = {
    "C1": "Quantity × unit price = line price",
    "C2": "Line prices add up to the subtotal",
    "C3": "Subtotal, tax, service and discount give the total",
    "C4": "Cash − total = change",
    "C5": "Line prices add up to the total",
}
CROP = (0.03, 0.03, 0.03, 0.03)


def _scenarios(total: int, reading: Reading, photo: bytes, policy: Policy) -> list[dict]:
    rng = random.Random(SEED)
    hashes = {"photo": photo_hashes(photo), "crop": photo_hashes(crop_image(photo, CROP))}

    def claim(number: int, amount: int, image_id: str = "photo") -> Claim:
        return Claim(claim_id=f"C{number}", employee_id="E001", receipt_id="photo", image_id=image_id,
                     category="meals", amount=amount, submitted=date(2026, 10, number))

    cases = [
        ("honest", "Honest claim", [claim(1, total)]),
        ("inflated", "Inflated amount", [claim(1, _mismatch(total, rng))]),
        ("typo", "Typing mistake", [claim(1, _typo(total, rng))]),
        ("twice", "Sent twice, second photo cropped", [claim(1, total), claim(2, total, "crop")]),
    ]
    result = []
    for key, name, claims in cases:
        decision = check_claims(claims, {"photo": reading}, hashes, policy)[claims[-1].claim_id]
        result.append({
            "key": key, "name": name, "amount": claims[-1].amount, "flagged": decision.flagged,
            "reasons": [{"title": words(k), "text": v} for k, v in decision.reasons.items()],
        })
    return result


def demo_data(
    picks: list[tuple[str, str]], readings: dict[str, Reading], labels: dict[str, Label],
    images: dict[str, Path], policy: Policy, folder: Path,
) -> list[dict]:
    data = []
    for receipt_id, title in picks:
        reading, label = readings[receipt_id], labels[receipt_id].receipt
        receipt = reading.receipt
        data.append({
            "id": receipt_id,
            "title": title,
            "image": _small_image(images[receipt_id], folder / "images"),
            "items": [item.model_dump() for item in receipt.line_items],
            "amounts": [{"name": words(f), "model": getattr(receipt, f), "label": getattr(label, f)}
                        for f in AMOUNT_FIELDS if getattr(receipt, f) is not None or getattr(label, f) is not None],
            "checks": [{"name": CHECK_NAMES[c.check], "passed": c.passed, "message": c.message} for c in run_checks(receipt)],
            "scenarios": _scenarios(label.total, reading, images[receipt_id].read_bytes(), policy),
        })
    return data


def write_demo(folder: Path, data: list[dict]) -> Path:
    # "</" can't appear inside a script element.
    text = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    page = folder / "index.html"
    folder.mkdir(parents=True, exist_ok=True)
    page.write_text(TEMPLATE.read_text(encoding="utf-8").replace("/*DATA*/[]", text), encoding="utf-8")
    return page
