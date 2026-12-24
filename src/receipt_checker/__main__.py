"""Commands: `prepare` before the Colab run, `evaluate` after it."""

import argparse
import csv
import json
from pathlib import Path

from . import cord, evaluation, report
from .checks import run_checks
from .claims import ClaimSet, check_claims, load_policy, make_claims
from .images import photo_hashes
from .results import Reading, load_rows, reading

ROOT = Path(__file__).parents[2]


def prepare(root: Path, split: str = "test") -> None:
    """Get the split, make the claims and cut the cropped photos."""
    folder = cord.split_folder(split, root / "data")
    made = make_claims(cord.read_labels(folder), load_policy(root / "config/policy.yaml"))
    images = cord.read_images(folder)
    crops = root / "data/crops"
    crops.mkdir(parents=True, exist_ok=True)
    for image_id, fractions in made.crops.items():
        source = images[image_id.removesuffix("_crop")]
        (crops / f"{image_id}.png").write_bytes(cord.crop_image(source.read_bytes(), fractions))
    path = root / "results/claims.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(made.model_dump_json(indent=1) + "\n")
    print(f"{len(made.claims)} claims written to {path}")


def evaluate(root: Path, split: str = "test") -> dict:
    folder = cord.split_folder(split, root / "data")
    labels = cord.read_labels(folder)
    images = cord.read_images(folder) | cord.read_images(root / "data/crops")
    policy = load_policy(root / "config/policy.yaml")
    made = ClaimSet.model_validate_json((root / "results/claims.json").read_text())
    if made != make_claims(labels, policy):
        raise SystemExit("results/claims.json doesn't match the current policy or labels. Run `prepare` again.")

    rows = load_rows(root / f"results/{split}.jsonl", set(labels), (root / "prompts/v2_strict.txt").read_text(encoding="utf-8"))
    readings = {receipt_id: reading(row) for receipt_id, row in rows.items()}
    perfect = {k: Reading(v.receipt, run_checks(v.receipt)) for k, v in labels.items()}
    hashes = {claim.image_id: photo_hashes(images[claim.image_id].read_bytes()) for claim in made.claims}
    decisions = check_claims(made.claims, readings, hashes, policy)
    perfect_decisions = check_claims(made.claims, perfect, hashes, policy)

    any_row = next(iter(rows.values()))
    result = {
        "run": any_row.model_dump(include={"split", "model", "model_revision", "prompt_version", "prompt_hash", "settings"}),
        "extraction": evaluation.score_extraction(rows, labels),
        "claims": evaluation.score_claims(made, decisions, perfect_decisions, readings, labels),
    }
    out = root / "results"
    (out / "evaluation.json").write_text(json.dumps(result, indent=1) + "\n")
    (out / "decisions.json").write_text(json.dumps({k: d.reasons for k, d in decisions.items()}, indent=1, ensure_ascii=False) + "\n")
    with (out / "label_disagreements.csv").open("w", newline="") as file:
        writer = csv.DictWriter(file, ["receipt_id", "field", "model", "label", "your_verdict"], restval="")
        writer.writeheader()
        writer.writerows(evaluation.label_disagreements(readings, labels))

    report.update_readme(root / "README.md", report.tables(result))
    page = report.write_page(
        root / "report", evaluation.worst_readings(readings, labels), evaluation.worst_decisions(made, decisions),
        made, decisions, readings, labels, images,
    )
    print(f"Wrote results/evaluation.json, results/label_disagreements.csv, README.md tables and {page}")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(prog="receipt_checker", description=__doc__)
    parser.add_argument("command", choices=["prepare", "evaluate"])
    {"prepare": prepare, "evaluate": evaluate}[parser.parse_args().command](ROOT)


if __name__ == "__main__":
    main()
