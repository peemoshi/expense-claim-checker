# Expense claim checker: specification

Status: approved 2026-12-24, then cut in scope the same day so the project can be finished in one Colab run. The dropped parts are in section 11.

A vision-language model reads receipt photos into JSON. Arithmetic checks look for reading mistakes, the model gets one retry, and a claim checker approves or flags each employee claim.

Numbers marked *(measured)* come from CORD labels or photos, on validation unless stated.

## 1. Decisions

| # | Decision |
|---|---|
| D1 | Check 2 accepts receipts whose item prices already include tax |
| D2 | A fifth check covers receipts that print no subtotal, tax, service or discount |
| D3 | Non-reimbursable items are alcohol, tobacco and carrier bags |
| D4 | One model (Qwen3-VL-4B-Instruct) and one prompt (V2 strict) |

## 2. Data

- `naver-clova-ix/cord-v2`, CC BY 4.0, revision `7f0115a4b758a71d6473b8d085751692da2fef98`.
- **Validation (100 receipts):** building the rules, setting the image-hash threshold, and a 3-receipt trial of the notebook.
- **Test (100 receipts):** read by the model once. These are the reported results. The prompt, checks, policy and thresholds are fixed before the run and not changed after it.
- **Train:** not used for results. I looked at 200 of its labels to learn the number formats.
- Receipt ID: `{split}_{row, 4 digits}`.
- Images stay out of git, except those shown in the report.

## 3. Schema and label mapping

```json
{
  "line_items": [{"name": "Nasi Putih", "quantity": 2, "unit_price": 7000, "line_price": 14000}],
  "subtotal": 65000, "tax": 6500, "service_charge": 1950, "discount": null,
  "total": 73450, "cash_paid": 100000, "change": 26550
}
```

Amounts are whole rupiah. Any value can be null. `discount` and `change` are positive. `line_price` keeps its sign. `cash_paid` is cash only.

| CORD `gt_parse` | Schema |
|---|---|
| `menu` (one item or a list): `nm`, `cnt`, `unitprice`, `price` | `line_items`: `name`, `quantity`, `unit_price`, `line_price` |
| `menu.sub` with a name and a non-zero price | an extra line item (a paid add-on) |
| other `menu.sub` entries | dropped |
| `sub_total`: `subtotal_price`, `tax_price`, `service_price`, `discount_price` | `subtotal`, `tax`, `service_charge`, `discount` |
| `total`: `total_price`, `cashprice`, `changeprice` | `total`, `cash_paid`, `change` |

An unlabelled field is null. A field with a label but no single clear value, such as `"Discount(0%)"`, is **unscorable** and left out of scoring.

## 4. Number normaliser

- A separator followed by 3 digits marks thousands: `108,900`, `108.900`, `18 000`.
- A last group of 1 or 2 digits is decimals: `58000.00` is 58000.
- Currency marks and stray punctuation are removed: `Rp. 39.000`, `@28,000`, `:9,000`, `45.500,-`.
- Unclear text gives no value: `12,34,5`, `10%`.
- Quantities are read separately: `2 x`, `x1`, `1Prs`, `1.00`, `.5`.
- If the model writes `108.900` as a bare JSON number, the digits are kept as text so it doesn't become 108.9.

## 5. Prompt

One prompt, `prompts/v2_strict.txt`. It gives the exact keys, says missing values are null and never guessed, and explains Indonesian number formats. It was written before any model output was seen.

The parser takes the last complete JSON object in the answer. If there is none, or it doesn't fit the schema, the receipt is **unreadable**.

## 6. Colab run

- `Qwen/Qwen3-VL-4B-Instruct`, pinned revision, float16, `sdpa` attention, greedy decoding, up to 3,072 new tokens, images capped at 2,048 image tokens.
- You upload two files to Colab: `checks.py` and `v2_strict.txt`. `checks.py` holds the parser, the checks and the retry message in one file, so the notebook has no copy of its own.
- One JSON line per receipt is saved to Google Drive as soon as it is done. A restart skips finished receipts and redoes a half-written last line.
- Each line records the model, revision, prompt version, prompt hash, settings, time, both answers and both sets of check results.
- **Test:** the notebook's own receipt function runs on 5 saved answers in a separate process, and its results must equal the local ones. On loading real results, every check is run again locally and must match.

## 7. Arithmetic checks

Allowed difference: 2 rupiah.

