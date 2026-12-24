"""The notebook must give the same check results as this repo.

The notebook's own cell runs in a separate process that has only checks.py, as on Colab.
"""

import ast
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from receipt_checker import checks, cord
from receipt_checker.results import ResultsError, fresh_reading, load_rows, reading

ROOT = Path(__file__).parents[1]
NOTEBOOK = json.loads((ROOT / "notebooks/run_vlm_colab.ipynb").read_text())
ANSWERS = json.loads((ROOT / "tests/fixtures/saved_answers.json").read_text())
PROMPT = (ROOT / "prompts/v2_strict.txt").read_text(encoding="utf-8")
IDS = [f"test_{i:04d}" for i in range(5)]

DRIVER = """
import json, sys
from pathlib import Path
exec(Path("cell.py").read_text())
answers = json.loads(Path("answers.json").read_text())
stop_after = int(sys.argv[1])
calls = []
def generate(messages):
    index = messages[0]["content"][0]["image"]
    if index >= stop_after:
        raise KeyboardInterrupt
    fresh = "An earlier reading" in messages[0]["content"][1]["text"]
    kind = "old" if len(messages) == 3 else "fresh" if fresh else "first"
    if fresh:
        assert answers[index][0] not in str(messages)
    calls.append(f"{index}{kind}")
    text = answers[index][{"first": 0, "old": 1, "fresh": 2}[kind]]
    return {"raw_text": text, "seconds": 1.0, "truncated": False}
receipts = [(f"test_{i:04d}", lambda i=i: i) for i in range(5)]
setup = {"split": "test", "model": "m", "model_revision": "r", "settings": {"a": 1}}
try:
    run(receipts, "v2_strict", Path("v2_strict.txt").read_text(encoding="utf-8"), generate, setup, Path("out.jsonl"))
except KeyboardInterrupt:
    pass
print("CALLS", *calls)
"""


def cell(tag: str) -> str:
    [found] = [c for c in NOTEBOOK["cells"] if tag in c["metadata"].get("tags", [])]
    return "".join(found["source"])


@pytest.fixture
def colab(tmp_path):
    shutil.copy(ROOT / "src/receipt_checker/checks.py", tmp_path)
    shutil.copy(ROOT / "prompts/v2_strict.txt", tmp_path)
    (tmp_path / "cell.py").write_text(cell("receipt-code"))
    (tmp_path / "answers.json").write_text(json.dumps(ANSWERS))
    (tmp_path / "driver.py").write_text(DRIVER)

    def run(stop_after=5):
        done = subprocess.run([sys.executable, "driver.py", str(stop_after)], cwd=tmp_path, capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
        return done.stdout

    return tmp_path, run


def test_notebook_and_local_checks_agree_on_saved_answers(colab):
    folder, run = colab
    output = run()
    rows = [json.loads(line) for line in (folder / "out.jsonl").read_text().splitlines()]
    assert len(rows) == 5
    for row, answers in zip(rows, ANSWERS, strict=True):
        local = [c.model_dump() for c in checks.check_answer(answers[0])]
        assert row["first"]["checks"] == local
        message = checks.retry_message(checks.check_answer(answers[0]))
        assert (row["retry"] or {}).get("message") == message
        if message:
            assert row["retry"]["checks"] == [c.model_dump() for c in checks.check_answer(answers[1])]
            assert row["fresh_retry"]["message"] == checks.fresh_note(checks.check_answer(answers[0]))
            assert row["fresh_retry"]["checks"] == [c.model_dump() for c in checks.check_answer(answers[2])]
        else:
            assert row["fresh_retry"] is None
    assert [row["retry"] is not None for row in rows] == [False, True, True, False, False]
    # never more than one retry of each kind
    assert "CALLS 0first 1first 1fresh 1old 2first 2fresh 2old 3first 4first" in output


def test_the_repo_can_read_the_notebooks_file(colab):
    folder, run = colab
    run()
    rows = load_rows(folder / "out.jsonl", set(IDS), PROMPT)
    assert reading(rows["test_0001"], False).receipt.total == 59000
    assert reading(rows["test_0001"]).receipt.total == 54000
    assert reading(rows["test_0002"]).failed  # the retry was unreadable, so the first answer stays
    assert reading(rows["test_0004"]).receipt is None
    passed, failed_again = fresh_reading(rows["test_0001"]), fresh_reading(rows["test_0002"])
    assert passed.receipt.total == 54000 and passed.seconds == 2
    assert failed_again.failed and failed_again.receipt == reading(rows["test_0002"], False).receipt


def test_interrupted_run_resumes_to_the_same_result(colab):
    folder, run = colab
    run()
    whole = (folder / "out.jsonl").read_text().splitlines()
    (folder / "out.jsonl").unlink()
    run(stop_after=3)
    partial = (folder / "out.jsonl").read_bytes()
    assert partial.count(b"\n") == 3
    (folder / "out.jsonl").write_bytes(partial[:-15])  # the last line was only half written
    assert "2 already done, 3 to do" in run()

    def content(line):
        return {k: v for k, v in json.loads(line).items() if k != "created_at"}

    assert [content(x) for x in (folder / "out.jsonl").read_text().splitlines()] == [content(x) for x in whole]


def test_loading_refuses_changed_checks_gaps_and_repeats(colab):
    folder, run = colab
    run()
    path = folder / "out.jsonl"
    lines = path.read_text().splitlines()
    with pytest.raises(ResultsError, match="1 receipts missing"):
        load_rows(path, {*IDS, "test_0099"}, PROMPT)
    with pytest.raises(ResultsError, match="different prompt"):
        load_rows(path, set(IDS), PROMPT + " ")
    path.write_text("\n".join([*lines, lines[0]]))
    with pytest.raises(ResultsError, match="more than once"):
        load_rows(path, set(IDS), PROMPT)
    row = json.loads(lines[1])
    row["first"]["checks"][0]["passed"] = True
    path.write_text("\n".join([lines[0], json.dumps(row), *lines[2:]]))
    with pytest.raises(ResultsError, match="check results differ"):
        load_rows(path, set(IDS), PROMPT)


def test_notebook_has_no_check_code_of_its_own():
    ours = {n.name for n in ast.parse((ROOT / "src/receipt_checker/checks.py").read_text()).body
            if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    for c in NOTEBOOK["cells"]:
        if c["cell_type"] == "code":
            source = "".join(line for line in c["source"] if not line.startswith("%"))
            names = {n.name for n in ast.walk(ast.parse(source)) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
            assert not names & ours


def test_a_changed_fresh_message_is_refused(colab):
    folder, run = colab
    run()
    path = folder / "out.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    rows[1]["fresh_retry"]["message"] += " The subtotal was 59,000."
    path.write_text("\n".join(json.dumps(row) for row in rows))
    with pytest.raises(ResultsError, match="fresh retry message differs"):
        load_rows(path, set(IDS), PROMPT)


def test_notebook_and_repo_use_the_same_new_receipts():
    source = cell("data-code")
    tree = ast.parse(source)
    values = {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body
              if isinstance(n, ast.Assign) and n.targets[0].id in ("FILES", "HOLDOUT_SKIPPED")}
    assert values["FILES"] == cord.FILES
    assert tuple(values["HOLDOUT_SKIPPED"]) == cord.HOLDOUT_SKIPPED
    assert len(cord.HOLDOUT_ROWS) == 100
