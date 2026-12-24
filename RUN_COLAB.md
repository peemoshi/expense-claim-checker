# Round 2: run the model on Google Colab

Both parts are done, and their answers are in `results/validation/` and `results/holdout/`. You only need this guide to repeat the run.

There are two parts. Part A finds the best setup. Part B tests it on 100 new receipts. You bring the results back after each part.

**Time:** round 1 took about 32 minutes for 100 receipts. Each prompt now also tries a second kind of retry, so expect roughly 40 minutes per prompt: about 80 minutes for Part A and 80 for Part B.

## 1. Open the new notebook

1. Go to <https://colab.research.google.com> and choose **File → Upload notebook**.
2. Upload the **new** `run_vlm_colab.ipynb`. The one from round 1 won't work.
3. Choose **Runtime → Change runtime type → T4 GPU → Save**.

## 2. Run cells 1 to 5, in order

1. **Install.** It should print `Tesla T4`. A red warning about `datasets` is fine. If Colab asks to restart, accept and run this cell again.
2. **Drive and upload.** Allow access to Google Drive, then select all three files at once: `checks.py`, `v2_strict.txt` and `v3_line_price.txt`. It should end with `Ready:` and all three names.
3. **Receipt code.** Nothing to do.
4. **Load the model.** Two cells. The first downloads about 9 GB.
5. **Load the receipts.** Nothing to do.

## 3. Trial

Run cell 6. It reads 3 receipts and prints one answer. If it is blank or nonsense, stop and send me the output.

## 4. Part A

1. Run cell 7. It reads 100 receipts with the old prompt, then the same 100 with the new one.
2. It is finished when it has said **100 of 100 receipts saved** twice.
3. Run cell 9 to download `round2_results.zip`, and give it to me.

**If Colab disconnects:** connect again, run cells 1 to 5, then cell 7. It skips what is already saved. The free GPU has a daily limit, so you may have to continue the next day.

## 5. Part B, only after I tell you

1. In cell 8, change `PART_A_IS_CHOSEN = False` to `True`, then run it.
2. When it has said **100 of 100 receipts saved** twice, run cell 9 again and give me the new zip.

Don't run Part B early, and don't change anything after looking at its answers. It is the final exam on receipts nobody has seen.

## For reference: the commands I run

The files go in `results/validation/` and `results/holdout/`.

```bash
.venv/bin/python -m receipt_checker compare
```

```bash
.venv/bin/python -m receipt_checker final
```
