import io
import json
import random
from pathlib import Path

import pytest
from PIL import Image

from receipt_checker.checks import LineItem, Receipt, run_checks
from receipt_checker.claims import (
    PLANTED, Claim, check_claims, is_one_digit_slip, load_policy, make_claims,
)
from receipt_checker.cord import crop_image, map_label
from receipt_checker.images import photo_distance, photo_hashes
from receipt_checker.results import Reading

ROOT = Path(__file__).parents[1]
POLICY = load_policy(ROOT / "config/policy.yaml")
LABELS = {k: map_label(v) for k, v in json.loads((ROOT / "tests/fixtures/validation_labels.json").read_text()).items()}


def read(total=50000, name="Tea"):
    receipt = Receipt(line_items=[LineItem(name=name, line_price=total)], total=total)
    return Reading(receipt, run_checks(receipt))


def claim(number=1, amount=50000, receipt_id="r1", image_id=None):
    return Claim(claim_id=f"C{number:03d}", employee_id="E001", receipt_id=receipt_id, image_id=image_id or receipt_id,
                 category="meals", amount=amount, submitted=f"2026-10-{number:02d}")


def reasons(reading, amount=50000):
    return set(check_claims([claim(amount=amount)], {"r1": reading}, {"r1": (0,)}, POLICY)["C001"].reasons)


def test_honest_claim_is_approved():
    assert reasons(read()) == set()


@pytest.mark.parametrize("amount, reason", [(65000, "amount_differs"), (5000, "possible_typo"), (500000, "possible_typo")])
def test_wrong_amounts(amount, reason):
    assert reason in reasons(read(), amount)


def test_policy_rules():
    assert reasons(read(300000), 300000) == {"over_limit"}
    assert reasons(read(name="6001-Plastic Bag Small")) == {"non_reimbursable"}
    assert reasons(read(name="BIR BINTANG")) == {"non_reimbursable"}
    assert reasons(read(name="Birthday cake")) == set()


def test_doubtful_readings_are_flagged():
    assert reasons(Reading(None, [])) == {"unreadable"}
    assert reasons(Reading(Receipt(total=50000), [])) == {"total_not_confirmed"}
    bad = Receipt(line_items=[LineItem(line_price=40000)], total=50000)
    assert reasons(Reading(bad, run_checks(bad))) == {"failed_checks"}


def test_only_the_later_duplicate_is_flagged():
    claims = [claim(2, image_id="r1_crop"), claim(1)]
    result = check_claims(claims, {"r1": read()}, {"r1": (0,), "r1_crop": (1,)}, POLICY)
    assert not result["C001"].flagged
    assert result["C002"].reasons == {"duplicate": "Same photo as claim C001."}


@pytest.mark.parametrize("a, b, slip", [
    (45500, 54500, True), (45500, 455500, True), (45500, 4550, True), (45500, 45600, True),
    (45500, 45500, False), (45500, 50000, False), (45500, 55400, False)])
def test_one_digit_slip(a, b, slip):
    assert is_one_digit_slip(a, b) is slip


def test_claims_are_the_same_every_time_and_hold_the_planted_problems():
    made = make_claims(LABELS, POLICY)
    assert made == make_claims(dict(reversed(LABELS.items())), POLICY)
    assert len(made.claims) == 98 + 8  # receipts 29 and 49 have no labelled total
    kinds = [p for problems in made.problems.values() for p in problems]
    assert {k: kinds.count(k) for k in PLANTED} == PLANTED
    assert kinds.count("non_reimbursable") == 3 and kinds.count("over_limit") >= 10
    assert len(made.crops) == 4 and all(0.02 <= f <= 0.04 for c in made.crops.values() for f in c)

    for c in made.claims:
        problems, total = made.problems[c.claim_id], LABELS[c.receipt_id].receipt.total
        if "typo" in problems:
            assert is_one_digit_slip(c.amount, total)
        elif "amount_mismatch" in problems:
            assert c.amount > total and not is_one_digit_slip(c.amount, total)
        else:
            assert c.amount == total


def test_perfect_readings_catch_every_planted_problem():
    made = make_claims(LABELS, POLICY)
    readings = {k: Reading(v.receipt, run_checks(v.receipt)) for k, v in LABELS.items()}
    rng = random.Random(0)
    hashes = {k: (rng.getrandbits(256),) for k in LABELS}
    hashes |= {crop: hashes[crop.removesuffix("_crop")] for crop in made.crops}
    decisions = check_claims(made.claims, readings, hashes, POLICY)
    assert all(decisions[claim_id].flagged for claim_id, problems in made.problems.items() if problems)


def photo(seed):
    out = io.BytesIO()
    small = Image.frombytes("L", (12, 16), random.Random(seed).randbytes(192))
    small.resize((600, 800), Image.Resampling.BICUBIC).save(out, format="PNG")
    return out.getvalue()


def test_photo_hash_finds_copies_and_crops_but_not_other_photos():
    original, limit = photo(1), POLICY.duplicate_hash_distance
    cropped = crop_image(original, (0.02, 0.035, 0.04, 0.025))
    assert photo_distance(photo_hashes(original), photo_hashes(original)) == 0
    assert photo_distance(photo_hashes(original), photo_hashes(cropped)) <= limit
    assert photo_distance(photo_hashes(photo(2)), photo_hashes(original)) > limit
