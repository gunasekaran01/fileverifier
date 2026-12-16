# DOCX extraction engine (Phase 2)

Location: `backend/app/extraction/docx/`

## Usage

```python
from app.extraction.docx import extract_docx

result = extract_docx(r"C:\path\to\paper.docx")
print(result.document_info.object_counts)
open("paper_extraction.json", "w", encoding="utf-8").write(result.to_json())
```

The source file is opened read-only. Its SHA-256 is checked before and after extraction; a change raises `SourceIntegrityError`.

## Output

`ExtractionResult` holds `document_info` and `objects`. Each object has:

| Field | Meaning |
|-------|---------|
| `object_id` | Stable ID with a type prefix, for example `P-0001`, `EQ-0003`, `TC-0012` |
| `object_type` | paragraph, heading, caption, reference, equation, table, table_cell, image, chart, shape, page_break, section_break, header, footer, footnote |
| `object_order` | Position in document order |
| `content` | Text, table matrix, equation dict (latex, linear, structure, unsupported), or chart data |
| `metadata` | Formatting runs, fields, hyperlinks, style, list label, sentences, word counts, sizes, hashes |
| `relationships` | Parent table or paragraph, linked caption, cross-references, footnote links, section membership |
| `confidence` | 1.0 for native content; lower for symbol fonts, unsupported OMML, charts without workbook, shapes |
| `page_number` | Always `null` for DOCX. Pagination comes from the PDF side during alignment. |

## What is extracted

- **Text**: paragraphs and headings (style, outline level, numbering labels), runs with bold, italic, underline, superscript and subscript, font, size, colour, highlight.
- **Structure**: sentences and word counts per paragraph, section breaks with page and margin settings, headers and footers (with `{PAGE}` markers), footnotes.
- **Captions and references**: figure, table and equation captions, linked to the nearest figure, table or equation within 3 body objects. Reference lists after a References heading, with their index numbers. Cross-references (Figure N, Table N, Eq. N) and citations `[n]`.
- **Equations**: Office Math (OMML) converted to LaTeX-style text, plain text and a structure tree. Equation numbers such as `(1)` at the end of the line. Equations inside table cells are stored as strings in the cell metadata.
- **Tables**: matrix of cell text, per-cell objects with row, column, span, vertical merge and header flags.
- **Drawings**: inline and anchored pictures (size in points, alt text, SHA-256 of the image bytes, pixel size), legacy VML pictures.
- **Charts**: type, title, axis titles, legend, series names, categories and values from the chart cache, and the first rows of the embedded workbook.
- **Tracked changes**: insertions kept, deletions excluded, both counted.

## Known limits (be aware before Phase 3)

- DOCX has no fixed pages. `rendered_pages_estimate` comes from Word's last-rendered page markers and is only a hint.
- OMML coverage is broad but not complete. Unsupported constructs are listed in `unsupported` and lower confidence, never silently dropped.
- Symbol-font characters (`w:sym`) are kept as private-use code points. Mapping them to Unicode is a later refinement.
- Bold or italic inherited from a paragraph or character style is not resolved. Only direct formatting appears in `runs`.
- Nested tables inside cells are counted but not extracted.
- Headers and footers of sections that inherit from the previous section are not duplicated. Only sections with explicit references are recorded.
- Chart data comes from the chart cache and the embedded workbook. Charts without a workbook get confidence 0.85.
- Section numbers come from list numbering or from typed prefixes such as `3.2 Methods`.

## Tests

```powershell
cd backend
pytest tests/unit/test_docx_omml.py tests/unit/test_docx_text_analysis.py tests/unit/test_docx_charts_numbering.py tests/integration/test_docx_extraction.py -v
```

The integration test builds a `.docx` with python-docx (headings, bold and superscript runs, an OMML equation with a number, a picture with a caption, a table, a References list and a header), then checks the objects that come out of it.
