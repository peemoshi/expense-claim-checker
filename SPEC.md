# Expense claim checker: specification

Status: approved on 2026-12-24, with the recommended answers in section 1.

A vision-language model reads receipt photos into JSON. Arithmetic checks look for reading mistakes, the model gets one retry, and a claim checker approves or flags each employee claim.

Numbers marked *(measured)* come from the CORD validation labels, or from the first 200 train labels where stated. I read them on 2026-12-24 with throwaway scripts outside this project. I did not open the test split, and I have not looked at any receipt images yet.

---

## 1. Decisions for you

Sections 2 to 13 assume the recommended answer to each.

| # | Question | Recommendation | Why |
|---|---|---|---|
| D1 | Some receipts print item prices with tax included, so correctly read lines add up to subtotal **plus tax**. Should check 2 accept that? | Yes | Otherwise the retry tells the model that a correct answer is wrong. Affects validation receipts 2 and 5 *(measured)*. |
| D2 | Add a fifth check: with no subtotal, tax, service or discount, line prices must add up to the total? | Yes | Your four checks never test the total on 11 of 100 receipts, and run no check at all on 6. With the fifth, those drop to 2 and 0. The cost is one more false failure, receipt 55 *(measured)*. |
| D3 | I found no alcohol in the validation labels and one beer in 200 train labels. What should "banned item" cover? | Alcohol, tobacco **and carrier bags** | I can't add beer to a real photo. Carrier bags are on 3 validation receipts, so the rule can be tested on real images. An alcohol-only rule would probably have nothing to measure. |
| D4 | Can Gemini be the final setup? | No, comparison only | The project is then about an open model you can run yourself. The test split is scored once, with the best Qwen setup. Gemini is reported on validation. |

---

## 2. Data

- Dataset: `naver-clova-ix/cord-v2`, CC BY 4.0, pinned to revision `7f0115a4b758a71d6473b8d085751692da2fef98`.
- **Validation (100):** all development, prompt comparison and choices.
- **Test (100):** scored once, at the end. Section 10 describes the lock.
- **Train:** only the worked example in V4. I also used its first 200 labels while writing this spec, to see which number formats and layouts exist.
- Receipt ID: `{split}_{row index, 4 digits}`, for example `validation_0021`.
- The images are not committed, except the few shown in the report, which are credited there.

---

## 3. JSON schema

```json
{
  "line_items": [
    {"name": "Nasi Putih", "quantity": 2, "unit_price": 7000, "line_price": 14000}
  ],
  "subtotal": 65000,
  "tax": 6500,
  "service_charge": 1950,
  "discount": null,
  "total": 73450,
  "cash_paid": 100000,
  "change": 26550
}
```

- Every field can be null except `line_items`, which is a list and may be empty.
- Money is stored as whole rupiah. Quantity is a decimal number.
- `discount` is a positive number, whatever sign is printed.
- `line_price` keeps its sign, because some receipts print a discount as a negative line.
- `cash_paid` means cash only. Card and e-wallet payments leave it null.

### 3.1 How CORD labels map to it

| CORD `gt_parse` | Schema | Rule |
|---|---|---|
| `menu` | `line_items` | One item or a list, always turned into a list |
| `menu.nm`, `cnt`, `unitprice`, `price` | `name`, `quantity`, `unit_price`, `line_price` | |
| `menu.sub` with a name and a non-zero price | an extra line item | Paid add-ons count towards the bill. Receipts 71, 84 and 91 only add up this way *(measured)* |
| `menu.sub` that is free, unpriced or unnamed | dropped | For example "Less Ice". Receipt 86 has an unnamed one that repeats its parent's price |
| `sub_total.subtotal_price`, `tax_price`, `service_price`, `discount_price` | `subtotal`, `tax`, `service_charge`, `discount` | Discount stored as positive |
| `total.total_price`, `cashprice`, `changeprice` | `total`, `cash_paid`, `change` | Change stored as positive |
| `menu.discountprice`, `num`, `vatyn`, `etc`, card, e-money and count fields | not used | Your schema has no place for them |

