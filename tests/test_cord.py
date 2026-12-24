import io

from PIL import Image

from receipt_checker.cord import crop_image, map_label


def test_single_menu_entry_becomes_a_list():
    label = map_label({
        "menu": {"nm": "Kopi", "cnt": "1X", "unitprice": "@23.000", "price": "23.000"},
        "total": {"total_price": "23.000", "cashprice": "50.000", "changeprice": "-27.000"},
    })
    item = label.receipt.line_items[0]
    assert (item.name, item.quantity, item.unit_price, item.line_price) == ("Kopi", 1, 23000, 23000)
    assert (label.receipt.total, label.receipt.cash_paid, label.receipt.change) == (23000, 50000, 27000)
    assert label.receipt.subtotal is None and label.receipt.tax is None
    assert not label.unscorable


def test_only_paid_and_named_addons_become_items():
    label = map_label({
        "menu": {"nm": "Tea", "price": "24,000", "sub": [
            {"nm": "PEARL", "price": "4,000"}, {"nm": "Less Ice"},
            {"nm": "Hot", "price": "0"}, {"price": "24,000"}]},
        "total": {"total_price": "28,000"},
    })
    assert [(i.name, i.line_price) for i in label.receipt.line_items] == [("Tea", 24000), ("PEARL", 4000)]


def test_discount_is_positive_but_line_price_keeps_its_sign():
    label = map_label({
        "menu": [{"nm": "Set", "price": "Rp 100,000"}, {"nm": "Discount BCA", "price": "-Rp 15,000"}],
        "sub_total": {"discount_price": "-9,545"},
        "total": {},
    })
    assert label.receipt.discount == 9545
    assert label.receipt.line_items[1].line_price == -15000


def test_unclear_labels_are_unscorable_and_repeats_count_once():
    label = map_label({
        "menu": [],
        "sub_total": {"discount_price": "Discount(0%)", "subtotal_price": ["20,000", "20.000"]},
        "total": {"total_price": ["55,834", "55,800"]},
    })
    assert label.unscorable == {"discount", "total"}
    assert label.receipt.subtotal == 20000


def test_crop_cuts_each_edge():
    out = io.BytesIO()
    Image.new("RGB", (100, 200)).save(out, format="PNG")
    cropped = Image.open(io.BytesIO(crop_image(out.getvalue(), (0.02, 0.03, 0.04, 0.02))))
    assert cropped.size == (94, 190)
