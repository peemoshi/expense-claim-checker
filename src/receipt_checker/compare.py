"""Round 2: compare prompts and retries on validation, then confirm on new receipts."""

import json
from math import comb
from pathlib import Path

from .checks import Receipt
from .cord import Label
from .evaluation import match_items, score_claims, score_stage, share, wrong_fields
from .report import percent, table
from .results import Reading, Row, fresh_reading, load_rows, reading

PROMPTS = ("v2_strict", "v3_line_price")
RETRIES = ("none", "old", "fresh")
BASELINE = ("v2_strict", "old")  # the round 1 setup
TIE = 2  # receipts
NAMES = {"none": "no retry", "old": "old retry", "fresh": "fresh retry"}


class NotChosen(RuntimeError):
    pass


def setup_name(setup: tuple[str, str]) -> str:
    return f"{setup[0]}, {NAMES[setup[1]]}"


def read_with(row: Row, retry: str) -> Reading:
    return fresh_reading(row) if retry == "fresh" else reading(row, self_correction=retry == "old")


def fully_right(receipt: Receipt | None, label: Label) -> bool:
    """All scorable amounts right, and every line item matched with none extra."""
    if receipt is None or wrong_fields(receipt, label):
        return False
    ours, theirs = receipt.line_items, label.receipt.line_items
    return len(match_items(ours, theirs)) == len(ours) == len(theirs)


def score_setup(readings: dict[str, Reading], labels: dict[str, Label]) -> dict:
    stage = score_stage(readings, labels)
    wrong_total = [k for k, label in labels.items() if "total" in wrong_fields(readings[k].receipt, label)]
    right = sorted(k for k, label in labels.items() if fully_right(readings[k].receipt, label))
    return {
        "fully_right": share(len(right), len(labels)),
        "total_accuracy": stage["field_accuracy"]["total"],
        "all_fields": stage["all_fields"],
        "item_precision": stage["item_precision"],
        "item_recall": stage["item_recall"],
        "hallucination": stage["hallucination"],
        "failed_checks": stage["failed_checks"],
        "wrong_totals": len(wrong_total),
        "wrong_totals_not_caught": sum(not readings[k].failed for k in wrong_total),
        "seconds_per_receipt": stage["seconds_per_receipt"],
        "right_receipts": right,
    }


def choose(scores: dict[tuple[str, str], dict]) -> tuple[str, str]:
    """The rule from SPEC section 16, fixed before any result was seen."""
    best = max(score["fully_right"]["k"] for score in scores.values())
    tied = [setup for setup, score in scores.items() if score["fully_right"]["k"] >= best - TIE]
    return min(tied, key=lambda s: (scores[s]["wrong_totals"], scores[s]["seconds_per_receipt"]))


def sign_test(only_new: int, only_old: int) -> float:
    """Two-sided exact p-value for receipts that only one of the two setups got right."""
    n = only_new + only_old
    if n == 0:
        return 1.0
    tail = sum(comb(n, i) for i in range(min(only_new, only_old) + 1)) / 2**n
    return min(1.0, 2 * tail)


def load_split(root: Path, split: str, labels: dict[str, Label], prompts=PROMPTS) -> dict[str, dict[str, Row]]:
    loaded = {}
    for prompt in prompts:
        text = (root / f"prompts/{prompt}.txt").read_text(encoding="utf-8")
        loaded[prompt] = load_rows(root / f"results/{split}/{prompt}.jsonl", set(labels), text)
    return loaded


COLUMNS = [
    ("Fully right receipts", lambda s: percent(s["fully_right"])),
    ("Total accuracy", lambda s: percent(s["total_accuracy"])),
    ("Line-item precision", lambda s: percent(s["item_precision"])),
    ("Line-item recall", lambda s: percent(s["item_recall"])),
    ("Hallucination rate", lambda s: percent(s["hallucination"])),
    ("Receipts failing a check", lambda s: s["failed_checks"]),
    ("Wrong totals", lambda s: s["wrong_totals"]),
    ("Wrong totals that pass the checks", lambda s: s["wrong_totals_not_caught"]),
    ("Seconds per receipt", lambda s: f"{s['seconds_per_receipt']:.1f}"),
]


