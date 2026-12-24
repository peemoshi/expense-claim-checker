# Run the model on Google Colab

You don't need this guide to repeat the evaluation. The model's answers are already in `results/validation/` and `results/holdout/`. Follow it only to run the model again.

There are two parts:

- **Part A** reads 100 validation receipts with both prompts. The results decide which setup to use.
- **Part B** reads 100 new receipts with both prompts, to compare the chosen setup with the first version.

**Time:** on a free T4 GPU, reading took about 70 minutes for Part A and 90 minutes for Part B. Setting up comes on top.

You need a Google account with Google Drive, and this repo installed on your computer as described in the [README](README.md#how-to-run-it).

## 1. Open the notebook

1. Go to <https://colab.research.google.com> and choose **File → Upload notebook**.
2. Upload `notebooks/run_vlm_colab.ipynb`.
3. Choose **Runtime → Change runtime type → T4 GPU → Save**.

Don't use **Run all**. Part B is locked until Part A has been scored, so the notebook would stop there.

## 2. Set up

The numbers match the headings in the notebook. Run sections 1 to 5 in order.

1. **Install.** It should print `Tesla T4`. A red warning about `datasets` is harmless. If Colab asks to restart, accept and run this section again.
2. **Drive and upload.** Allow access to Google Drive, then select these three files together. It should end with `Ready:` and all three names.
   - `src/receipt_checker/checks.py`
   - `prompts/v2_strict.txt`
   - `prompts/v3_line_price.txt`
3. **Receipt code.** Defines how one receipt is read.
4. **Load the model.** Two cells. The first downloads about 9 GB.
5. **Load the receipts.** Defines how the CORD photos are downloaded.

## 3. Trial

Run section 6. It reads 3 receipts and prints one answer, which should be JSON with items and amounts from a receipt. If it is blank or nonsense, fix that before going on.

## 4. Part A: choose a setup

1. Run section 7. It is finished when it has printed **100 of 100 receipts saved** twice, once per prompt.
2. Run section 9 to download `round2_results.zip`.
3. Unzip it, and copy the two files from its `validation` folder into `results/validation/` in this repo. They replace the published answers.
4. Score all six setups and save the choice in `results/choice.json`:

```bash
.venv/bin/python -m receipt_checker compare
```

## 5. Part B: confirm it on new receipts

1. In section 8, change `PART_A_IS_CHOSEN = False` to `True`, then run it. Wait for **100 of 100 receipts saved** twice.
2. Run section 9 again, and copy the two files from the `holdout` folder into `results/holdout/`.
3. Compare the first version with the chosen setup:

```bash
.venv/bin/python -m receipt_checker final
```

Commit the choice before you start Part B, and don't change the prompts, checks or policy after seeing its results. Otherwise it is no longer a fair test.

## If something goes wrong

- **Colab disconnects:** connect again, run sections 1 to 5, then the part you were on. Finished receipts are saved in Drive and skipped.
- **The GPU isn't available:** the free GPU has a usage limit. Try again later, and the run continues where it stopped.
- **You want a completely fresh run:** rename the folder `receipt_checker_round2` in Google Drive first. Otherwise the saved answers are used again.
