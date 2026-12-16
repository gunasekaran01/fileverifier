# Typesetting Quality Analyzer

An AI-assisted tool that verifies a typeset PDF against its original DOCX. It compares text, formulas, tables, charts, images, and document structure, then produces a new annotated PDF and reports.

The uploaded DOCX and PDF are never modified. Every output is written as a new file, and file hashes are checked before and after each job.

## Features

- **Text comparison**: word-level diff after normalization, with case, punctuation, and digits all counted. Changed numbers are classed as critical.
- **Formula comparison**: symbol-level diff of Office Math (OMML) text, with superscript checks.
- **Table comparison**: row-aware matching, so one missing row does not cause a cascade of cell mismatches.
- **Chart, image, and structure checks**: chart labels and values where they appear as text, image hashes and aspect ratios, heading levels, section numbers, and captions.
- **Order-aware alignment**: matches content across pages, detects moved paragraphs, and handles paragraphs split across blocks.
- **Confidence gating**: findings below the confirmation threshold are routed to manual review, never reported as confirmed errors.
- **Annotated PDF**: solid red boxes for confirmed issues, dashed boxes for issues needing review, and a green tick on clean pages.
- **Reports**: Excel, CSV, and summary outputs.
- **Accounts and history**: Supabase sign-in, row-level security, and a per-user verification history.

## Architecture

```
Upload (DOCX, PDF)
  -> SHA-256 recorded, files stored in Supabase Storage (private bucket)
  -> DOCX extraction          -> normalized objects
  -> PDF extraction           -> objects with page and bounding box
  -> Alignment                -> object pairs (order-aware)
  -> Comparison engines       -> MATCHED / MISMATCH / MISSING / EXTRA / NEEDS_MANUAL_REVIEW
  -> Classification           -> severity, confidence, review routing
  -> Annotation (PyMuPDF)     -> annotated PDF (new file)
  -> Reports                  -> Excel, CSV, summary
  -> Integrity re-check       -> source hashes must still match
```

| Layer | Location | Responsibility |
|---|---|---|
| Extraction (DOCX) | `backend/app/extraction/docx` | python-docx, lxml, OMML, chart XML, embedded workbooks |
| Extraction (PDF) | `backend/app/extraction/pdf` | PyMuPDF, pdfplumber, optional PaddleOCR |
| Alignment | `backend/app/alignment` | Cross-page sequence and content matching |
| Comparison | `backend/app/comparison` | Text, formula, table, chart, image, and structure engines |
| Classification | `backend/app/classification` | Severity and confirmation thresholds |
| Annotation | `backend/app/annotation` | Markup on a copy of the PDF |
| Reporting | `backend/app/reporting` | Excel, CSV, and summary output |
| Services and jobs | `backend/app/services`, `backend/app/workers` | Supabase access, background jobs |
| API | `backend/app/api` | FastAPI routes and authentication |
| Frontend | `frontend/` | React, Vite, Tailwind, Supabase Auth |
| Database | `supabase/migrations/` | Schema, row-level security, storage policies |

More detail is in `docs/`: [architecture](docs/architecture.md), [DOCX extraction](docs/docx-extraction.md), [PDF extraction](docs/pdf-extraction.md), [alignment](docs/alignment.md), [comparison](docs/comparison.md), [evaluation](docs/evaluation.md), and [deployment](docs/deployment.md).

## Tech stack

- **Backend**: Python, FastAPI, Pydantic, PyMuPDF, python-docx, lxml, rapidfuzz, openpyxl
- **Frontend**: React, Vite, Tailwind CSS, shadcn/ui, Supabase JavaScript client
- **Platform**: Supabase (database, authentication, storage), Render (backend), Vercel (frontend)

## Getting started

### Prerequisites

- Python 3.11 or 3.12 (3.11 is recommended for the optional ML packages)
- Node.js 18 or later
- A Supabase project

### 1. Set up Supabase

1. Create a Supabase project.
2. In the SQL editor, run these migrations in order:
   - `supabase/migrations/001_schema.sql`
   - `supabase/migrations/002_rls_policies.sql`
   - `supabase/migrations/003_storage_report_policies.sql`
   - `supabase/migrations/004_grants_and_buckets.sql`
3. The last migration creates two private buckets, `source-documents` and `reports`. Create them manually only if that migration fails.
4. Copy the project URL and the anon (public) key from **Project Settings → API**. The app does not use or need any secret key.

