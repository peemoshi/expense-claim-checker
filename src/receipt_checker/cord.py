"""Load CORD v2 and map its labels to the project schema."""

import io
import json
from dataclasses import dataclass, field
from pathlib import Path

from .checks import LineItem, Receipt, parse_amount, parse_quantity

DATASET = "naver-clova-ix/cord-v2"
REVISION = "7f0115a4b758a71d6473b8d085751692da2fef98"
FILES = {
    "validation": "data/validation-00000-of-00001-cc3c5779fe22e8ca.parquet",
    "test": "data/test-00000-of-00001-9c204eb3f4e11791.parquet",
    "holdout": "data/train-00001-of-00004-7dbbe248962764c5.parquet",
}
# Round 2's new receipts: the first 100 rows of that train file that aren't near-copies of
# a photo in validation, test, or an earlier row. HOLDOUT_SKIPPED lists the rows left out.
HOLDOUT_SKIPPED = (21, 27, 34, 51, 83, 85)
HOLDOUT_ROWS = tuple(row for row in range(100 + len(HOLDOUT_SKIPPED)) if row not in HOLDOUT_SKIPPED)

_FIELDS = {
    "subtotal": ("sub_total", "subtotal_price"),
    "tax": ("sub_total", "tax_price"),
    "service_charge": ("sub_total", "service_price"),
    "discount": ("sub_total", "discount_price"),
    "total": ("total", "total_price"),
    "cash_paid": ("total", "cashprice"),
    "change": ("total", "changeprice"),
}
_UNSIGNED = {"discount", "change"}


@dataclass(frozen=True)
class Label:
    """A mapped label. Unscorable fields have a CORD label with no single clear value."""

    receipt: Receipt
    unscorable: frozenset[str] = field(default_factory=frozenset)


def _as_list(value: object) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _name(value: object) -> str | None:
    text = " ".join(str(part) for part in _as_list(value)).strip()
    return text or None


def _single(value: object, parse) -> tuple[int | float | None, bool]:
    """Return (number, is_clear). Repeated identical values count as one."""
    parts = _as_list(value)
    if not parts:
        return None, True
    numbers = {parse(part) for part in parts}
    if len(numbers) == 1 and None not in numbers:
        return numbers.pop(), True
    return None, False


def _line_item(entry: dict) -> LineItem:
    return LineItem(
        name=_name(entry.get("nm")),
        quantity=_single(entry.get("cnt"), parse_quantity)[0],
        unit_price=_single(entry.get("unitprice"), parse_amount)[0],
        line_price=_single(entry.get("price"), parse_amount)[0],
    )


def map_label(gt_parse: dict) -> Label:
    items: list[LineItem] = []
    for entry in _as_list(gt_parse.get("menu")):
        if not isinstance(entry, dict):
            continue
        items.append(_line_item(entry))
        for sub in _as_list(entry.get("sub")):
            if isinstance(sub, dict):
                addon = _line_item(sub)
                if addon.name and addon.line_price:  # paid add-ons only
                    items.append(addon)

    amounts: dict[str, int | None] = {}
    unscorable = set()
    for name, (group, key) in _FIELDS.items():
        section = gt_parse.get(group)
        raw = section.get(key) if isinstance(section, dict) else None
        number, is_clear = _single(raw, parse_amount)
        if not is_clear:
            unscorable.add(name)
        if number is not None and name in _UNSIGNED:
            number = abs(number)
        amounts[name] = number
    return Label(Receipt(line_items=items, **amounts), frozenset(unscorable))


def split_folder(split: str, data_dir: Path) -> Path:
    """Download a split once and unpack it to images plus one labels file."""
    folder = Path(data_dir) / "cord" / split
    if (folder / "labels.json").exists():
        return folder
    from huggingface_hub import hf_hub_download

    path = hf_hub_download(DATASET, FILES[split], repo_type="dataset", revision=REVISION)
    unpack(Path(path), split, folder)
    return folder


def unpack(parquet: Path, split: str, folder: Path) -> None:
    import pyarrow.parquet as pq

    folder.mkdir(parents=True, exist_ok=True)
    labels = {}
    row = 0
    wanted = set(HOLDOUT_ROWS) if split == "holdout" else None
    for batch in pq.ParquetFile(parquet).iter_batches(batch_size=10):
        for record in batch.to_pylist():
            if wanted is None or row in wanted:
                receipt_id = f"{split}_{row:04d}"
                (folder / f"{receipt_id}.png").write_bytes(record["image"]["bytes"])
                labels[receipt_id] = json.loads(record["ground_truth"])["gt_parse"]
            row += 1
        if wanted and row > max(wanted):
            break
    # Written last, so an interrupted unpack is started again.
    (folder / "labels.json").write_text(json.dumps(labels, ensure_ascii=False, indent=1))


def read_labels(folder: Path) -> dict[str, Label]:
    raw = json.loads((Path(folder) / "labels.json").read_text())
    return {receipt_id: map_label(gt) for receipt_id, gt in raw.items()}


def read_images(folder: Path) -> dict[str, Path]:
    return {path.stem: path for path in sorted(Path(folder).glob("*.png"))}


def crop_image(image: bytes, fractions: tuple[float, float, float, float]) -> bytes:
    """Cut a share off the left, top, right and bottom edges."""
    from PIL import Image

    picture = Image.open(io.BytesIO(image)).convert("RGB")
    width, height = picture.size
    left, top, right, bottom = fractions
    box = (
        round(width * left),
        round(height * top),
        round(width * (1 - right)),
        round(height * (1 - bottom)),
    )
    out = io.BytesIO()
    picture.crop(box).save(out, format="PNG")
    return out.getvalue()