| Check | Runs when | Passes when |
|---|---|---|
| C1 | quantity, unit price and line price are present | quantity × unit price = line price |
| C2 | subtotal and every line price are present | sum of lines = subtotal, or = subtotal + tax (D1) |
| C3 | subtotal and total are present | subtotal + tax + service − discount = total, null counts as 0 |
| C4 | cash, total and change are present | cash − total = change |
| C5 | total and every line price are present, and subtotal, tax, service and discount are all null (D2) | sum of lines = total |

A receipt is passed, failed, unchecked or unreadable. Nothing is corrected automatically.

Correct labels don't always pass: 7 of the 100 validation receipts fail (8, 33, 55, 61, 77, 94, 95) *(measured)*. The causes are discounts printed inside a line, split payments, final rounding, one tax-included subtotal, and charges CORD files under "other".

## 8. Self-correction

When a check fails, the conversation continues with the image, the prompt, the model's previous answer and this message:

```text
Some numbers in your answer do not add up:
- The line items add up to 54,000 but you read the subtotal as 59,000.

Look at the photo again and re-read these numbers. One or more may be misread, or a line may be missing or repeated. Do not change a number just to make the sums work: if the receipt really prints these values, keep them. Return the complete answer again in the same format.
```

- At most one retry per receipt. The message is built only from check results, never from labels.
- The retry answer replaces the first, even if it is worse. An unreadable retry is ignored.
- Unreadable and unchecked receipts get no retry, because no check failed.
- Receipts that still fail are flagged for a person.

## 9. Extraction evaluation (test split)

Reported with and without self-correction, from the same run. Shares come with 95% Wilson intervals.

| Metric | Calculation |
|---|---|
| Field accuracy | Exact matches ÷ scorable receipts, for each of the 7 amounts. Null matches null. Also shown for labelled values only |
| Total accuracy | The same, for `total` |
| Line-item precision and recall | Matched ÷ returned items, and matched ÷ labelled items. A match needs an equal line price and names at least 70% similar |
| Hallucination rate | Non-null answers where the label is null ÷ all null labels |
| Time per receipt | Mean model seconds, including the retry when self-correction is on |
| Self-correction | Amounts that went wrong to right, right to wrong, and wrong to another wrong value; receipts still failing |
| Error detection | Receipts with a wrong total where a check failed ÷ receipts with a wrong total. Also, failed receipts whose amounts were all right |

An unreadable answer counts as wrong for every field, but not as hallucinated. CORD sometimes leaves a printed value unlabelled, so the hallucination rate is an upper limit.

**Possible label errors:** amounts where the model and label disagree while the model's answer passes every check that ran. They are listed in a CSV for a person to judge. Labels are never changed, and scores always use the original labels.

## 10. Expense claims (test split)

**Generation.** Seed `20261224`. Each receipt with a labelled total gets one claim: claim ID, employee ID, category, amount and submitted date.

| Problem | How it is made | Count |
|---|---|---|
| Amount mismatch | Labelled total raised by 10–50%, rounded to 500, and not a one-digit change | 6 |
| Typo | Two neighbouring digits swapped, or one digit repeated | 6 |
| Duplicate, same image | A later claim for the same photo | 4 |
| Duplicate, cropped image | The same, with 2–4% cut from each edge | 4 |
| Over the limit | The receipt total or claimed amount is over the limit | found, not planted |
| Non-reimbursable item | The receipt really contains one | found, not planted |

The first four are planted on receipts that don't already breach the policy. A planted amount can still go over the limit, and then the claim has both problems. On the test split 41 of 103 claims (40%) have a problem, more than the 30% planned, because more of its receipts breach the policy than on validation *(measured)*. I left the limit and word lists as they were set on validation.

**Policy** (`config/policy.yaml`): limit of 250,000 rupiah per claim, the non-reimbursable word lists, and the image-hash threshold.

**Checker.** It sees the claim, the image and the model's reading, never the labels. It flags a claim when:

1. the receipt is unreadable or has no total
2. a check still fails after the retry
3. none of C3, C4 and C5 could run, so nothing confirms the total
4. the claimed amount differs from the total read (called a possible typo when it is one digit swap, insertion, removal or change away)
5. an earlier claim has the same or a near-identical image
6. the larger of the claimed and read amounts is over the limit
7. a non-reimbursable item is on the receipt

Otherwise it approves.

The image hash compares each photo with slightly inset copies of the other, so a crop still lines up. On validation, crops differed by at most 27 of 256 bits and different receipts by at least 50 *(measured)*, so the threshold is 38.