**Three label states:**

- *Present:* the label parses to a number.
- *Null:* CORD has no label for the field.
- *Unscorable:* a label exists but has no single clear value, such as `"Discount(0%)"` on receipt 29, or two different totals. These are left out of scoring and counted in the report. Two identical values count as one.

---

## 4. Number normaliser

| Input | Result | Rule |
|---|---|---|
| `108,900` / `108.900` / `18 000` | 108900 / 108900 / 18000 | A separator followed by exactly 3 digits marks thousands |
| `2,000,000` | 2000000 | Same, repeated |
| `58000.00` / `1.234,50` | 58000 / 1234.50, rounded to 1235 | A last group of 1 or 2 digits is decimals |
| `Rp 9,736` / `Rp. 39.000` / `@28,000` / `:9,000` / `60.000)` | the number | Currency marks and stray punctuation removed |
| `-Rp 34,363` | -34363 | Sign kept |
| `""`, `Discount(0%)`, `12,34,5` | no value | Never guessed |

- Quantities have their own function: `1X`, `x1`, `*2`, `2 x`, `1Prs`, `1.00`, `.5`. One separator is always a decimal point there, so `1.000` means 1.
- **JSON trap:** a model may write `108.900` as a bare JSON number, which Python reads as 108.9. The parser keeps the original digits as text, so this gives 108900. It has its own test.
- The same normaliser handles labels and model answers.

---

## 5. Prompts

- One file each in `prompts/`. V3 and V4 each add one thing to V2, so a difference in score has one cause.
- A prompt's hash is the SHA-256 of its text file. For V4 it also covers the example's row and image.
- All prompts use the same model settings. Gemini gets the same text, with no schema enforced, to keep the comparison fair.

### V1 basic (`v1_basic.txt`)

```text
Extract this receipt as JSON.
```

V1 names no fields, so the model invents its own keys. A fixed alias table maps common ones (`grand_total` to `total`, `items` to `line_items`). I will write it from validation outputs and freeze it before the test run. Unknown keys are ignored and counted.

### V2 strict (`v2_strict.txt`)

```text
Read this receipt photo and return one JSON object, with no other text.

Use exactly these keys:
{
  "line_items": [
    {"name": string, "quantity": number or null, "unit_price": integer or null, "line_price": integer or null}
  ],
  "subtotal": integer or null,
  "tax": integer or null,
  "service_charge": integer or null,
  "discount": integer or null,
  "total": integer or null,
  "cash_paid": integer or null,
  "change": integer or null
}

Rules:
1. Copy only what is printed. If a value is not printed or you cannot read it, use null. Never guess it and never calculate it from other numbers.
2. This is an Indonesian receipt. A dot or comma followed by three digits separates thousands: "108,900" and "108.900" both mean 108900. A final ".00" or ",00" is decimals: "58000.00" means 58000.
3. Write amounts as plain integers, without "Rp", dots or commas.
4. "line_price" is the total for that line. "unit_price" is the price of one unit, and only if it is printed separately.
5. List a paid add-on as its own line item. Leave out free options such as "Less Ice".
6. If a discount is printed as an item line, keep it as a line item with a negative line_price.
7. "discount" is a discount printed near the totals, written as a positive number.
8. "cash_paid" is cash handed over. If the customer paid by card or e-wallet, use null.
```

### V3 read-first (`v3_read_first.txt`)

This is V2 with its first line replaced by the text below. The keys and rules stay the same.

```text
Read this receipt photo in two steps.

Step 1. Write the heading TRANSCRIPT, then copy every line of text you can see, from top to bottom, one per line, exactly as printed.
Step 2. Write the heading JSON, then return one JSON object filled in only from your transcript.
```

### V4 example (`v4_example.txt`)

V2, plus one worked example shown before the real receipt: the example photo and its correct JSON.

