# Expense claim checker

Reads receipt photos with an open vision-language model, finds reading mistakes with arithmetic, and approves or flags employee expense claims.

**Status: the model has not been run yet, so there are no results.** The code around it is built and tested.

## Results

<!-- results:start -->
No results yet.
<!-- results:end -->

## How to run it

You need Python 3.11 or newer. The model runs on a free Colab GPU and everything else runs on a laptop.

```bash
python3.11 -m venv .venv
```

```bash
.venv/bin/pip install -e ".[dev]"
```

```bash
.venv/bin/pytest
```

```bash
.venv/bin/python -m receipt_checker prepare
```

`prepare` downloads the CORD test split (234 MB) and makes the claims. Next, follow [RUN_COLAB.md](RUN_COLAB.md) to get `results/test.jsonl`, then:

```bash
.venv/bin/python -m receipt_checker evaluate
```

This writes the tables above, `results/evaluation.json`, the list of possible label errors, and the failure page `report/index.html`. [SPEC.md](SPEC.md) explains every check and metric.

## Next steps

- Compare four prompts: basic, strict, read-first and one with a worked example.
- Add Gemini as a stronger comparison model.
- Try Qwen3-VL-8B in 4-bit.
- Lock the test split in code, so it can't be scored before a setup is chosen.
- Ship the Colab code as a bundle with file hashes instead of two uploaded files.

## Data credit

Receipts come from [CORD v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2) by NAVER CLOVA, used under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The images in `report/` were made smaller, and `tests/fixtures/validation_labels.json` holds the labels of its validation split.
