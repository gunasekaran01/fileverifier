"""Background verification jobs.

Each job has its own folder: <tmp_dir>/jobs/<job_id>/ with the uploaded
source.docx and typeset.pdf, a job.json status file and an output/ folder.

When Supabase is configured, the job row, its outputs, the report paths and the
detected errors are also saved there, through the user's own access token.
That token is held in memory for the job only and is never written to disk.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.core.integrity import SourceIntegrityError
from app.extraction.docx import DocxExtractionError
from app.extraction.pdf import PdfExtractionError
from app.pipeline.run import VerificationRun, run_verification
from app.services.supabase_store import StorageError, SupabaseStore

log = logging.getLogger(__name__)

DOCX_NAME = "source.docx"
PDF_NAME = "typeset.pdf"
OUT_DIR = "output"
STATUS_FILE = "job.json"
CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".csv": "text/csv",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".md": "text/markdown",
}
_JOB_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="verify")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def is_valid_job_id(job_id: str) -> bool:
    return bool(_JOB_ID.fullmatch(job_id))


def job_dir(job_id: str) -> Path:
    if not is_valid_job_id(job_id):
        raise ValueError("Invalid job id")
    return get_settings().tmp_dir / "jobs" / job_id


def _write_status(folder: Path, status: dict[str, Any]) -> None:
    tmp = folder / (STATUS_FILE + ".tmp")
    tmp.write_text(json.dumps(status, indent=2), encoding="utf-8")
    os.replace(tmp, folder / STATUS_FILE)  # atomic on Windows and POSIX


def _update(folder: Path, **fields: Any) -> None:
    status = json.loads((folder / STATUS_FILE).read_text(encoding="utf-8"))
    status.update(fields)
    _write_status(folder, status)


def create_job(owner: str) -> tuple[str, Path]:
    job_id = str(uuid.uuid4())
    folder = job_dir(job_id)
    folder.mkdir(parents=True)
    _write_status(
        folder,
        {
            "job_id": job_id,
            "owner": owner,
            "status": "queued",
            "stage": None,
            "created_at": _now(),
            "started_at": None,
            "finished_at": None,
            "error": None,
            "outputs": {},
            "result": None,
        },
    )
    return job_id, folder


def read_status(job_id: str) -> dict | None:
    path = job_dir(job_id) / STATUS_FILE
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


INTERRUPTED_MESSAGE = "The server restarted before this verification finished. Please upload the files again."
_UNFINISHED = {"queued", "running"}
_FINISHED = {"done", "failed"}


def _jobs_root() -> Path:
    return get_settings().tmp_dir / "jobs"


def _job_folders() -> list[Path]:
    root = _jobs_root()
    if not root.is_dir():
        return []
    return [p for p in root.iterdir() if p.is_dir() and is_valid_job_id(p.name)]


def _safe_status(folder: Path) -> dict | None:
    try:
        return read_status(folder.name)
    except (OSError, ValueError):
        log.warning("Skipping unreadable job status in %s", folder)
        return None


def recover_interrupted_jobs() -> int:
    """Mark jobs that a previous server process left queued or running as failed.

    Jobs run in memory, so a restart loses them. Call this once at startup, before
    any new job is queued. Returns how many jobs were marked.
    """
    recovered = 0
    for folder in _job_folders():
        status = _safe_status(folder)
        if status and status.get("status") in _UNFINISHED:
            _update(folder, status="failed", finished_at=_now(), error=INTERRUPTED_MESSAGE)
            recovered += 1
    if recovered:
        log.warning("Marked %d interrupted verification(s) as failed", recovered)
    return recovered


def cleanup_old_jobs(max_age_days: int) -> int:
    """Delete job folders that finished more than max_age_days ago.

    Folders for unfinished jobs are never removed. Returns how many were removed.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
    removed = 0
    for folder in _job_folders():
        status = _safe_status(folder)
        if not status or status.get("status") not in _FINISHED:
            continue
        try:
            finished = datetime.fromisoformat(status.get("finished_at") or "")
        except ValueError:
            continue
        if finished < cutoff:
            shutil.rmtree(folder, ignore_errors=True)
            removed += 1
    return removed