The example is **train row 48**: four items with quantity 2, tax, service, cash and change, with dots as thousands separators. Its labels pass all the checks *(measured)*, and its JSON is the one in section 3. I will look at the photo before using it. If it is hard to read, the fallback is train row 160.

### Reading the answer

The parser takes the last complete JSON object in the answer and ignores code fences and any text before it. If there is none, or it doesn't fit the schema, the receipt is **unreadable**.

---

## 6. Extractor

### 6.1 Colab notebook

- **Model:** `Qwen/Qwen3-VL-4B-Instruct` in float16 (8.9 GB of weights). Option: `Qwen/Qwen3-VL-8B-Instruct` in 4-bit with bitsandbytes. Both are pinned to a revision.
- **Library:** the model card needs transformers 4.57.0 or later and loads the model with `Qwen3VLForConditionalGeneration` and `AutoProcessor`. I will pin `transformers==4.57.6`, the release line the card was written for.
- **Attention:** `sdpa`. The T4 doesn't support the card's suggested bfloat16 with flash attention well, so float16 needs a quick check. The notebook stops if the first receipts give empty or repeated-character output.
- **Settings:** greedy decoding, so runs repeat. The card's defaults use random sampling. Up to 3,072 new tokens. Images are capped at 2,048 image tokens (about 2.1 megapixels) to fit T4 memory. All are recorded and identical across prompts.
- **I can't run a T4 from here.** Your first run on 3 receipts is the real test of the notebook.

### 6.2 Same code in both places

You don't want this on GitHub, so the notebook can't clone it. Instead:

1. A local command builds `colab_bundle.zip`. It holds the `receipt_checker` package, `prompts/` and a manifest of file hashes. It never includes `.env` or results.
2. You upload the zip to Drive. The notebook checks the hashes and imports parsing, checks and retry text from it.

Two protections against drift:

- **Test:** build the bundle, import it in a separate process, run the same set of receipts through both copies, and require identical check results and retry messages. The test also fails if the notebook defines its own version of any of these functions.
- **On load:** the file provider runs the checks again on every stored answer and stops if the result differs from what Colab recorded.

### 6.3 Output

One file per model, prompt and split: `results/{model}/{prompt}/{split}.jsonl`. One line per receipt:

```json
{"receipt_id": "validation_0021", "split": "validation",
 "model": "Qwen/Qwen3-VL-4B-Instruct", "model_revision": "ebb281ec…", "quantization": "none",
 "prompt_version": "v2_strict", "prompt_hash": "…", "code_hash": "…", "image_sha256": "…",
 "settings": {"max_new_tokens": 3072, "max_image_tokens": 2048},
 "created_at": "2026-12-28T10:15:00Z",
 "first": {"raw_text": "…", "seconds": 0.0, "truncated": false, "checks": []},
 "retry": null}
```

- `retry` has the same shape as `first`, plus the message that was sent.
- Each line is written to Drive as soon as its receipt is done. On restart, finished receipts are skipped and a half-written last line is removed and redone.
- If the prompt, code or settings hash differs from the file's existing lines, the notebook stops instead of mixing two setups.

### 6.4 Local providers

- **File:** reads the JSONL files above.
- **Gemini:** `gemini-3.8-flash` through the `google-genai` package. Google's docs list it as stable, on the free tier and accepting images.
  - Google doesn't publish free-tier limits for this model. They appear in your AI Studio dashboard, so requests per minute and per day are config settings.
  - On a rate limit it waits as told, or backs off up to 5 times. When the daily limit is reached it stops cleanly and resumes later.
  - Every response is cached on disk, keyed by model, prompt hash, image hash, settings and message.
  - Four prompts on 100 receipts is 400 requests, plus at most 400 retries. **I will ask you before the first full run.**
  - Google uses free-tier content to improve its products. Only CORD images and the prompts are sent.
- **Mock:** fixed answers for tests.

---

## 7. Arithmetic checks

All checks allow a difference of **2 rupiah**, enough for rounded tax. A larger allowance would hide real misreadings.

