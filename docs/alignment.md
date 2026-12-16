# Alignment engine (Phase 4)

Location: `backend/app/alignment/`

## Usage

```python
from app.extraction.docx import extract_docx
from app.extraction.pdf import extract_pdf
from app.alignment import align_documents

docx = extract_docx(r"C:\path\to\source.docx")
pdf = extract_pdf(r"C:\path\to\typeset.pdf", ocr_mode="auto")
result = align_documents(docx.objects, pdf.objects)
print(result.summary)
```

Read-only. It works on extracted objects only.

## Output

`AlignmentResult`:

| Field | Meaning |
|---|---|
| `pairs` | DOCX object(s) matched to PDF object(s), with `method`, `similarity`, `pdf_pages`, `order_moved`, `needs_review` |
| `unmatched` | DOCX objects with no PDF counterpart (candidate missing content), and PDF objects with no DOCX counterpart (candidate extra content) |
| `docx_page_map` | Estimated PDF page for every DOCX object. Taken from its match, or from the previous match when it is unmatched. |
| `summary` | Counts: aligned, moved, merged, unmatched, heading inversions, median similarity |
| `warnings` | Human-readable findings for the dashboard |

`method` values:

- `sequence`: matched in document order.
- `moved`: matched out of order (content moved).
- `merged`: one DOCX paragraph spans several PDF blocks, possibly across pages.
- `image_hash`: identical image bytes.
- `image_geometry`: a figure matched by order and aspect ratio only. It is flagged for review, so a replaced image is still lined up with its original.
- `header_footer`: repeated page furniture, paired separately from the body.

## How it matches

1. **Normalize.** NFKC (ligatures), soft hyphens, typographic quotes and dashes, line-break hyphens, and a leading list or section label are all removed for comparison only. Case and punctuation are kept, because differences there can be real errors.
2. **Ordered match.** A weighted longest-common-subsequence over the two unit lists, restricted to a diagonal band. Pairs must be compatible kinds (for example paragraph with text block, table with table). Matches never cross, so document order is preserved.
3. **Moved match.** Unmatched text units are paired across the whole document, best score first. These are flagged `moved`.
4. **Fragment extension.** A matched paragraph is extended into neighbouring PDF blocks, including blocks on the next page, when that raises the similarity.
5. **Fragment merge.** Unmatched DOCX paragraphs are tried against chains of unmatched PDF blocks.
6. **Header and footer.** Paired on their own, so page furniture does not distort the body alignment.

Thresholds: ordered match 0.6, moved and merged 0.85, header and footer 0.8, review below 0.9. These are set in `engine.py`, and they need tuning against real papers in Phase 9.

## Figures

- Images are compared by hash first, then aspect ratio.
- Charts are compared by caption text when both sides have one, otherwise they get a neutral score of 0.6 and are matched by order and flagged for review.
- In-figure text labels (`in_figure`) are excluded from text alignment. They belong to the figure.

## Known limits

- Similarity is a character-level ratio (rapidfuzz). It does not model word-level changes. Word-level and formula-level comparison happen in Phase 5.
- Heading order is measured by counting inversions, but only among matched headings. An unmatched heading is not counted.
- Page estimates for unmatched DOCX objects are inherited from the previous match. They are estimates, not positions.
- Hyphenated compounds split across a line break (for example `state-` / `of`) normalize to `stateof`. The ratio stays high, but the joined form is not an exact match.
- The band width is a heuristic. A paragraph that moves far from its expected position is found by the moved pass, not the band.

## Tests

```powershell
cd backend
pytest tests/unit/test_alignment.py tests/integration/test_alignment_end_to_end.py -v
```
