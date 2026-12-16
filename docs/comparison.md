# Comparison engines (Phase 5)

Location: `backend/app/comparison/`

## Usage

```python
from app.extraction.docx import extract_docx
from app.extraction.pdf import extract_pdf
from app.alignment import align_documents
from app.comparison import compare_documents

docx = extract_docx(r"C:\path\to\source.docx")
pdf = extract_pdf(r"C:\path\to\typeset.pdf", ocr_mode="auto")
alignment = align_documents(docx.objects, pdf.objects)
result = compare_documents(docx.objects, pdf.objects, alignment)
print(result.summary)
```

Read-only: works on extracted objects and the alignment.

## Output

`ComparisonResult`:

- **findings**: candidate errors. Each has `category`, `error_type`, `status`, `severity`, `severity_if_confirmed`, `confidence`, `page_number`, `bbox` (PDF points), `expected`, `detected`, and the object IDs on each side.
- **object_statuses**: one per aligned pair or unmatched object, with `MATCHED`, `MISMATCH`, `MISSING`, `EXTRA` or `NEEDS_MANUAL_REVIEW`. This maps to the `comparison_results` table.
- **summary**: counts by category, severity and status.
- **warnings**: including what was not checked.

## Confidence gating

Each finding has a confidence. Findings below **0.8** are not reported as confirmed. They get status `NEEDS_MANUAL_REVIEW` and severity `needs_manual_review`, and the intended severity is kept in `severity_if_confirmed`. The threshold is `CONFIRM_THRESHOLD` in `findings.py`.

## Engines and error types

| Engine | Error types | Notes |
|---|---|---|
| text | `missing_words`, `extra_words`, `replaced_words`, `changed_number` (critical), `case_mismatch`, `punctuation_mismatch`, `spelling_difference`, `missing_paragraph`, `extra_paragraph`, `sequence_changed`, `superscript_mismatch` | Word-level diff after normalization. Superscripts are checked against the DOCX run formatting and the PDF superscript flag. |
| formula | `missing_formula`, `extra_formula`, `symbol_mismatch`, `missing_symbol`, `extra_symbol`, `bracket_mismatch`, `superscript_mismatch`, `subscript_unverified`, `equation_number_mismatch`, `equation_number_missing` | Symbol-level diff of the OMML linear text. Superscripts are checked against the OMML structure. Subscripts are routed to review. |
| table | `missing_table`, `extra_table`, `missing_row`, `extra_row`, `missing_column`, `extra_column`, `changed_cell_value`, `incorrect_header`, `incorrect_cell_order`, `missing_table_caption` | Rows matched with a sequence diff, so one missing row does not cause a cascade of cell mismatches. |
| chart | `missing_chart`, `extra_chart`, `chart_type_unverified`, `chart_label_missing`, `chart_value_mismatch`, `chart_value_unverified`, `missing_chart_caption`, `chart_caption_mismatch` | Verifiable only where labels appear as text. Chart type is always routed to review. |
| image | `missing_image`, `extra_image`, `replaced_image`, `distorted_image`, `missing_image_caption` | Hash and aspect ratio. A hash mismatch is routed to review, because converters re-encode images. |
| structure | `missing_heading`, `heading_sequence_changed`, `heading_level_changed`, `section_number_mismatch`, `section_number_missing`, `caption_numbering_error`, `header_footer_mismatch`, `missing_header_footer`, `extra_header_footer` | Heading levels come from font size, so level changes are routed to review. |

## Severity

- **critical**: changed numbers, changed numeric table cells, missing formulas, missing tables, missing charts, missing images, superscript or bracket changes, missing long paragraphs.
- **major**: replaced wording, missing or extra rows and columns, caption problems, heading and section problems, distorted images.
- **minor**: case, punctuation, spelling, header and footer differences.

## Known limits

- The PDF gives no chart data, only drawings and labels. Charts are checked by label text and, when the chart shows data labels, by value text.
- Subscripts are not flagged in the PDF text, so they are routed to review.
- Equation comparison uses the OMML linear text. Layout errors in the formula (for example a fraction drawn wrongly) are not detected.
- Image hashes differ after conversion even when the image looks the same. Hash mismatches are routed to review, not confirmed.
- Not checked yet: text overflow and clipping, object placement, merged cells in tables.
- Thresholds (0.8 confirmation, 0.9 similarity review) are starting values and need tuning on real documents in Phase 9.

## Tests

```powershell
cd backend
pytest tests/unit/test_comparison.py tests/integration/test_comparison_end_to_end.py -v
```
