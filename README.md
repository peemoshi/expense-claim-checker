# Expense claim checker

By Imangali Bayangaliyev

Reads receipt photos with an open vision-language model, looks for reading mistakes with arithmetic, and approves or flags employee expense claims.

The model is Qwen3-VL-4B-Instruct on a free Colab T4 GPU. The receipts are from CORD v2, a public dataset of Indonesian receipts. The claims are synthetic, with known problems planted in them. Insurance claims pose a similar problem: read a bill, check it, and decide whether a person needs to look.

## Result

I measured a first version, found its main mistake, changed the prompt, and compared both versions on 100 receipts that I hadn't used before.

| 100 new receipts | First version | Final version |
| --- | --- | --- |
| Receipts read fully right | 33 | **42** |
| Totals read correctly | 99 of 99 | 98 of 99 |
| Listed items that were right | 79.1% | **85.3%** |
| Receipts failing an arithmetic check | 30 | **19** |
| Honest claims flagged only because of reading errors | 14 | **6** |
| Claims with a problem that were flagged | 40 of 40 | 40 of 40 |
| Seconds per receipt | 22.4 | **15.5** |

- **The final version is better at details.** It read 9 more receipts fully right and lost none (sign test p = 0.004).
- **It isn't better at totals.** Those were already nearly perfect on these receipts. The final version got one wrong, and the arithmetic checks caught it.
- **Neither version approved a bad claim.** The final version sent fewer honest claims to a person: 11 instead of 19.

"Fully right" is strict: every amount and every line item has to match the label.

