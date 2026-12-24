"""Results tables for the README, and the plain HTML page of failures."""

import html
from pathlib import Path

from PIL import Image

from .checks import AMOUNT_FIELDS, Receipt, money
from .claims import PROBLEMS, RIGHT_REASON, ClaimSet, Decision
from .cord import Label
from .evaluation import wrong_fields
from .results import Reading

START, END = "<!-- results:start -->", "<!-- results:end -->"
CREDIT = (
    'Receipt images: <a href="https://huggingface.co/datasets/naver-clova-ix/cord-v2">CORD v2</a> by NAVER CLOVA, '
    '<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. Images were made smaller.'
)


def words(name: str) -> str:
    return name.replace("_", " ").capitalize()


def percent(s: dict) -> str:
    if s["share"] is None:
        return "no cases"
    return f"{s['share']:.1%} ({s['k']}/{s['n']}; {s['low']:.0%}–{s['high']:.0%})"


def table(header: list[str], rows: list[list]) -> str:
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join("| " + " | ".join(str(cell) for cell in line) + " |" for line in lines)


def tables(result: dict) -> str:
    extraction, claims = result["extraction"], result["claims"]
    a, b, c = (extraction[k] for k in ("without_correction", "with_correction", "self_correction"))
    stages = [
        ["Total accuracy", *(percent(s["field_accuracy"]["total"]) for s in (a, b))],
        ["All 7 amounts", *(percent(s["all_fields"]) for s in (a, b))],
        ["All 7 amounts, labelled values only", *(percent(s["all_fields_labelled_only"]) for s in (a, b))],
        ["Line-item precision", *(percent(s["item_precision"]) for s in (a, b))],
        ["Line-item recall", *(percent(s["item_recall"]) for s in (a, b))],
        ["Hallucination rate", *(percent(s["hallucination"]) for s in (a, b))],
        ["Seconds per receipt", *(f"{s['seconds_per_receipt']:.1f}" for s in (a, b))],
        ["Receipts failing a check", *(s["failed_checks"] for s in (a, b))],
        ["Unreadable answers", *(s["unreadable"] for s in (a, b))],
        ["Wrong totals caught by the checks", *(percent(s["wrong_totals_caught"]) for s in (a, b))],
        ["Failed receipts whose amounts were all right", *(percent(s["failed_checks_but_amounts_right"]) for s in (a, b))],
    ]
    fields = [[words(f), percent(b["field_accuracy"][f]), percent(b["field_accuracy_labelled_only"][f])] for f in AMOUNT_FIELDS]
    correction = [[words(key), value] for key, value in c.items()]
    problems = []
    for problem in PROBLEMS:
        p, r = claims["by_problem"][problem], claims["by_reason"][RIGHT_REASON[problem]]
        problems.append([words(problem), p["claims"], p["flagged"], p["flagged_for_this_reason"], f"{r['right']} of {r['flags']}"])
    overall = [
        ["Claims", claims["claims"]],
        ["Claims with a problem", claims["with_a_problem"]],
        ["Flagged", claims["flagged"]],
        ["Precision of flags", percent(claims["precision"])],
        ["Recall of problems", percent(claims["recall"])],
        ["Approved automatically", percent(claims["approved"])],
        ["Wrong approvals", claims["wrong_approvals"]],
        ["Wrong approvals caused by reading errors", claims["wrong_approvals_from_reading_errors"]],
        ["Honest claims flagged", claims["honest_flagged"]],
        ["Honest claims flagged only because of reading errors", claims["honest_flagged_from_reading_errors"]],
        ["Honest claims flagged even with perfect reading", claims["honest_flagged_with_perfect_reading"]],
        ["Claims whose total was misread", claims["misread_totals"]],
        ["Of those, flagged", claims["misread_totals_flagged"]],
    ]
    return "\n\n".join([
        f"Test split, {extraction['receipts']} receipts, one run. Brackets show the count and the 95% Wilson interval.",
        "**Extraction**", table(["Metric", "First answer", "With self-correction"], stages),
        "**Accuracy per amount, with self-correction**", table(["Amount", "All receipts", "Labelled values only"], fields),
        "**What the retry changed** (counts of amounts, unless it says receipts or retries)",
        table(["", "Count"], correction),
        "**Expense claims**", table(["", "Result"], overall),
        "**Claims by problem**",
        table(["Problem", "Claims", "Flagged", "Flagged for this reason", "Flags for this reason that were right"], problems),
    ])


