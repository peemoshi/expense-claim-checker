import inspect
import json
from pathlib import Path

import pytest

from receipt_checker.checks import LineItem, Receipt, fresh_note, parse_answer, retry_message, run_checks
from receipt_checker.cord import map_label

LABELS = json.loads((Path(__file__).parent / "fixtures/validation_labels.json").read_text())


def receipt(prices=(), **amounts):
    return Receipt(line_items=[LineItem(name="A", line_price=p) for p in prices], **amounts)


def outcome(r):
    return {c.check: c.passed for c in run_checks(r)}


def test_line_check():
    r = Receipt(line_items=[LineItem(name="Tea", quantity=2, unit_price=7000, line_price=15000)])
    [result] = run_checks(r)
    assert not result.passed
    assert result.message == 'For "Tea", 2 x 7,000 is 14,000 but you read the line price as 15,000.'


def test_subtotal_check_and_tax_included_layout():
    assert outcome(receipt([54000], subtotal=59000)) == {"C2": False}
    assert outcome(receipt([20000], subtotal=18181, tax=1818)) == {"C2": True}
    assert outcome(receipt([21000], subtotal=18181, tax=1818)) == {"C2": False}


def test_total_check_counts_missing_parts_as_zero():
    assert outcome(receipt(subtotal=65000, tax=6500, service_charge=1950, total=73450)) == {"C3": True}
    assert outcome(receipt(subtotal=65000, discount=5000, total=60000)) == {"C3": True}
    assert outcome(receipt(subtotal=65000, total=73450)) == {"C3": False}


def test_change_check():
    assert outcome(receipt(total=45500, cash_paid=50000, change=4500)) == {"C4": True}
    assert outcome(receipt(total=45500, cash_paid=50000, change=5400)) == {"C4": False}


def test_total_check_without_subtotal_only_runs_with_no_breakdown():
    assert outcome(receipt([20000, 5000], total=25000)) == {"C5": True}
    assert outcome(receipt([20000, 5000], total=52000)) == {"C5": False}
    assert outcome(receipt([20000], tax=2000, total=22000)) == {}


def test_tolerance_is_two_rupiah():
    assert outcome(receipt(subtotal=100, total=102)) == {"C3": True}
    assert outcome(receipt(subtotal=100, total=103)) == {"C3": False}


def test_missing_values_mean_the_check_does_not_run():
    assert outcome(receipt([20000, None], subtotal=20000)) == {}
    assert outcome(receipt(subtotal=20000)) == {}


def test_retry_message_uses_plain_words():
    message = retry_message(run_checks(receipt([54000], subtotal=59000)))
    assert "- The line items add up to 54,000 but you read the subtotal as 59,000." in message
    assert retry_message(run_checks(receipt([5], total=5))) is None


def test_retry_message_can_only_see_check_results():
    assert list(inspect.signature(retry_message).parameters) == ["results"]


def test_correct_labels_fail_exactly_the_receipts_in_the_spec():
    failed, not_run = [], []
    for receipt_id, gt in LABELS.items():
        r = map_label(gt).receipt
        results = run_checks(r)
        number = int(receipt_id.split("_")[1])
        if not results:
            not_run.append(number)
        elif not all(c.passed for c in results):
            failed.append(number)
    assert failed == [8, 33, 55, 61, 77, 94, 95]
    assert not_run == []


def test_every_validation_amount_is_mapped_or_marked_unscorable():
    unscorable = {k: set(map_label(gt).unscorable) for k, gt in LABELS.items()}
    assert {k: v for k, v in unscorable.items() if v} == {"validation_0029": {"discount"}}


@pytest.mark.parametrize("key", ["cnt", "unitprice", "price"])
def test_every_validation_line_number_is_read(key):
    for gt in LABELS.values():
        menu = gt["menu"] if isinstance(gt["menu"], list) else [gt["menu"]]
        for entry in menu:
            if key in entry:
                item = map_label({"menu": entry}).receipt.line_items[0]
                field = {"cnt": "quantity", "unitprice": "unit_price", "price": "line_price"}[key]
                assert getattr(item, field) is not None, entry


def test_answer_parser():
    assert parse_answer('```json\n{"total": 5000}\n```').total == 5000
    assert parse_answer('{"total": 1} then {"total": 2}').total == 2
    assert parse_answer('{"total": 108.900}').total == 108900  # not 108.9
    assert parse_answer('{"total": "about 5"}').total is None
    assert parse_answer('{"discount": "-500", "change": -20}').discount == 500


@pytest.mark.parametrize("text", [
    "", "Sorry, I cannot read this.", '{"weather": "sunny"}', '{"line_items": "none", "total": 5}',
    '{"line_items": [{"name": "Tea", "line_price": 5000}, {"name": "Cof',  # cut off
])
def test_unreadable_answers(text):
    assert parse_answer(text) is None


def test_fresh_note_names_the_fields_but_shows_no_earlier_number():
    bad = Receipt(line_items=[LineItem(name="Tea", quantity=2, unit_price=7000, line_price=15000)], subtotal=59000)
    note = fresh_note(run_checks(bad))
    assert "- the line prices and the subtotal" in note and "- the quantity, unit price and line price" in note
    assert not any(char.isdigit() for char in note) and "Tea" not in note
    assert fresh_note(run_checks(receipt([5], total=5))) is None
    assert list(inspect.signature(fresh_note).parameters) == ["results"]
