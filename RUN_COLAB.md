# Run the model on Google Colab

You do this once. You need a Google account and about 10 GB of free space on the Colab machine, which it has. Google Drive only stores a small text file.

## 1. Open the notebook

1. Go to <https://colab.research.google.com> and choose **File → Upload notebook**.
2. Upload `notebooks/run_vlm_colab.ipynb` from this repo.
3. Choose **Runtime → Change runtime type → T4 GPU → Save**.

## 2. Run cells 1 to 5, in order

1. **Install.** It should print `Tesla T4`. If Colab asks to restart the session, accept and run this cell again.
2. **Drive and upload.** Allow access to Google Drive. In the upload box, select both files at once:
   - `src/receipt_checker/checks.py`
   - `prompts/v2_strict.txt`
3. **Receipt code.** Nothing to do.
4. **Load the model.** Two cells. The first downloads about 9 GB.
5. **Load the receipts.** Nothing to do.

Don't edit the two files or the notebook. The repo checks that Colab used the same code.

## 3. Trial on 3 receipts

Run cell 6. It should print three lines with a time each, then an answer that looks like receipt JSON.

**If it is blank, repeats one character or shows an error, stop and send me the output.** Don't start the real run.

## 4. The real run

Run cell 7. It reads the 100 test receipts and retries those that fail a check. Each line shows roughly how many minutes are left.

- Keep the tab open. Free sessions can end if you leave them.
- **If Colab disconnects:** connect again, run cells 1 to 5, then cell 7. It skips the receipts already saved, and won't ask for the two files again.
- **If it says a receipt was skipped:** run cell 7 again when it ends.
- It is finished when it says **100 of 100 receipts saved**.

Please run it only once, and don't change anything after looking at the answers. The test receipts are the final exam.

## 5. Bring the results back

1. Run cell 8. Your browser downloads `test.jsonl`. The same file is in Google Drive under `receipt_checker`.
2. Put it in this repo as `results/test.jsonl`.
3. Tell me it's there, or run this yourself:

```bash
.venv/bin/python -m receipt_checker evaluate
```

It stops with a clear message if receipts are missing or repeated, or if Colab's checks differ from this repo's.
