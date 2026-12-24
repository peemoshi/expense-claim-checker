import pytest

from receipt_checker.numbers import parse_amount, parse_quantity


@pytest.mark.parametrize(
    "text, expected",
    [
        ("108,900", 108900),
        ("108.900", 108900),
        ("18 000", 18000),
        ("2,000,000", 2000000),
        ("1.346.000", 1346000),
        ("58000.00", 58000),
        ("1.234,50", 1235),
        ("5272.73", 5273),
        ("Rp 9,736", 9736),
        ("Rp. 39.000", 39000),
        ("Rp39.000", 39000),
        ("IDR 5.000", 5000),
        ("@28,000", 28000),
        ("@ 12.000", 12000),
        (":9,000", 9000),
        ("60.000)", 60000),
        ("+25", 25),
        ("-Rp 34,363", -34363),
        ("-9,545", -9545),
        ("45.500,-", 45500),
        ("30000", 30000),
        ("0", 0),
        ("Rp. 0", 0),
        (30000, 30000),
        ("58000.0", 58000),
    ],
)
def test_amounts(text, expected):
    assert parse_amount(text) == expected


@pytest.mark.parametrize(
    "text",
    [None, "", " ", "Discount(0%)", "12,34,5", "30.273 200", "1.234,567", "1234.567", "abc", ".", "-", True, "7e3", "10%"],
)
def test_unclear_amounts_are_none(text):
    assert parse_amount(text) is None


@pytest.mark.parametrize(
    "text, expected",
    [("1", 1), ("1X", 1), ("x1", 1), ("*2", 2), ("2 x", 2), ("1Prs", 1), ("1Gls", 1), ("1.00", 1),
     (".5", 0.5), ("1,5", 1.5), ("1.000", 1), ("4.00xITEMs", 4), (3, 3), (0.5, 0.5)],
)
def test_quantities(text, expected):
    assert parse_quantity(text) == expected


@pytest.mark.parametrize("text", [None, "", "two", "1/2", "1.234,5", True])
def test_unclear_quantities_are_none(text):
    assert parse_quantity(text) is None
