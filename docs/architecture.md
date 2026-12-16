# Architecture

## Pipeline

```
Upload (DOCX, PDF)
  -> SHA-256 recorded, files stored read-only in Supabase Storage
  -> DOCX extraction engine        -> normalized JSON objects
  -> PDF extraction engine         -> objects with page + bounding box
  -> Alignment engine              -> object pairs (cross-page, order-aware)
  -> Comparison engines            -> MATCHED / MISMATCH / MISSING / EXTRA / NEEDS_MANUAL_REVIEW
       text | formula | table | chart | image | structure
  -> Classification                -> severity, confidence, threshold gating
  -> Annotation (PyMuPDF)          -> verified_document_annotated.pdf (new file)
  -> Reports                       -> Excel, CSV, summary
  -> Integrity re-check            -> both source hashes must still match
```

## Backend modules (`backend/app`)

| Package | Responsibility |
|---------|----------------|
| `core` | Settings, SHA-256 integrity, shared utilities |
| `models` | Pydantic schemas: errors, statuses, extracted objects |
| `api` | FastAPI routers (auth, upload, verification, history) |
| `extraction/docx` | python-docx, lxml, OMML, chart XML, embedded workbooks |
| `extraction/pdf` | PyMuPDF (primary), pdfplumber, PaddleOCR fallback |
| `alignment` | Cross-page sequence and content alignment |
| `comparison/*` | Independent engines per content type |
| `classification` | Severity, confidence thresholds, manual-review routing |
| `annotation` | PyMuPDF markup on a copy of the PDF |
| `reporting` | Excel, CSV, summary generation |
| `services` | Supabase storage and database access |
| `workers` | Background job runner for long verifications |

## Decision rules

- Every comparison returns one of MATCHED, MISMATCH, MISSING, EXTRA, NEEDS_MANUAL_REVIEW.
- Low-confidence OCR or formula recognition goes to NEEDS_MANUAL_REVIEW, never to a confirmed error.
- The system never invents expected content. Missing means not found in the PDF, not guessed.

## Non-destructive rules

- The DOCX and PDF are read only, from temporary copies.
- Storage policies grant no UPDATE or DELETE on `source-documents`.
- Annotated output is always a new file.