def update_readme(path: Path, text: str) -> None:
    readme = path.read_text()
    before, rest = readme.split(START)
    _, after = rest.split(END)
    path.write_text(f"{before}{START}\n{text}\n{END}{after}")


# ---------------------------------------------------------------- HTML page


def _small_image(source: Path, folder: Path) -> str:
    folder.mkdir(parents=True, exist_ok=True)
    name = f"{source.stem}.jpg"
    picture = Image.open(source).convert("RGB")
    picture.thumbnail((700, 1100))
    picture.save(folder / name, quality=80)
    return f"images/{name}"


def _html_table(header: list[str], rows: list[list]) -> str:
    def cells(tag, values):
        return "<tr>" + "".join(f"<{tag}>{html.escape(str(v))}</{tag}>" for v in values) + "</tr>"

    return "<table border=1 cellpadding=4>" + cells("th", header) + "".join(cells("td", r) for r in rows) + "</table>"


def _show(value: object) -> str:
    return "–" if value is None else money(value)


def _items(receipt: Receipt | None) -> str:
    if receipt is None:
        return "unreadable"
    return "; ".join(f"{item.name or '?'} {_show(item.line_price)}" for item in receipt.line_items) or "none"


def _comparison(read: Reading, label: Label) -> str:
    wrong = wrong_fields(read.receipt, label)
    rows = [
        [words(f), _show(getattr(read.receipt, f)) if read.receipt else "unreadable",
         "unclear label" if f in label.unscorable else _show(getattr(label.receipt, f)), "WRONG" if f in wrong else ""]
        for f in AMOUNT_FIELDS
    ]
    rows.append(["Line items", _items(read.receipt), _items(label.receipt), ""])
    failed = " ".join(c.message for c in read.checks if not c.passed)
    return _html_table(["", "Model", "Label", ""], rows) + f"<p>Failed checks: {html.escape(failed or 'none')}</p>"


def write_page(
    folder: Path, worst_receipts: list[str], worst_claims: list[str], made: ClaimSet,
    decisions: dict[str, Decision], readings: dict[str, Reading], labels: dict[str, Label], images: dict[str, Path],
) -> Path:
    def beside(title: str, image_id: str, body: str) -> str:
        source = _small_image(images[image_id], folder / "images")
        return (f"<h3>{html.escape(title)}</h3><table><tr valign=top><td><img src='{source}' width=350 "
                f"alt='Receipt {image_id}'></td><td>{body}</td></tr></table>")

    parts = ["<!DOCTYPE html><html lang=en><meta charset=utf-8><title>Receipt checker failures</title>",
             "<h1>Receipt checker: worst failures on the test split</h1>", f"<p>{CREDIT}</p>",
             "<h2>Worst extraction failures</h2>"]
    parts += [beside(r, r, _comparison(readings[r], labels[r])) for r in worst_receipts] or ["<p>None.</p>"]
    parts.append("<h2>Worst claim decisions</h2>")
    claims = {claim.claim_id: claim for claim in made.claims}
    for claim_id in worst_claims:
        claim, decision = claims[claim_id], decisions[claim_id]
        truth = ", ".join(words(p) for p in made.problems[claim_id]) or "nothing, the claim is honest"
        reasons = "".join(f"<li>{words(k)}: {html.escape(v)}</li>" for k, v in decision.reasons.items())
        verdict = f"Flagged<ul>{reasons}</ul>" if decision.flagged else "Approved"
        body = f"<p>Claimed: {money(claim.amount)}<br>What is really wrong: {truth}</p><p>Decision: {verdict}</p>"
        parts.append(beside(f"{claim_id} ({claim.image_id})", claim.image_id, body + _comparison(readings[claim.receipt_id], labels[claim.receipt_id])))
    if not worst_claims:
        parts.append("<p>None.</p>")
    page = folder / "index.html"
    folder.mkdir(parents=True, exist_ok=True)
    page.write_text("\n".join(parts) + "</html>", encoding="utf-8")
    return page