### 2. Run the backend

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
copy ..\.env.example .env
uvicorn app.main:app --reload --port 8000
```

Edit `backend/.env` and set `SUPABASE_URL` and `SUPABASE_ANON_KEY`. Then check the health endpoint at http://localhost:8000/api/health.

Optional OCR and ML packages, for scanned PDFs, are listed in `backend/requirements-ml.txt`:

```powershell
pip install -r requirements-ml.txt
```

Without them, scanned pages are flagged for manual review.

### 3. Run the frontend

```powershell
cd frontend
npm install
copy .env.example .env.local
npm run dev
```

Set `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY`, and `VITE_API_URL` in `frontend/.env.local`. For local development, `VITE_API_URL` is `http://localhost:8000`.

## Configuration

Only public values are used. Never commit `.env` files or add a service-role key.

| Variable | Where | Purpose |
|---|---|---|
| `SUPABASE_URL` | backend | Supabase project URL |
| `SUPABASE_ANON_KEY` | backend | Public anon key |
| `CORS_ORIGINS` | backend | Comma-separated list of allowed frontend origins |
| `APP_ENV` | backend | `development` or `production` |
| `TMP_DIR` | backend | Folder for temporary job files |
| `JOB_RETENTION_DAYS` | backend | Days to keep finished job folders (default 7) |
| `VITE_SUPABASE_URL` | frontend | Supabase project URL |
| `VITE_SUPABASE_ANON_KEY` | frontend | Public anon key |
| `VITE_API_URL` | frontend | Backend base URL |

## Testing

```powershell
cd backend
pytest
```

The suite covers extraction, alignment, comparison, classification, annotation, reporting, storage, authentication, and the API. Individual test files can be run directly, for example `pytest tests/unit/test_comparison.py -v`.

## Evaluation

The evaluation harness measures precision, recall, F1, and localization against labelled documents.

```powershell
cd backend
python scripts\make_synthetic_samples.py ..\samples --count 10 --seed 1
python scripts/evaluate.py ..\samples\labels.json --out ..\eval_results
```

Synthetic samples check that known changes are found. For final figures, use real labelled typeset documents. See [docs/evaluation.md](docs/evaluation.md).

## Deployment

- **Frontend**: Vercel, with the root directory set to `frontend`.
- **Backend**: Render, as a Python web service with the start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
- **Database and storage**: Supabase.

Set `CORS_ORIGINS` on the backend to the Vercel URL, and add that URL to Supabase's **Site URL** and **Redirect URLs**. Full steps are in [docs/deployment.md](docs/deployment.md).

## Project status

| Phase | Scope | Status |
|---|---|---|
| 1 | Project skeleton, configuration, integrity checks, Supabase schema, health endpoint | Complete |
| 2 | DOCX extraction | Complete |
| 3 | PDF extraction | Complete. OCR not installed or tested |
| 4 | Alignment | Complete |
| 5 | Comparison engines | Complete |
| 6 | Error classification and PDF annotation | Complete |
| 7 | Reports (Excel, CSV, summary) | Complete |
| 8 | Frontend and backend API with storage, job tracking, and history | Code complete. Frontend needs browser testing after migrations are applied |
| 9 | Test suite and metrics | Harness complete. Final figures need labelled real documents |

## Known limitations

- Scanned PDFs need OCR, which is optional and not yet tested. Scanned pages are otherwise flagged for manual review.
- Charts are checked by their text labels only. Chart type is always routed to review.
- Subscripts are not flagged in PDF text, so they go to review. Layout errors inside formulas are not detected.
- Text overflow, clipping, object placement, and merged table cells are not checked yet.
- Verification jobs run in memory. If the backend restarts during a job, that job is marked failed.
- Confidence thresholds are starting values and need tuning on real documents.

## Non-destructive guarantees

- Source files are stored read-only, and storage policies grant no update or delete permissions on the source bucket.
- Processing works on temporary copies only.
- The source hash is checked at upload, after each stage, and at the end of the job.
- Annotated and report files are always written as new files, and existing outputs are never overwritten.

## Repository layout

```
fileverifier/
├── backend/        FastAPI app, extraction, comparison, annotation, tests
├── frontend/       React and Vite application
├── supabase/       SQL migrations and row-level security policies
├── docs/           Architecture and component documentation
├── .env.example    Environment variable template
└── README.md
```