| Check | Runs when | Passes when |
|---|---|---|
| C1 line | quantity, unit price and line price are present | quantity × unit price = line price |
| C2 subtotal | subtotal and every line price are present | sum of line prices = subtotal, **or** = subtotal + tax (D1) |
| C3 total | subtotal and total are present | subtotal + tax + service − discount = total, with null counted as 0 |
| C4 change | cash, total and change are present | cash − total = change |
| C5 no subtotal (D2) | total and every line price are present; subtotal, tax, service and discount are all null | sum of line prices = total |

A receipt is **passed** (at least one check ran, none failed), **failed**, **unchecked** (none could run) or **unreadable**. Nothing is ever corrected automatically.

### What the checks can't do

Correct labels don't always pass, so the checks raise some false alarms even with a perfect model:

| Version | Validation receipts whose correct labels fail |
|---|---|
| Your four checks, ignoring paid add-ons | 11 of 100 |
| Your four checks, with paid add-ons as line items | 8 of 100 |
| Adding D1 | 6 of 100 |
| Adding D1 and D2 (this spec) | 7 of 100: receipts 8, 33, 55, 61, 77, 94, 95 |

*(All measured.)* The causes are discounts printed inside a line, split payments, final rounding, one tax-included subtotal, and charges CORD files under "other". The report shows this baseline beside the model's results.

Checks also miss errors that still add up, and wrong names.

---

## 8. Self-correction

- **When:** a check failed on the first answer. Unreadable and unchecked receipts get no retry, because there is no failed check to describe.
- **How:** the same conversation continues with the image, the original prompt, the model's previous answer and this message:

```text
Some numbers in your answer do not add up:
- The line items add up to 54,000 but you read the subtotal as 59,000.

Look at the photo again and re-read these numbers. One or more may be misread, or a line may be missing or repeated. Do not change a number just to make the sums work: if the receipt really prints these values, keep them. Return the complete answer again in the same format.
```

One line per failed check:

| Check | Text |
|---|---|
| C1 | For "{name}", {quantity} x {unit price} is {result} but you read the line price as {line price}. |
| C2 | The line items add up to {sum} but you read the subtotal as {subtotal}. |
| C3 | Subtotal {a} plus tax {b} plus service {c} minus discount {d} is {result} but you read the total as {total}. (Null parts are left out.) |
| C4 | Cash {cash} minus total {total} is {result} but you read the change as {change}. |
| C5 | The line items add up to {sum} but you read the total as {total}. |

- **Never uses labels.** The function that writes the message only receives the model's answer and the check results.
- **At most one retry.** The retry answer replaces the first, even if it is worse, so the harm is measured too. If the retry is unreadable, the first answer is kept.
- Receipts that still fail stay flagged for a person.

---

## 9. Extraction evaluation

Reported for each model and prompt version, with and without self-correction. Both come from the same run, because the first answer is always stored.

| Metric | Calculation |
|---|---|
| Field accuracy | For each of the 7 amounts: exact matches ÷ scorable receipts. Null matches null. Also shown only for receipts where the label is present, because null matches are easy |
| Total accuracy | The same, for `total` |
| Line-item precision / recall | Matched items ÷ items the model returned / ÷ labelled items, over all receipts |
| Hallucination rate | Non-null answers where the label is null ÷ all null labels |
| Time per receipt | Mean seconds of model time, plus retry time when self-correction is on. Rate-limit waits are excluded |
| Unreadable and cut-off answers | Counts |

- **Matching line items:** an item matches when the line price is equal and the names are at least 70% similar (`difflib`, ignoring case and spaces). Each item is used once, best match first. Quantity and unit-price accuracy are reported on matched items.
- **Unreadable answers:** every field counts as wrong, but not as hallucinated.
- **Hallucination is an upper limit:** CORD sometimes leaves a printed value unlabelled, so a correct reading can count as one.

