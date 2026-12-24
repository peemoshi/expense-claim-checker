import json

import pytest

from receipt_checker.checks import LineItem, Receipt
from receipt_checker.compare import NotChosen, choose, confirm_on_holdout, fully_right, sign_test
from receipt_checker.cord import Label


def item(name, price):
    return LineItem(name=name, line_price=price)


def score(right, wrong_totals=0, seconds=10.0):
    return {"fully_right": {"k": right}, "wrong_totals": wrong_totals, "seconds_per_receipt": seconds}


def test_fully_right_needs_every_amount_and_item():
    label = Label(Receipt(line_items=[item("Tea", 5000)], total=5000))
    assert fully_right(Receipt(line_items=[item("tea", 5000)], total=5000), label)
    assert not fully_right(Receipt(line_items=[item("Tea", 5000)], total=5000, subtotal=5000), label)
    assert not fully_right(Receipt(line_items=[item("Tea", 5000), item("Bun", 1)], total=5000), label)
    assert not fully_right(None, label)


def test_choice_follows_the_rule():
    a, b, c = ("v2_strict", "old"), ("v3_line_price", "none"), ("v3_line_price", "fresh")
    assert choose({a: score(50), b: score(60, 9), c: score(63, 9)}) == c  # clearly best
    assert choose({a: score(50), b: score(62, 3), c: score(63, 4)}) == b  # tied, fewer wrong totals
    assert choose({a: score(50), b: score(62, 4, 9.0), c: score(63, 4, 12.0)}) == b  # tied, faster


def test_sign_test():
    assert sign_test(0, 0) == 1.0
    assert sign_test(5, 5) == 1.0
    assert sign_test(10, 1) == pytest.approx(0.01171875)
    assert sign_test(1, 10) == sign_test(10, 1)


def test_new_receipts_are_locked_until_a_setup_is_chosen(tmp_path):
    with pytest.raises(NotChosen):
        confirm_on_holdout(tmp_path, {}, None)
    (tmp_path / "results").mkdir()
    (tmp_path / "results/choice.json").write_text(json.dumps({"prompt": "v3_line_price", "retry": "fresh"}))
    with pytest.raises(FileNotFoundError):  # unlocked, and now it looks for the results
        confirm_on_holdout(tmp_path, {}, None)