def scores_table(scores: dict[tuple[str, str], dict]) -> str:
    rows = [[name, *(show(score) for score in scores.values())] for name, show in COLUMNS]
    return table(["", *(setup_name(setup) for setup in scores)], rows)


def _save(root: Path, name: str, scores: dict, extra: dict, text: str) -> None:
    data = {"setups": {setup_name(k): v for k, v in scores.items()}, **extra}
    (root / f"results/{name}.json").write_text(json.dumps(data, indent=1) + "\n")
    (root / f"results/{name}.md").write_text(text + "\n")


def compare_on_validation(root: Path, labels: dict[str, Label]) -> tuple[str, str]:
    rows = load_split(root, "validation", labels)
    scores = {
        (prompt, retry): score_setup({k: read_with(row, retry) for k, row in rows[prompt].items()}, labels)
        for prompt in PROMPTS
        for retry in RETRIES
    }
    chosen = choose(scores)
    (root / "results/choice.json").write_text(json.dumps({"prompt": chosen[0], "retry": chosen[1]}, indent=1) + "\n")
    text = f"Validation split, {len(labels)} receipts.\n\n{scores_table(scores)}\n\nChosen: **{setup_name(chosen)}**."
    _save(root, "comparison", scores, {"chosen": setup_name(chosen)}, text)
    return chosen


def confirm_on_holdout(root: Path, labels: dict[str, Label], decide) -> dict:
    """`decide(readings)` returns (claims, decisions, decisions from label data)."""
    choice = root / "results/choice.json"
    if not choice.exists():
        raise NotChosen("The new receipts stay locked until `compare` has chosen a setup on validation.")
    saved = json.loads(choice.read_text())
    chosen = (saved["prompt"], saved["retry"])
    # The chosen prompt with the fresh retry is a second result, declared before the run (SPEC section 18).
    setups = list(dict.fromkeys([BASELINE, chosen, (chosen[0], "fresh")]))
    rows = load_split(root, "holdout", labels, tuple(dict.fromkeys(prompt for prompt, _ in setups)))
    scores, claims = {}, {}
    for setup in setups:
        readings = {k: read_with(row, setup[1]) for k, row in rows[setup[0]].items()}
        scores[setup] = score_setup(readings, labels)
        made, decisions, perfect = decide(readings)
        claims[setup] = score_claims(made, decisions, perfect, readings, labels)

    old, new = (set(scores[s]["right_receipts"]) for s in (BASELINE, chosen))
    paired = {"only_new_right": len(new - old), "only_old_right": len(old - new)}
    paired["p_value"] = sign_test(paired["only_new_right"], paired["only_old_right"])
    claim_rows = [
        ["Claims with a problem that were flagged", *(f"{c['flagged_and_bad']} of {c['with_a_problem']}" for c in claims.values())],
        ["Approved automatically", *(percent(c["approved"]) for c in claims.values())],
        ["Honest claims flagged", *(c["honest_flagged"] for c in claims.values())],
        ["Of those, only because of reading errors", *(c["honest_flagged_from_reading_errors"] for c in claims.values())],
        ["Wrong approvals", *(c["wrong_approvals"] for c in claims.values())],
    ]
    text = "\n\n".join([
        f"New receipts, {len(labels)}, one run per prompt.",
        scores_table(scores),
        f"Main comparison, {setup_name(BASELINE)} against {setup_name(chosen)}. Receipts only the new setup read fully right: {paired['only_new_right']}. "
        f"Only the old one: {paired['only_old_right']}. Sign test p = {paired['p_value']:.3f}.",
        table(["Claims", *(setup_name(s) for s in setups)], claim_rows),
    ])
    _save(root, "final", scores, {"paired": paired, "claims": {setup_name(k): v for k, v in claims.items()}}, text)
    return paired
