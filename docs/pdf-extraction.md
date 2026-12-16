# PDF extraction engine (Phase 3)

Location: `backend/app/extraction/pdf/`

## Usage

```python
from app.extraction.pdf import extract_pdf

result = extract_pdf(r"C:\path\to\typeset.pdf", ocr_mode="auto")   # off | auto | force
print(result.document_info.object_counts)
open("typeset_extraction.json", "w", encoding="utf-8").write(result.to_json())
```

The file is read into memory and never written back. Its SHA-256 is checked before and after extraction.

## Coordinates

Every object with a position stores `metadata["bbox"] = {x0, y0, x1, y1}` in PDF points. The origin is top-left and page rotation is applied. The annotation step (Phase 6) must use the same convention.

## Output objects

| object_type | Meaning | Confidence |
|---|---|---|
| `page` | One per page: size, rotation, character count, scanned or OCR flags | n/a |
| `text_block` | Paragraph-like block with lines, words with positions, font and size stats | 1.0 native, OCR line score |
| `heading` | Text block clearly larger than body text, with a level from size rank | 1.0 |
| `caption` | Figure, table or equation caption, linked to its target | 1.0 |
| `formula_candidate` | Short block dominated by math fonts or math symbols | 0.5, needs manual review |
| `image` | Embedded picture with bbox and SHA-256 of its bytes | 1.0 |
| `vector_graphic` | Cluster of at least 3 drawing commands, no numeric labels | 0.7 |
| `chart_candidate` | Vector cluster with at least 2 numeric labels nearby | 0.5, needs manual review |
| `table` | Ruled or aligned table from PyMuPDF `find_tables`, with matrix | 0.9 |
| `table_cell` | Per-cell text with row, column and cell bbox | 0.9 |
| `header` / `footer` | Text in the top or bottom 8% of the page that repeats across at least half the pages | 1.0 |

Text inside a table is removed from text blocks, so table content is not counted twice. Text inside a vector region keeps `metadata["in_figure"] = true`.

## Reading order

Blocks, images, regions and tables are sorted together. Full-width items split the page into bands. Inside a band, a two-column layout is read left column first, then right. Otherwise items run top to bottom. The position in this order is stored as `metadata["reading_order"]`.

## Scanned pages and OCR

A page with fewer than 25 characters, where an image covers at least half the page, is treated as scanned.

- `ocr_mode="auto"`: OCR runs on scanned pages through PaddleOCR. If PaddleOCR is not installed, the page is flagged `needs_manual_review` with a warning.
- `ocr_mode="off"`: scanned pages are flagged, not OCR'd.
- `ocr_mode="force"`: OCR runs on every page.

PaddleOCR is in `requirements-ml.txt`, which is not installed yet. OCR has not been run or tested.

## Known limits

- Table detection uses PyMuPDF only. Tables with no ruling lines and weak alignment may be missed. A pdfplumber cross-check is planned.
- Formula detection is heuristic (math fonts, math symbols, short blocks). It produces candidates for review, not confirmed formulas. Formula OCR is not implemented.
- Chart candidates are not parsed. No data is extracted from them yet.
- The two-column layout detector is simple. Unusual layouts may get the wrong reading order.
- Ligatures are preserved (for example `ﬁ`). Normalizing them is left to the comparison step.
- Hyphenated line ends are kept and flagged (`ends_with_hyphen`). They are not removed.
- Headers and footers are only detected when they repeat across pages.
- Word-level bboxes are stored inside text-block metadata, not as separate objects.

## Tests

```powershell
cd backend
pytest tests/unit/test_pdf_geometry_text.py tests/integration/test_pdf_extraction.py -v
```

The integration test generates a PDF with PyMuPDF, containing a heading, body text, a figure with caption, a vector chart with labels, and a ruled table. It then checks the objects and confirms the source file is unchanged.
