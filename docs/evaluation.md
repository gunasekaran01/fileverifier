# Evaluation (Phase 9)

Measures how well the pipeline finds known errors in labelled sample documents.
Code: `backend/app/evaluation/metrics.py`. Runner: `backend/scripts/evaluate.py`.

## 1. Prepare labelled samples

### Option A: synthetic samples (no real documents needed)

From `backend/`, with the virtual environment active:

```powershell
python scripts\make_synthetic_samples.py ..\samples --count 10 --seed 1
```

This writes DOCX and PDF pairs and a `labels.json`. Errors are injected on purpose, so the
labels are exact. Every third document is clean, which measures false alarms. Synthetic
samples check that known changes are found. Use real typeset documents for final figures.

### Option B: real labelled samples

Create a folder with each DOCX, its typeset PDF, and a `labels.json`:

```
samples/
  labels.json
  paper01.docx
  paper01.pdf
  paper02.docx
  paper02.pdf
```

`labels.json`:

```json
{
  "documents": [
    {
      "name": "paper01",
      "docx": "paper01.docx",
      "pdf": "paper01.pdf",
      "errors": [
        {"page": 2, "error_type": "changed_number", "bbox": [72, 200, 300, 230]},
        {"page": 3, "error_type": "missing_paragraph"}
      ]
    },
    {"name": "paper02", "docx": "paper02.docx", "pdf": "paper02.pdf", "errors": []}
  ]
}
```

- `error_type` must match the pipeline's names (see `docs/comparison.md`), for
  example `changed_number`, `missing_paragraph`, `changed_cell_value`, `superscript_mismatch`.
- `bbox` is optional, in PDF points `[x0, y0, x1, y1]`, origin top-left. Add it when you
  want localization measured.
- Include documents with **no errors** (`"errors": []`). Those measure false alarms.

## 2. Run it

From `backend/`, with the virtual environment active:

```powershell
python scripts/evaluate.py ..\samples\labels.json --out ..\eval_results
```

The output shows overall precision, recall and F1, a per-type breakdown, and
localization. The full numbers are saved to `eval_results\evaluation.json`.
Use `--ocr auto` only if OCR is installed.

## 3. How matching works

- A prediction matches a label when the page and error type are the same.
- If the label has a bounding box, the prediction must have one that overlaps it.
- Each label and each prediction can match only once.
- A metric shows `n/a` when there is nothing to measure (for example, no predictions).

## 4. Tuning

The confirmation threshold (0.8) and the review threshold (0.9) are starting
values (see `docs/comparison.md`). After the first run, compare precision and
recall by type, then adjust thresholds and rerun. Keep the labels unchanged
between runs so results are comparable.

## Limits

- Scores are only as good as the labels. Record how each label was made.
- Small samples give unstable numbers. Aim for enough labelled errors per type
  before trusting a per-type figure.
- Errors the pipeline does not check yet (see the "Not checked" list in
  `docs/comparison.md`) will always count as missed.
