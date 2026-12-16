"""Verification API: upload a DOCX and PDF, poll the job, download results, list history.

Files and job rows are saved to Supabase as the signed-in user, so row-level
security decides what each user can see.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Callable

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.api.auth import Session, current_session
from app.core.config import get_settings
from app.core.integrity import sha256_of_file
from app.services.supabase_store import StorageError, SupabaseStore
from app.workers.runner import (
    DOCX_NAME,
    OUT_DIR,
    PDF_NAME,
    create_job,
    enqueue,
    is_valid_job_id,
    job_dir,
    read_status,
)

router = APIRouter(prefix="/api/verifications", tags=["verifications"])

_CHUNK = 1024 * 1024
_HEAD_BYTES = 1024
_PRIVATE_FIELDS = {"owner"}
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".csv": "text/csv; charset=utf-8",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".md": "text/markdown; charset=utf-8",
}


def _looks_like_docx(head: bytes) -> bool:
    return head.startswith(b"PK\x03\x04")  # DOCX is a zip container


def _looks_like_pdf(head: bytes) -> bool:
    return b"%PDF" in head


async def _save_upload(
    upload: UploadFile,
    dest: Path,
    limit_bytes: int,
    looks_valid: Callable[[bytes], bool],
    label: str,
) -> None:
    head = bytearray()
    written = 0
    with open(dest, "wb") as fh:
        while True:
            chunk = await upload.read(_CHUNK)
            if not chunk:
                break
            written += len(chunk)
            if written > limit_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=f"{label} file is larger than {limit_bytes // (1024 * 1024)} MB",
                )
            if len(head) < _HEAD_BYTES:
                head.extend(chunk[: _HEAD_BYTES - len(head)])
            fh.write(chunk)
    if written == 0 or not looks_valid(bytes(head)):
        raise HTTPException(status_code=400, detail=f"Uploaded file is not a valid {label}")


def _save_to_supabase(job_id: str, folder: Path, session: Session) -> None:
    """Store the source files and the job row. Raises StorageError if Supabase refuses."""
    settings = get_settings()
    bucket = settings.supabase_source_bucket
    base = f"{session.user_id}/{job_id}"
    docx_path = folder / DOCX_NAME
    pdf_path = folder / PDF_NAME

    store = SupabaseStore(settings.supabase_url, settings.supabase_anon_key, session.access_token)
    try:
        store.upload_path(bucket, f"{base}/{DOCX_NAME}", docx_path, DOCX_MIME)
        store.upload_path(bucket, f"{base}/{PDF_NAME}", pdf_path, "application/pdf")
        store.insert_job(
            {
                "id": job_id,
                "user_id": session.user_id,
                "original_docx_path": f"{bucket}/{base}/{DOCX_NAME}",
                "typeset_pdf_path": f"{bucket}/{base}/{PDF_NAME}",
                "original_docx_sha256": sha256_of_file(docx_path),
                "typeset_pdf_sha256": sha256_of_file(pdf_path),
                "status": "queued",
            }
        )
    finally:
        store.close()


def _owned_status(job_id: str, user: str) -> dict:
    status = read_status(job_id) if is_valid_job_id(job_id) else None
    # Answer 404 for other users' jobs too, so job IDs cannot be probed.
    if status is None or status.get("owner") != user:
        raise HTTPException(status_code=404, detail="Verification not found")
    return status


@router.post("", status_code=202)
async def create_verification(
    docx: UploadFile = File(...),
    pdf: UploadFile = File(...),
    session: Session = Depends(current_session),
) -> dict:
    settings = get_settings()
    job_id, folder = create_job(owner=session.user_id)
    try:
        await _save_upload(docx, folder / DOCX_NAME, settings.max_docx_bytes, _looks_like_docx, "DOCX")
        await _save_upload(pdf, folder / PDF_NAME, settings.max_pdf_bytes, _looks_like_pdf, "PDF")
    except HTTPException:
        shutil.rmtree(folder, ignore_errors=True)
        raise

    try:
        _save_to_supabase(job_id, folder, session)
    except StorageError as exc:
        shutil.rmtree(folder, ignore_errors=True)
        raise HTTPException(
            status_code=503,
            detail=f"Could not save the files to Supabase. {exc}",
        )

    enqueue(job_id, session.access_token)
    return {"job_id": job_id, "status": "queued"}


@router.get("")
def list_verifications(session: Session = Depends(current_session)) -> list[dict]:
    settings = get_settings()
    store = SupabaseStore(settings.supabase_url, settings.supabase_anon_key, session.access_token)
    try:
        return store.select_jobs()
    except StorageError as exc:
        raise HTTPException(status_code=503, detail=f"Could not load verification history. {exc}")
    finally:
        store.close()


@router.get("/setup-check")
def setup_check(session: Session = Depends(current_session)) -> dict:
    """Report whether the Supabase tables, profile row and buckets are reachable for this user."""
    settings = get_settings()
    store = SupabaseStore(settings.supabase_url, settings.supabase_anon_key, session.access_token)
    try:
        checks = store.setup_checks(settings.supabase_source_bucket, settings.supabase_report_bucket)
    finally:
        store.close()
    return {"ok": all(check["ok"] for check in checks), "checks": checks}


@router.get("/{job_id}")
def get_verification(job_id: str, session: Session = Depends(current_session)) -> dict:
    status = _owned_status(job_id, session.user_id)
    return {k: v for k, v in status.items() if k not in _PRIVATE_FIELDS}


@router.get("/{job_id}/files/{key}")
def download_file(job_id: str, key: str, session: Session = Depends(current_session)) -> FileResponse:
    status = _owned_status(job_id, session.user_id)
    if status["status"] != "done":
        raise HTTPException(status_code=409, detail="Results are not ready")
    name = status["outputs"].get(key)
    if name is None:
        raise HTTPException(status_code=404, detail="File not found")
    path = job_dir(job_id) / OUT_DIR / name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    media_type = _MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream")
    return FileResponse(path, media_type=media_type, filename=name)