**Self-correction:** receipts retried, values that went from wrong to right, right to wrong, or wrong to a different wrong value, and receipts still failing.

**Error detection:** of receipts with a wrong total, the share where a check failed. Also the reverse: of receipts that failed a check, the share where every amount was right.

**Uncertainty:** with 100 receipts, a few points of difference can be chance. Accuracies come with 95% Wilson intervals, and the README won't call a prompt better when the evidence is weak.

---

## 10. Choosing the final setup, and the test lock

The choice covers Qwen model size, prompt version, and self-correction on or off. The rule is fixed now, using validation only:

1. Highest total accuracy.
2. If within 2 points: highest mean field accuracy.
3. If still within 2 points: lowest hallucination rate, then fastest.

The choice is saved to `final_setup.json` and committed. The notebook and local commands refuse the test split without that file, or with any other setup. Final scoring writes one results file and refuses to overwrite it.

If a technical fault forces a rerun, I will ask you first and say so in the README.

---

## 11. Expense claims

### 11.1 Generating claims

- Seed `20261224`. Each receipt with a labelled total gets one claim. That is 98 on validation, because receipts 29 and 49 have no labelled total *(measured)*.
- A claim has an ID, employee ID, receipt ID, amount, category and submitted date. The honest amount is the labelled total. CORD has no usable purchase date, so dates are random within one quarter.
- Category comes from item-name keywords: groceries, supplies, otherwise meals.

| Problem | How it is made | Count |
|---|---|---|
| Amount mismatch | Labelled total raised by 10–50%, rounded to 500 | 6 |
| Typo | Two neighbouring digits swapped, or one digit repeated; always changes the amount | 6 |
| Duplicate, same image | An extra, later claim for the same receipt | 4 |
| Duplicate, cropped image | The same, with 2–4% cut from each edge | 4 |
| Over the limit | Receipts whose real total is over the limit | 10 on validation *(measured)* |
| Banned item | Receipts that really contain one | 3 on validation *(measured)* |

- Policy breaches are found, not planted, because the photos are real. One validation receipt breaks both rules, so 12 receipts breach policy. Validation has 106 claims (98 plus 8 duplicates), of which 32 (30%) have a problem. The test split may differ.
- The other problems are only planted on receipts without a policy breach, so their cause is clear.
- The 4 cropped photos per split are read by the model too. The notebook makes them from a list in the bundle.

### 11.2 Policy file (`config/policy.yaml`)

```yaml
limit_per_claim: {meals: 250000, groceries: 250000, supplies: 250000}
amount_tolerance: 2
banned_items:
  alcohol: [beer, bir, bintang, heineken, wine, vodka, whisky, soju, sake]
  tobacco: [rokok, cigarette, marlboro, sampoerna]
  carrier_bags: [plastic bag, plastik, paper bag, shopping bag, kantong]
```

Whole words only, so "bir" doesn't match "birthday". Lists can grow from validation or train names, never from test.

### 11.3 Checker

The checker sees the claim, the image and the extracted data, never the labels. It flags a claim for any of these reasons and lists all that apply:

1. **Unreadable**, or no total was read.
2. **Failed checks** after the retry.
3. **Total not verified:** C3, C4 and C5 could not run.
4. **Amount differs** from the extracted total. If the two are one digit swap, insertion or change apart, the reason says "possible typo".
5. **Duplicate:** an earlier claim has the same image, a near-identical image (perceptual hash, threshold set on validation), or the same total and the same items.
6. **Over the limit**, using the larger of the claimed and extracted amounts.
7. **Banned item.**

Otherwise it approves. Only the later duplicate is flagged.

Receipts 27 and 44 have the same item and amounts *(measured)*, so rule 5 should flag one of them. It counts as a false flag, and I will list the pair for you to look at.

### 11.4 Metrics