The [demo page](https://peemoshi.github.io/expense-claim-checker/) lets you pick a receipt and a claim, and shows the decision with its reasons.

## How it works

1. The model turns a photo into JSON: line items, subtotal, tax, service, discount, total, cash and change.
2. Five checks test whether the numbers add up. Nothing is ever corrected automatically.
3. The claim checker compares the claim with the reading, the company policy and earlier photos. It approves or flags, with reasons. A failed check also flags the claim.

The first version also asked the model to try again after a failed check. The final version doesn't, for the reasons below.

[SPEC.md](SPEC.md) explains every check and metric.

## How I improved it

**1. Find the mistake.** In round 1 the model often mixed up unit price and line price. If a receipt printed "4 burgers 60,000", it could multiply again and get 240,000. The retry didn't help either, because the model saw its old answer and usually repeated it.

**2. Change two things.** The new prompt `v3_line_price` says that a printed line price already covers the whole quantity, and that amounts which aren't printed stay empty. The new "fresh" retry starts again and names the doubtful fields without showing the old answer.

**3. Choose on validation receipts.** I fixed the rule for choosing before the run: most receipts fully right, with ties within 2 receipts going to the fewest wrong totals and then the fastest.

| 100 validation receipts | Old prompt, no retry | Old prompt, old retry | Old prompt, fresh retry | New prompt, no retry | New prompt, old retry | New prompt, fresh retry |
| --- | --- | --- | --- | --- | --- | --- |
| Fully right | 32 | 32 | 32 | **40** | 40 | 42 |
| Failing a check | 31 | 31 | 29 | 21 | 21 | 16 |
| Seconds per receipt | 13.3 | 18.2 | 18.2 | 13.0 | 15.9 | 15.8 |

The rule chose the new prompt with no retry.

**4. Confirm on new receipts.** I committed the choice, then ran both prompts once on 100 receipts from another part of CORD. Photos that repeat ones already used were left out. The table at the top shows this run, and [results/final.md](results/final.md) has it with intervals.

What this showed:

- **The price mistake was mostly fixed.** On the new receipts, the first answers multiplied a line price by the quantity on 7 receipts with the old prompt and on none with the new one. Copying it into the unit price fell from 7 receipts to 3.
- **Retrying isn't worth its time.** With the old prompt, the old retry repeated its answer word for word in 30 of 31 cases, though the remaining one did correct a wrong total. With the new prompt, the fresh retry added no fully right receipts and 4 seconds per receipt.
- **Invented subtotals weren't fixed.** The new prompt still gave a subtotal on 25 receipts whose label has none, the same as before. On 20 receipts that was the only mistake.

### Two mistakes the final version still makes

<img src="docs/images/holdout_0102.jpg" width="300" alt="Receipt with a printed total of 353,320">

**A misread digit, caught (`holdout_0102`).** The receipt prints a total of 353,320 and the model read 333,320. The other amounts add up to 353,320, so the check failed and the claim was flagged. The items also look like wine, which the policy doesn't allow, but the policy only knows a fixed list of words and missed them.

<img src="docs/images/holdout_0082.jpg" width="300" alt="Faded receipt with a service charge of 4,200 and PB1 tax of 8,056">

**Two swapped amounts, not caught (`holdout_0082`).** The model gave the service charge as tax and the tax as service charge. The sum is the same either way, so every check passed. The total was still right, so the claim decision was too.

## Round 1 in detail

The first version, run once on the CORD test split. These receipts are different from the ones above, so the numbers can't be compared directly.

<!-- results:start -->
Test split, 100 receipts, one run. Brackets show the count and the 95% Wilson interval.

**Extraction**

| Metric | First answer | With self-correction |
| --- | --- | --- |
| Total accuracy | 90.0% (90/100; 83%–94%) | 90.0% (90/100; 83%–94%) |
| All 7 amounts | 88.1% (612/695; 85%–90%) | 88.1% (612/695; 85%–90%) |
| All 7 amounts, labelled values only | 92.3% (313/339; 89%–95%) | 92.3% (313/339; 89%–95%) |
| Line-item precision | 81.6% (231/283; 77%–86%) | 81.6% (231/283; 77%–86%) |
| Line-item recall | 90.9% (231/254; 87%–94%) | 90.9% (231/254; 87%–94%) |
| Hallucination rate | 16.0% (57/356; 13%–20%) | 16.0% (57/356; 13%–20%) |
| Seconds per receipt | 13.6 | 19.1 |
| Receipts failing a check | 32 | 31 |
| Unreadable answers | 0 | 0 |
| Wrong totals caught by the checks | 40.0% (4/10; 17%–69%) | 30.0% (3/10; 11%–60%) |
| Failed receipts whose amounts were all right | 28.1% (9/32; 16%–45%) | 29.0% (9/31; 16%–47%) |

**Accuracy per amount, with self-correction**

| Amount | All receipts | Labelled values only |
| --- | --- | --- |
| Subtotal | 61.0% (61/100; 51%–70%) | 93.8% (61/65; 85%–98%) |
| Tax | 90.7% (88/97; 83%–95%) | 85.0% (34/40; 71%–93%) |
| Service charge | 92.0% (92/100; 85%–96%) | 58.3% (7/12; 32%–81%) |
| Discount | 90.0% (90/100; 83%–94%) | 100.0% (6/6; 61%–100%) |
| Total | 90.0% (90/100; 83%–94%) | 94.7% (90/95; 88%–98%) |
| Cash paid | 96.9% (95/98; 91%–99%) | 95.4% (62/65; 87%–98%) |
| Change | 96.0% (96/100; 90%–98%) | 94.6% (53/56; 85%–98%) |

**What the retry changed** (counts of amounts, unless it says receipts or retries)

|  | Count |
| --- | --- |
| Retried | 32 |
| Fixed | 0 |
| Broken | 0 |
| Wrong to other wrong | 4 |
| Still failing | 31 |
| Totals fixed | 0 |
| Totals broken | 0 |
| Unreadable retries | 0 |

**Expense claims**

|  | Result |
| --- | --- |
| Claims | 103 |
| Claims with a problem | 41 |
| Flagged | 60 |
| Precision of flags | 68.3% (41/60; 56%–79%) |
| Recall of problems | 100.0% (41/41; 91%–100%) |
| Approved automatically | 41.7% (43/103; 33%–51%) |
| Wrong approvals | 0 |
| Wrong approvals caused by reading errors | 0 |
| Honest claims flagged | 19 |
| Honest claims flagged only because of reading errors | 14 |
| Honest claims flagged even with perfect reading | 5 |
| Claims whose total was misread | 5 |
| Of those, flagged | 5 |

**Claims by problem**

| Problem | Claims | Flagged | Flagged for this reason | Flags for this reason that were right |
| --- | --- | --- | --- | --- |
| Amount mismatch | 6 | 6 | 6 | 6 of 8 |
| Typo | 6 | 6 | 6 | 6 of 8 |
| Duplicate | 4 | 4 | 4 | 8 of 8 |
| Duplicate cropped | 4 | 4 | 4 | 8 of 8 |
| Over limit | 18 | 18 | 18 | 18 of 19 |
| Non reimbursable | 9 | 9 | 9 | 9 of 9 |
<!-- results:end -->

A few notes on reading these tables:

- "Failed receipts whose amounts were all right" covers the 7 amounts only. The mistake on those receipts is often in a line item.
- "Broken" counts right values that became wrong. The retry did change 4 values that were already wrong into other wrong values.
- Both duplicate rows share one flag reason, so the last column is the same for both.
- More claims have a problem (40%) than the 30% I planned, because more test receipts break the policy than on the validation split.

### Three failures

The page `report/index.html` shows the five worst readings and the five worst claim decisions beside their photos.

#### 1. The model rebuilt the receipt instead of reading it (`test_0019`)

<img src="report/images/test_0019.jpg" width="300" alt="Faded receipt with a printed amount due of 176000">

The receipt prints 4 burgers for 60,000 in total. The model took 60,000 as the price of one, wrote 240,000 for the line, and then changed the subtotal to 340,000 and the total to 356,000 to match. The printed total is 176,000.

**Cause:** the photo is faint, and the model calculated values although the prompt forbids it. Its numbers agree with each other, so every check passed. The claim was still flagged, because the claimed 176,000 didn't match.

#### 2. Unfamiliar abbreviations (`test_0091`)

<img src="report/images/test_0091.jpg" width="300" alt="Small receipt using the abbreviations TL and CG">

This receipt uses "TL" for total and "CG" for change. The model read "TL 21,000" as a third item, the 30,000 cash as tax and the 9,000 change as a service charge. It then added them up to a total of 81,000 that isn't printed anywhere.

**Cause:** it didn't recognise the short labels and forced the numbers into the fields it knew. Again the result adds up, so the checks passed.

#### 3. The retry hid a mistake (`test_0076`)

<img src="report/images/test_0076.jpg" width="300" alt="Receipt with five printed lines and cash of 110000">

The model listed one 6,000 item too many, so its lines came to 116,000 instead of the printed 110,000. The check caught that. On the retry the model kept the extra item and changed the subtotal and total to 116,000.

**Cause:** it made the sums agree instead of looking again, although the message told it not to. The receipt then passed, so the retry removed a correct warning. This was the only receipt that went from failing to passing.

### What the errors have in common

- **Unit price and line price get mixed up.** Many receipts print a quantity and only the line price. On 8 receipts the model multiplied that price by the quantity again, and on 7 others it copied it into the unit price. This explains 14 of the 31 receipts that still fail a check.
- **Empty fields get filled.** The model gave a value for 57 of 356 unlabelled amounts. 35 of those are subtotals, and 31 of them simply repeat the total. In the three I checked by eye, no subtotal was printed.
- **Some "errors" are the label's fault.** `test_0037` clearly prints a total of 20,000 that CORD doesn't label, so a correct reading counts as wrong. Correct labels also fail the checks on 10 of the 100 test receipts.

`results/label_disagreements.csv` lists every case where the model passes the checks but disagrees with the label. Many are the model's own mistakes, so each needs checking by eye. No labels were changed.

## Limitations

- **Small sample.** With 100 receipts per run and 4 to 18 claims per problem type, the intervals are wide.
- **Zero wrong approvals looks better than it is.** Honest claims are built from the receipt's true total, so a misread total nearly always disagrees with the claim and gets flagged. Real fraud is less tidy.
- **The checks find numbers that disagree, not numbers that are wrong.** In round 1 they caught 4 of 10 wrong totals on the first answer, and 3 after the retry.
- **One model, one run per prompt.** The gain is clear on these receipts, but its size is uncertain: 42% fully right has an interval of 33% to 52%.
- **42% fully right is still low.** Reading every detail without review isn't realistic with this setup.
- **The model may have seen these receipts in training.** CORD is public, and the new receipts come from its train split. "New" means that I hadn't used them. This affects both versions.
- **Cropped duplicates are matched by image only.** The model didn't read the cropped photos. Crops were 2–4% per edge, and a new photo of the same receipt would probably be missed.
- **The policy matches words and ignores prices.** It misses items it has no word for, such as the wine above. It also flags free plastic bags: all 6 claims with a banned item in the final run had a bag priced at 0. A real policy would let those through.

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

`prepare` downloads the CORD test split (234 MB) and makes the claims. The model's answers from round 1 are already in `results/test.jsonl`, and those from round 2 in `results/validation/` and `results/holdout/`, so you don't need a GPU to repeat the evaluation:

```bash
.venv/bin/python -m receipt_checker evaluate
```

This writes the tables above, `results/evaluation.json`, the list of possible label errors, and the failure page `report/index.html`. [SPEC.md](SPEC.md) explains every check and metric.

To repeat round 2, which downloads more of CORD the first time:

```bash
.venv/bin/python -m receipt_checker compare
```

```bash
.venv/bin/python -m receipt_checker final
```

To run the model yourself, follow [RUN_COLAB.md](RUN_COLAB.md). To build the demo page in `docs/index.html`:

```bash
.venv/bin/python -m receipt_checker demo
```

## Next steps

- Handle subtotals that just repeat the total, for example by dropping them in code. That is the only mistake on 20 of the 58 receipts that aren't fully right.
- Let the policy ignore free items.
- Try a read-first prompt and one with a worked example.
- Add Gemini as a stronger comparison model.
- Try Qwen3-VL-8B in 4-bit.

## Data credit

Receipts come from [CORD v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2) by NAVER CLOVA, used under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The images in `report/` and `docs/` were made smaller, and `tests/fixtures/validation_labels.json` holds the labels of its validation split.
