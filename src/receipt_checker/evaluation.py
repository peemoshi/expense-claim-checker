"""Score the readings and the claim decisions against the labels."""

from difflib import SequenceMatcher
from math import sqrt

from .checks import AMOUNT_FIELDS, LineItem, Receipt
from .claims import PROBLEMS, RIGHT_REASON, ClaimSet, Decision
from .cord import Label
from .results import Reading, Row, reading

NAME_SIMILARITY = 0.7


def share(k: int, n: int) -> dict:
    """k out of n with a 95% Wilson interval."""
    if n == 0:
        return {"k": 0, "n": 0, "share": None, "low": None, "high": None}
    z = 1.959964
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return {"k": k, "n": n, "share": p, "low": max(0.0, centre - half), "high": min(1.0, centre + half)}


# ---------------------------------------------------------------- extraction


def _plain(name: str | None) -> str:
    return "".join((name or "").lower().split())


def match_items(answer: list[LineItem], label: list[LineItem]) -> list[tuple[int, int]]:
    """Pair items with the same line price and similar names, best match first."""
    options = []
    for i, a in enumerate(answer):
        for j, b in enumerate(label):
            if a.line_price is not None and a.line_price == b.line_price:
                similarity = SequenceMatcher(None, _plain(a.name), _plain(b.name)).ratio()
                if similarity >= NAME_SIMILARITY:
                    options.append((-similarity, i, j))
    pairs, used_a, used_b = [], set(), set()
    for _, i, j in sorted(options):
        if i not in used_a and j not in used_b:
            pairs.append((i, j))
            used_a.add(i)
            used_b.add(j)
    return pairs


def wrong_fields(receipt: Receipt | None, label: Label) -> set[str]:
    """Scorable amounts that differ from the label. An unreadable answer is wrong everywhere."""
    return {
        field
        for field in AMOUNT_FIELDS
        if field not in label.unscorable
        and (receipt is None or getattr(receipt, field) != getattr(label.receipt, field))
    }


def score_stage(readings: dict[str, Reading], labels: dict[str, Label]) -> dict:
    fields = {f: [0, 0, 0, 0] for f in AMOUNT_FIELDS}  # right, scorable, right when labelled, labelled
    invented = empty = matched = returned = labelled = 0
    failed = failed_but_right = wrong_total = wrong_total_caught = unreadable = unchecked = 0
    for receipt_id, label in labels.items():
        read = readings[receipt_id]
        wrong = wrong_fields(read.receipt, label)
        for field in AMOUNT_FIELDS:
            if field in label.unscorable:
                continue
            right = field not in wrong
            is_labelled = getattr(label.receipt, field) is not None
            fields[field][0] += right
            fields[field][1] += 1
            fields[field][2] += right and is_labelled
            fields[field][3] += is_labelled
            if not is_labelled:
                empty += 1
                invented += read.receipt is not None and getattr(read.receipt, field) is not None
        items = read.receipt.line_items if read.receipt else []
        matched += len(match_items(items, label.receipt.line_items))
        returned += len(items)
        labelled += len(label.receipt.line_items)

        unreadable += read.receipt is None
        unchecked += read.receipt is not None and not read.checks
        failed += read.failed
        failed_but_right += read.failed and not wrong
        if "total" in wrong:
            wrong_total += 1
            wrong_total_caught += read.failed
    return {
        "field_accuracy": {f: share(v[0], v[1]) for f, v in fields.items()},
        "field_accuracy_labelled_only": {f: share(v[2], v[3]) for f, v in fields.items()},
        "all_fields": share(sum(v[0] for v in fields.values()), sum(v[1] for v in fields.values())),
        "all_fields_labelled_only": share(sum(v[2] for v in fields.values()), sum(v[3] for v in fields.values())),
        "item_precision": share(matched, returned),
        "item_recall": share(matched, labelled),
        "hallucination": share(invented, empty),
        "seconds_per_receipt": sum(readings[r].seconds for r in labels) / len(labels),
        "unreadable": unreadable,
        "unchecked": unchecked,
        "failed_checks": failed,
        "failed_checks_but_amounts_right": share(failed_but_right, failed),
        "wrong_totals_caught": share(wrong_total_caught, wrong_total),
    }


def score_correction(rows: dict[str, Row], labels: dict[str, Label]) -> dict:
    result = {"retried": 0, "fixed": 0, "broken": 0, "wrong_to_other_wrong": 0, "still_failing": 0,
              "totals_fixed": 0, "totals_broken": 0, "unreadable_retries": 0}
    for receipt_id, row in rows.items():
        if row.retry is None:
            continue
        before, after, label = reading(row, False), reading(row, True), labels[receipt_id]
        wrong_before, wrong_after = wrong_fields(before.receipt, label), wrong_fields(after.receipt, label)
        result["retried"] += 1
        result["fixed"] += len(wrong_before - wrong_after)
        result["broken"] += len(wrong_after - wrong_before)
        result["wrong_to_other_wrong"] += sum(
            getattr(before.receipt, f) != getattr(after.receipt, f) for f in wrong_before & wrong_after
        )
        result["totals_fixed"] += "total" in wrong_before - wrong_after
        result["totals_broken"] += "total" in wrong_after - wrong_before
        result["still_failing"] += after.failed
        result["unreadable_retries"] += after.checks is before.checks
    return result


