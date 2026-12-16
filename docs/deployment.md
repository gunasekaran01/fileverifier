# Deployment

Frontend on Vercel, backend on Render, database and storage on Supabase.
Only the Supabase project URL and the public anon key are used by the app.
No secret key is needed anywhere in the deployment.

## 1. Supabase (once)

1. In the SQL editor, run in order:
   - `supabase/migrations/001_schema.sql`
   - `supabase/migrations/002_rls_policies.sql`
   - `supabase/migrations/003_storage_report_policies.sql`
   - `supabase/migrations/004_grants_and_buckets.sql`
2. The last migration creates the two **private** buckets `source-documents` and `reports` and grants
   table access to signed-in users. Create the buckets by hand only if that migration cannot run.
3. Authentication settings: decide whether email confirmation is required. If it is,
   the sign-up page tells users to check their email.
4. Note the **Project URL** and the **anon / publishable key** (Project Settings → API).

## 2. Backend on Render

- Type: Web Service, root directory `backend`, Python 3.12.
- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- Environment variables:

| Name | Value |
|---|---|
| `APP_ENV` | `production` |
| `CORS_ORIGINS` | your Vercel URL, for example `https://your-app.vercel.app` |
| `SUPABASE_URL` | Project URL |
| `SUPABASE_ANON_KEY` | anon / publishable key |
| `TMP_DIR` | `/tmp/typeset` (Render's disk is not persistent; see limits below) |

Check `https://<your-render-url>/api/health` returns `"status": "ok"`.

## 3. Frontend on Vercel

- Root directory: `frontend`. Framework preset: Vite.
- Build command: `npm run build`. Output directory: `dist`.
- Environment variables:

| Name | Value |
|---|---|
| `VITE_SUPABASE_URL` | Project URL |
| `VITE_SUPABASE_ANON_KEY` | anon / publishable key |
| `VITE_API_URL` | your Render URL, for example `https://your-api.onrender.com` |

Then add the Vercel URL to Supabase → Authentication → URL configuration
(site URL and redirect URLs), so sign-in emails link back to the app.

## 4. Check it end to end

0. In the app, open **Check setup** in the Recent verifications panel. It tests the tables,
   your profile row and both storage buckets, and names the fix for anything missing.
1. Open the Vercel URL and create an account (confirm the email if required).
2. Upload a DOCX and its PDF, wait for "done", and download the report.
3. In the Supabase table editor, confirm a `verification_jobs` row, its
   `detected_errors` and a `verification_reports` row exist for your user.

## Known limits before production use

- **Job queue is in memory.** If the Render instance restarts during a run, the job is marked
  failed in the backend's job folder on the next start (`recover_interrupted_jobs`). Its database
  row stays "processing" until someone updates it, because the backend holds no secret key to
  write it on its own. Mark such rows failed in the Supabase table editor, or add a service-side
  cleanup job later.
- **Local job folders are cleaned up automatically.** Finished jobs older than
  `JOB_RETENTION_DAYS` (default 7) are deleted at startup and before each new job. Unfinished jobs are never deleted.
- **Scanned PDFs need OCR**, which is not installed on the default build
  (see `backend/requirements-ml.txt`). Scanned pages are flagged for manual review.
- **Access tokens are held in memory** for the duration of a job only, and are
  never written to disk. A job that outlives its token's expiry can still write
  its results, because the token is kept for the job, but a long run should be
  checked before relying on it.
- Run the backend test suite (`pytest` in `backend/`) before each deploy.