CORD stores some photos twice under different IDs, for example validation 16/38 and 27/44. The checker should flag the second one. These claims were not planted as duplicates, so they count as wrong flags in the metrics, and the README names them.

Cropped photos are made locally and found by image hash only. The model doesn't read them, so the other rules use the reading of the original photo.

**Metrics**, shown as counts:

- For each problem type: claims with it, how many were flagged, how many were flagged for that reason, and how many flags for that reason were right.
- Overall precision and recall, and claims approved automatically.
- Wrong approvals caused by reading errors: the checker runs again on label data. A claim counts if it has a problem, was approved on the model's reading, and is flagged on label data.
- Honest claims flagged only because of a reading error.

## 11. Dropped for now

Prompt comparison V1 to V4, Gemini as a comparison model, the 8B model, the test-split lock, and the hashed code bundle. They are listed under "Next steps" in the README.

## 12. Report

The README holds the results tables. A plain HTML page shows the 5 worst extraction failures and the 5 worst claim decisions beside their images, with CORD credit. Extraction failures are ranked by wrong total, then by number of wrong fields and items. Claim decisions are ranked by wrong approvals, then wrong flags, largest amount first.

## 13. Error cases

| Case | Behaviour |
|---|---|
| Invalid or cut-off JSON | Unreadable, flagged, counted |
| Amount can't be read | That field is null |
| Colab disconnects | Resume from the last finished receipt |
| One receipt fails on the GPU | Logged, skipped, tried again on the next start; three in a row stops the run |
| Repeated or missing receipts in the results file | Evaluation stops with an error |
| Prompt or stored checks differ from this repo's | Evaluation stops with an error |

## 14. Acceptance checks

1. Tests pass with no network and no GPU.
2. The normaliser reads every labelled amount in the validation split.
3. The checks on validation labels fail exactly the 7 receipts above.
4. Notebook and local check results are equal on 5 saved answers.
5. No receipt has more than one retry, and the retry message can't access labels.
6. An interrupted run gives the same receipts as an uninterrupted one.
7. The same seed always gives the same claims.
8. Every number in the README comes from a results file in this repo.

---

# Round 2: fix what round 1 found

Round 1 showed two causes worth fixing. The model mixes up unit price and line price, and a retry that shows the model its old answer mostly gets the same answer back.

## 15. What changes

- **Prompt `v3_line_price`:** V2 plus rules for receipts that print one price per item, for amounts that aren't printed, and for common Indonesian receipt words. The ideas came from the round 1 failures, so the round 1 test split is now development data and gives no more final results.
- **Fresh retry:** a new conversation with the photo and prompt, plus a note naming the fields that didn't agree. It shows no earlier number. It replaces the first answer only if it passes the checks. Otherwise the first answer stays and the receipt stays flagged.

## 16. Fair comparison

1. **Validation, 100 receipts.** Both prompts run once. Each failed receipt gets both kinds of retry, each starting from the same first answer. That gives six setups from two runs: two prompts, each with no retry, the old retry or the fresh retry.
2. **Choice, by a rule fixed now:** the most receipts read fully right (all scorable amounts and all line items). Setups within 2 receipts of the best count as tied. Ties go to the fewest wrong totals, then the fastest.
3. **New receipts, 100.** The round 1 setup (V2 with the old retry) and the chosen setup both run once on receipts nobody has looked at: the first 100 rows of the second CORD train file, skipping any photo that also appears in the data already used or earlier in the same file. The image hash found six such rows: 21, 27, 34, 51, 83 and 85. The code refuses to score them before the choice is saved.
4. **Result:** both setups on the same receipts, with the receipts each one alone got right and an exact sign test. Claims are generated and checked for both setups too.

If the new setup isn't better on the new receipts, the README says so.

## 17. Demo page

One static page with real receipts. The visitor picks a receipt and a claim (honest, inflated, typo, sent twice) and sees the reading, the checks and the decision. Every decision is made beforehand by the Python checker, so the page has no second copy of the rules.

## 18. Part A result, and what Part B will report

Written after Part A and before the model read the new receipts.

- The rule in section 16 chose **`v3_line_price` with no retry**. It read 40 of 100 validation receipts fully right, against 32 for the round 1 setup. It gained 8 receipts and lost none (sign test p = 0.008).
- The fresh retry read 42 fully right. That is within the 2-receipt tie, so the faster setup won.
- **Main result of Part B:** the round 1 setup against `v3_line_price` with no retry.
- **Second result:** `v3_line_price` with the fresh retry. It is reported whatever it shows, and doesn't replace the main result.