def score_extraction(rows: dict[str, Row], labels: dict[str, Label]) -> dict:
    return {
        "receipts": len(labels),
        "without_correction": score_stage({k: reading(r, False) for k, r in rows.items()}, labels),
        "with_correction": score_stage({k: reading(r, True) for k, r in rows.items()}, labels),
        "self_correction": score_correction(rows, labels),
    }


def label_disagreements(readings: dict[str, Reading], labels: dict[str, Label]) -> list[dict]:
    """Where the model passes every check but the label says something else. For a person to judge."""
    found = []
    for receipt_id, label in labels.items():
        read = readings[receipt_id]
        if read.receipt is None or not read.checks or read.failed:
            continue
        for field in AMOUNT_FIELDS:
            if field in wrong_fields(read.receipt, label):
                found.append({"receipt_id": receipt_id, "field": field,
                              "model": getattr(read.receipt, field), "label": getattr(label.receipt, field)})
        model = [item.line_price for item in read.receipt.line_items]
        truth = [item.line_price for item in label.receipt.line_items]
        if sorted(model, key=str) != sorted(truth, key=str):
            found.append({"receipt_id": receipt_id, "field": "line_prices", "model": model, "label": truth})
    return found


# ---------------------------------------------------------------- claims


def score_claims(
    made: ClaimSet,
    decisions: dict[str, Decision],
    perfect: dict[str, Decision],
    readings: dict[str, Reading],
    labels: dict[str, Label],
) -> dict:
    """`perfect` holds the decisions made from label data, that is, with no reading errors."""
    bad = {claim_id for claim_id, problems in made.problems.items() if problems}
    flagged = {claim_id for claim_id, d in decisions.items() if d.flagged}
    flagged_on_labels = {claim_id for claim_id, d in perfect.items() if d.flagged}
    by_problem = {}
    for problem in PROBLEMS:
        reason = RIGHT_REASON[problem]
        having = {c for c, problems in made.problems.items() if problem in problems}
        by_problem[problem] = {
            "claims": len(having),
            "flagged": len(having & flagged),
            "flagged_for_this_reason": sum(reason in decisions[c].reasons for c in having),
        }
    by_reason = {}
    for reason in dict.fromkeys(RIGHT_REASON.values()):
        flags = {c for c, d in decisions.items() if reason in d.reasons}
        explained = {p for p, r in RIGHT_REASON.items() if r == reason}
        by_reason[reason] = {"flags": len(flags), "right": sum(bool(explained & set(made.problems[c])) for c in flags)}

    misread = {
        c.claim_id for c in made.claims if "total" in wrong_fields(readings[c.receipt_id].receipt, labels[c.receipt_id])
    }
    return {
        "claims": len(made.claims),
        "with_a_problem": len(bad),
        "flagged": len(flagged),
        "flagged_and_bad": len(flagged & bad),
        "precision": share(len(flagged & bad), len(flagged)),
        "recall": share(len(flagged & bad), len(bad)),
        "approved": share(len(decisions) - len(flagged), len(decisions)),
        "by_problem": by_problem,
        "by_reason": by_reason,
        "wrong_approvals": len(bad - flagged),
        "wrong_approvals_from_reading_errors": len((bad & flagged_on_labels) - flagged),
        "honest_flagged": len(flagged - bad),
        "honest_flagged_from_reading_errors": len(flagged - bad - flagged_on_labels),
        "honest_flagged_with_perfect_reading": len(flagged_on_labels - bad),
        "misread_totals": len(misread),
        "misread_totals_flagged": len(misread & flagged),
    }


# ---------------------------------------------------------------- worst cases


def worst_readings(readings: dict[str, Reading], labels: dict[str, Label], count: int = 5) -> list[str]:
    """Wrong total first, then the most wrong amounts and items."""

    def badness(receipt_id: str) -> tuple:
        label, read = labels[receipt_id], readings[receipt_id]
        wrong = wrong_fields(read.receipt, label)
        items = read.receipt.line_items if read.receipt else []
        matched = len(match_items(items, label.receipt.line_items))
        wrong_items = len(items) + len(label.receipt.line_items) - 2 * matched
        return "total" in wrong, len(wrong) + wrong_items

    ranked = sorted(labels, key=lambda r: (*[-int(x) for x in badness(r)], r))
    return [r for r in ranked if badness(r) > (False, 0)][:count]


def worst_decisions(made: ClaimSet, decisions: dict[str, Decision], count: int = 5) -> list[str]:
    """Wrong approvals first, then wrong flags, largest amount first."""
    wrong = [c for c in made.claims if bool(made.problems[c.claim_id]) != decisions[c.claim_id].flagged]
    wrong.sort(key=lambda c: (decisions[c.claim_id].flagged, -c.amount))
    return [c.claim_id for c in wrong[:count]]
