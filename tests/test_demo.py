import json
from pathlib import Path

from test_claims import POLICY, photo

from receipt_checker.checks import LineItem, Receipt, run_checks
from receipt_checker.cord import Label
from receipt_checker.demo import demo_data, write_demo
from receipt_checker.results import Reading


def test_demo_shows_the_checkers_own_decisions(tmp_path):
    source = tmp_path / "r1.png"
    source.write_bytes(photo(1))
    receipt = Receipt(line_items=[LineItem(name="</script>Tea", line_price=52000)], total=52000)
    data = demo_data([("r1", "Clean")], {"r1": Reading(receipt, run_checks(receipt))}, {"r1": Label(receipt)},
                     {"r1": source}, POLICY, tmp_path / "docs")
    found = {s["key"]: [r["title"] for r in s["reasons"]] for s in data[0]["scenarios"]}
    assert found["honest"] == [] and found["twice"] == ["Duplicate"]
    assert found["inflated"] == ["Amount differs"] and "Possible typo" in found["typo"]
    page = write_demo(tmp_path / "docs", data)
    text = page.read_text()
    assert text.count("</script>") == 1
    embedded = text.split("const DATA = ")[1].split(";\nlet receipt")[0]
    assert json.loads(embedded.replace("<\\/", "</")) == json.loads(json.dumps(data))
    assert (Path(page).parent / data[0]["image"]).exists()