- **Recall per problem type:** claims with that problem that were flagged ÷ claims with that problem. Also shown for flags that gave the right reason.
- **Precision per problem type:** claims flagged for that reason that truly have it ÷ claims flagged for that reason.
- **Overall** precision and recall, and the share approved automatically.
- **Wrong approvals caused by reading errors:** the checker runs a second time on label data. A claim counts if it has a problem, was approved on the model's data, and is flagged on label data. Also shown: misread totals that were flagged, and honest claims flagged because of a misreading.

Expect few wrong approvals. A misread total usually disagrees with the claimed amount, so it gets flagged. The main cost of reading errors is likely to be extra manual review. With 3 to 10 cases per type, per-type figures are shown as counts, not only percentages.

---

## 12. Possible label errors, and the report

**Label list:** cases where the model and label disagree on an amount or line price while the model's answer passes every check that ran (at least one). It is saved as CSV and shown in the report with the image, both values and an empty "your verdict" column. Labels are never changed, and scores always use the original labels.

**Report:** one static HTML page with no server and no outside resources:

- all results tables and the prompt comparison
- the self-correction and error-detection results
- the 5 worst extraction failures, ranked by wrong total first, then by number of wrong fields and items
- the 5 worst claim decisions, ranked by wrong approvals first, then wrong flags, largest amount first
- the label list, CORD credit and license

Each failure is shown beside its image.

---

## 13. Error cases

| Case | Behaviour |
|---|---|
| Answer isn't valid JSON, or was cut off | Unreadable, flagged, counted |
| Amount can't be parsed | That field is null, with a warning stored |
| Colab disconnects | Resume from the last finished receipt |
| GPU runs out of memory on a receipt | Recorded as an error, the run continues, retried on the next start |
| Same receipt twice in a results file | Stop with an error |
| Receipts missing from a results file | Evaluation refuses, unless run in a clearly marked partial mode |
| Check results differ between Colab and local | Stop with an error |
| Gemini key missing | Clear message; everything else still works |
| Gemini blocks or returns nothing | Unreadable, cached, counted |
| The same problem fails 3 times | I stop and tell you |

---

## 14. Acceptance checks

1. All tests pass on Python 3.11 with no network, no GPU and only the mock provider.
2. The normaliser handles every example in section 4 and every labelled amount in the validation split.
3. The checks on validation labels fail exactly the 7 receipts in section 7.
4. The bundle test proves Colab and local use the same check code.
5. No receipt ever has more than one retry, and the retry message can't access labels.
6. An interrupted run that resumes has the same receipts as an uninterrupted one.
7. The same seed always gives the same claims.
8. The test split can't be scored without a committed choice, or scored twice.
9. `.env` is ignored by git from the first commit, and the key never appears in logs, the cache or the bundle.
10. Every number in the README comes from a results file in this repo.

---

## 15. Build order

Each step ends with passing tests and a local commit. Nothing is pushed.

1. Project setup, schema, normaliser, label mapping
2. Checks and retry messages
3. Prompts, answer parser, mock and file providers
4. Colab bundle, notebook, `RUN_COLAB.md` → **you run 3 receipts, then the four prompts on validation**
5. Evaluation
6. Gemini provider → **you add the key and approve the full run**
7. Claims, policy, checker and their metrics
8. Label list and report
9. Choose and commit the final setup → **you run the test split once**
10. Final report and README

```text
prompts/  config/  notebooks/  results/  tests/
src/receipt_checker/
  schema.py  numbers.py  cord.py  checks.py  correction.py  parsing.py  prompts.py
  providers/  evaluation/  claims/  report/  bundle.py  cli.py
```

---

## Sources

- [CORD v2](https://huggingface.co/datasets/naver-clova-ix/cord-v2)
- [Qwen3-VL-4B-Instruct model card](https://huggingface.co/Qwen/Qwen3-VL-4B-Instruct) and [Qwen3-VL repository](https://github.com/QwenLM/Qwen3-VL)
- [Gemini models](https://aistudio.google.com/docs/models), [pricing](https://aistudio.google.com/docs/pricing) and [rate limits](https://aistudio.google.com/docs/rate-limits)