def enqueue(job_id: str, access_token: str | None = None) -> None:
    # Old finished jobs are removed here too, so the temp folder stays bounded on a long-running server.
    cleanup_old_jobs(get_settings().job_retention_days)
    _executor.submit(execute_job, job_id, access_token)


def open_store(access_token: str | None) -> SupabaseStore | None:
    settings = get_settings()
    if not access_token or not settings.supabase_url or not settings.supabase_anon_key:
        return None
    return SupabaseStore(settings.supabase_url, settings.supabase_anon_key, access_token)


def _error_row(verification_id: str, error: dict[str, Any]) -> dict[str, Any]:
    return {
        "verification_id": verification_id,
        "error_id": error["error_id"],
        "category": error["category"],
        "error_type": error["error_type"],
        "severity": error["severity"],
        "page_number": error["page_number"],
        "object_id": error.get("object_id"),
        "expected_content": error.get("expected_content"),
        "detected_content": error.get("detected_content"),
        "coordinates": error.get("coordinates"),
        "confidence": error["confidence"],
        "description": error["description"],
        "review_status": error.get("review_status", "open"),
    }


def persist_results(
    store: SupabaseStore,
    job_id: str,
    owner: str,
    run: VerificationRun,
    folder: Path,
) -> None:
    """Upload outputs and save their paths, the errors and the final job status."""
    settings = get_settings()
    bucket = settings.supabase_report_bucket
    base = f"{owner}/{job_id}"

    stored: dict[str, str] = {}
    for key, name in run.outputs.items():
        path = f"{base}/{name}"
        content_type = CONTENT_TYPES.get(Path(name).suffix.lower(), "application/octet-stream")
        store.upload_path(bucket, path, folder / OUT_DIR / name, content_type)
        stored[key] = f"{bucket}/{path}"

    store.insert_rows(
        "verification_reports",
        [
            {
                "verification_id": job_id,
                "report_path": stored.get("summary_md"),
                "annotated_pdf_path": stored.get("annotated_pdf"),
                "csv_report_path": stored.get("errors_csv"),
                "excel_report_path": stored.get("report_xlsx"),
            }
        ],
    )
    store.insert_rows("detected_errors", [_error_row(job_id, e) for e in run.errors])
    store.update_job(
        job_id,
        {
            "status": "completed",
            "output_pdf_path": stored.get("annotated_pdf"),
            "total_errors": run.error_count,
            "total_warnings": len(run.warnings),
            "error_message": None,
            "completed_at": _now(),
        },
    )


def _mark_failed(folder: Path, job_id: str, store: SupabaseStore | None, message: str) -> None:
    _update(folder, status="failed", finished_at=_now(), error=message)
    if store is not None:
        try:
            store.update_job(job_id, {"status": "failed", "error_message": message, "completed_at": _now()})
        except Exception:
            log.exception("Could not record the failure of job %s in Supabase", job_id)


def execute_job(job_id: str, access_token: str | None = None) -> None:
    folder = job_dir(job_id)
    owner = (read_status(job_id) or {}).get("owner", "")
    store = open_store(access_token)
    try:
        _update(folder, status="running", started_at=_now())
        if store is not None:
            store.update_job(job_id, {"status": "processing", "started_at": _now()})

        run = run_verification(
            folder / DOCX_NAME,
            folder / PDF_NAME,
            folder / OUT_DIR,
            on_stage=lambda stage: _update(folder, stage=stage),
        )
        if store is not None:
            persist_results(store, job_id, owner, run, folder)

        _update(folder, status="done", finished_at=_now(), outputs=run.outputs, result=run.to_dict())
    except (DocxExtractionError, PdfExtractionError) as exc:
        _mark_failed(folder, job_id, store, f"Could not read the uploaded file: {exc}")
    except SourceIntegrityError:
        log.error("Source changed during verification %s; results discarded", job_id)
        _mark_failed(folder, job_id, store, "A source file changed during processing. Results were discarded.")
    except StorageError as exc:
        log.error("Saving job %s to Supabase failed: %s", job_id, exc)
        _mark_failed(folder, job_id, store, f"Results could not be saved to Supabase. {exc}")
    except Exception:
        log.exception("Verification %s failed", job_id)
        _mark_failed(folder, job_id, store, "Internal error during verification.")
    finally:
        if store is not None:
            store.close()
