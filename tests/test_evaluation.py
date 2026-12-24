import pytest

from receipt_checker.checks import LineItem, Receipt, check_answer, retry_message, run_checks
from receipt_checker.claims import Claim, ClaimSet, Decision
from receipt_checker.cord import Label
from receipt_checker.evaluation import (
    label_disagreements, match_items, score_claims, score_correction, score_stage, share,
    worst_decisions, worst_readings,
)
from receipt_checker.results import Attempt, Reading, Retry, Row


def item(name, price):
    return LineItem(name=name, line_price=price)


def read(receipt, seconds=1.0):
    return Reading(receipt, run_checks(receipt) if receipt else [], seconds)


def row(first, second=None):
    checks = check_answer(first)
    message = retry_message(checks)
    assert (message is None) == (second is None)
    retry = Retry(raw_text=second, seconds=2, checks=check_answer(second), message=message) if second else None
    return Row(receipt_id="a", split="test", model="m", model_revision="r", prompt_version="v2_strict", prompt_hash="h",
               settings={}, created_at="now", first=Attempt(raw_text=first, seconds=1, checks=checks), retry=retry)


def test_wilson_interval():
    result = share(8, 10)
    assert (round(result["low"], 3), round(result["high"], 3)) == (0.490, 0.943)
    assert share(0, 0)["share"] is None


def test_items_match_on_price_and_similar_name_once():
    label = [item("Nasi Putih", 7000), item("Es Teh", 5000)]
    assert match_items([item("NASI PUTlH", 7000), item("Nasi Putih", 7000), item("Es Teh", 6000)], label) == [(1, 0)]
    assert match_items([item("Kopi", 7000)], label) == []


def test_stage_scores():
    labels = {
        "a": Label(Receipt(line_items=[item("Tea", 5000)], total=5000)),
        "b": Label(Receipt(line_items=[item("Bun", 3000)], subtotal=3000, total=3000)),
        "c": Label(Receipt(total=9000), frozenset({"discount"})),
    }
    readings = {
        "a": read(Receipt(line_items=[item("Tea", 5000)], total=5000, tax=500)),  # invented tax
        "b": read(Receipt(line_items=[item("Bun", 3000)], subtotal=3000, total=8000)),  # wrong total, caught
        "c": read(None),
    }
    s = score_stage(readings, labels)
    assert (s["field_accuracy"]["total"]["k"], s["field_accuracy"]["total"]["n"]) == (1, 3)
    assert s["field_accuracy"]["discount"]["n"] == 2
    assert (s["hallucination"]["k"], s["hallucination"]["n"]) == (1, 21 - 1 - 4)
    assert (s["item_precision"]["k"], s["item_precision"]["n"], s["item_recall"]["n"]) == (2, 2, 2)
    assert (s["wrong_totals_caught"]["k"], s["wrong_totals_caught"]["n"]) == (1, 2)
    assert (s["unreadable"], s["failed_checks"], s["seconds_per_receipt"]) == (1, 1, 1.0)


def test_correction_counts_fixed_and_broken():
    labels = {"a": Label(Receipt(line_items=[item("Tea", 5000)], subtotal=5000, tax=500, total=5500))}
    line = '"line_items": [{"name": "Tea", "line_price": 5000}]'
    first = f'{{{line}, "subtotal": 9000, "tax": 500, "total": 5500}}'
    second = f'{{{line}, "subtotal": 5000, "tax": 600, "total": 5500}}'
    result = score_correction({"a": row(first, second)}, labels)
    assert (result["retried"], result["fixed"], result["broken"], result["still_failing"]) == (1, 1, 1, 1)
    assert score_correction({"a": row(first, "no idea")}, labels)["unreadable_retries"] == 1


def test_label_disagreements_need_passed_checks():
    label = Label(Receipt(line_items=[item("Tea", 5000)], total=6000))
    good = read(Receipt(line_items=[item("Tea", 5000)], total=5000))
    assert label_disagreements({"a": good}, {"a": label}) == [
        {"receipt_id": "a", "field": "total", "model": 5000, "label": 6000}]
    failing = read(Receipt(line_items=[item("Tea", 5000)], total=7000))
    unchecked = read(Receipt(total=5000))
    assert label_disagreements({"a": failing}, {"a": label}) == label_disagreements({"a": unchecked}, {"a": label}) == []


@pytest.fixture
def claims():
    made = ClaimSet(
        claims=[Claim(claim_id=c, employee_id="E1", receipt_id=r, image_id=r, category="meals", amount=a, submitted="2026-10-01")
                for c, r, a in (("C1", "a", 9000), ("C2", "b", 5000), ("C3", "c", 7000))],
        problems={"C1": ["amount_mismatch"], "C2": [], "C3": []}, crops={})
    decisions = {"C1": {}, "C2": {"amount_differs": "x"}, "C3": {}}
    perfect = {"C1": {"amount_differs": "x"}, "C2": {}, "C3": {}}
    return made, *({k: Decision(claim_id=k, reasons=v) for k, v in d.items()} for d in (decisions, perfect))


def test_claim_scores_and_worst_cases(claims):
    made, decisions, perfect = claims
    labels = {r: Label(Receipt(total=5000)) for r in "abc"}
    readings = {"a": read(Receipt(total=9000)), "b": read(Receipt(total=6000)), "c": read(Receipt(total=5000))}
    s = score_claims(made, decisions, perfect, readings, labels)
    assert (s["wrong_approvals"], s["wrong_approvals_from_reading_errors"]) == (1, 1)
    assert (s["honest_flagged"], s["honest_flagged_from_reading_errors"]) == (1, 1)
    assert (s["misread_totals"], s["misread_totals_flagged"]) == (2, 1)
    assert s["by_problem"]["amount_mismatch"] == {"claims": 1, "flagged": 0, "flagged_for_this_reason": 0}
    assert s["by_reason"]["amount_differs"] == {"flags": 1, "right": 0}
    assert worst_decisions(made, decisions) == ["C1", "C2"]
    assert worst_readings(readings, labels) == ["a", "b"]
