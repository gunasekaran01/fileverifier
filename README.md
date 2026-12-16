# AI-Based Intelligent Typesetting Quality Analyzer

Verifies that a typeset PDF faithfully represents its original DOCX. It compares text, formulas, tables, charts, images and document structure, then produces a **new** annotated PDF and reports. The uploaded DOCX and PDF are never modified.

## Status

| Phase | Scope | Status |
|-------|-------|--------|
| 1 | Project skeleton, config, error schema, integrity (SHA-256), Supabase schema + RLS, FastAPI health | Code and tests pass on Windows; apply migrations 001–003 in Supabase |
| 2 | DOCX extraction engine (see `docs/docx-extraction.md`) | Code and tests pass on Windows |
| 3 | PDF extraction engine (see `docs/pdf-extraction.md`) | Code and tests pass on Windows; OCR not installed (scanned PDFs go to manual review) |
| 4 | Alignment engine (see `docs/alignment.md`) | Code and tests pass on Windows |
| 5 | Comparison engines (see `docs/comparison.md`) | Code and tests pass on Windows |
| 6 | Error classification and PDF annotation | Code and tests pass on Windows |
| 7 | Reports (Excel, CSV, summary) | Code and tests pass on Windows |
| 8 | Frontend (React + Vite + Supabase Auth) and backend API with Supabase storage, job rows and history (`app/services`, `app/api`, `app/workers`). Startup recovery and job-folder retention are in place. See `docs/deployment.md` | Code written and complete; backend tests (including `tests/unit/test_job_recovery.py`) must be run on Windows; frontend must be tested in a browser after migrations 001–003 are applied |
| 9 | Test suite and metrics (precision, recall, F1, localization). See `docs/evaluation.md` | Harness and synthetic sample generator written (`app/evaluation`, `scripts/evaluate.py`, `scripts/make_synthetic_samples.py`). Numbers need a run on Windows; real labelled pairs are still needed for final figures |

## Layout

```
typeset-qa-analyzer/
├── backend/          FastAPI app, extraction, comparison, annotation, tests
├── frontend/         React + Vite + Tailwind + shadcn/ui
├── supabase/         SQL migrations and RLS policies
└── docs/             Architecture and deployment notes
```

## Local development (Windows, no Docker)

### Backend

```powershell
cd backend
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
copy ..\.env.example .env
uvicorn app.main:app --reload --port 8000
```

Health check: http://localhost:8000/api/health

Heavy OCR and ML dependencies (PaddleOCR, PyTorch, Transformers) are in `requirements-ml.txt` and are installed in later phases.

### Frontend (later phase)

```powershell
cd frontend
npm install
npm run dev
```

### Supabase

1. Create a hosted Supabase project.
2. Run `supabase/migrations/001_schema.sql`, then `supabase/migrations/002_rls_policies.sql` in the SQL editor.
3. Create private buckets `source-documents` and `reports`.
4. Copy the project URL and the public anon key into `.env` (never commit `.env`). The API needs only `SUPABASE_URL` and `SUPABASE_ANON_KEY`; no secret keys are used or requested.

## Non-destructive guarantee

- Uploaded files are stored under `user_id/verification_id/` in a private bucket.
- The SHA-256 hash is computed at upload and re-checked after each processing stage. A mismatch aborts the job.
- Processing reads from temporary copies only.
- Outputs are written as new files (`verified_document_annotated.pdf`, reports).

## Tests

```powershell
cd backend
pytest
```

## Deployment (summary)

- Frontend: Vercel (root directory `frontend`).
- Backend: Render (Python web service, start command `uvicorn app.main:app --host 0.0.0.0 --port $PORT`).
- Database and storage: Supabase.

See `docs/deployment.md` (added in a later phase).
