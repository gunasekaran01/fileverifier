"""Supabase REST and Storage calls made as the signed-in user.

Each request carries the public anon key and the user's own access token, so
the row-level security and storage policies in supabase/migrations decide what
is allowed. No service-role key is used.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

import httpx

_TIMEOUT_SECONDS = 60.0
_GET_ATTEMPTS = 3
_RETRY_PAUSE_SECONDS = 0.5
_PREFER_MINIMAL = {"Prefer": "return=minimal"}
_JOB_COLUMNS = "id,status,total_errors,total_warnings,original_docx_path,typeset_pdf_path,created_at,completed_at,error_message"

MIGRATION_HINT = (
    "Run supabase/migrations/001_schema.sql, 002_rls_policies.sql, 003_storage_report_policies.sql "
    "and 004_grants_and_buckets.sql in the Supabase SQL editor, in that order."
)
PROFILE_HINT = (
    "Your profile row is missing. Accounts created before migration 001 have no profile. "
    "Run this once in the Supabase SQL editor: insert into public.profiles (id, email) "
    "select id, email from auth.users on conflict do nothing;"
)


class StorageError(RuntimeError):
    """A Supabase call was refused, failed, or could not be reached."""


class SupabaseStore:
    def __init__(
        self,
        base_url: str,
        anon_key: str,
        access_token: str,
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._client = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"apikey": anon_key, "Authorization": f"Bearer {access_token}"},
            timeout=_TIMEOUT_SECONDS,
            transport=transport,
        )

    def close(self) -> None:
        self._client.close()

    def _send(self, action: str, method: str, path: str, **kwargs: Any) -> httpx.Response:
        """Make one request. Network failures and refusals both become StorageError with the reason.

        GET requests are retried when the network drops the connection, because repeating a
        read is safe. Writes are never retried: a write the server already saved could be saved twice.
        """
        attempts = _GET_ATTEMPTS if method == "GET" else 1
        for attempt in range(1, attempts + 1):
            try:
                response = self._client.request(method, path, **kwargs)
                break
            except httpx.HTTPError as exc:
                if attempt == attempts:
                    raise StorageError(
                        f"{action} failed: could not reach Supabase ({exc.__class__.__name__}: {exc})"
                    ) from exc
                time.sleep(_RETRY_PAUSE_SECONDS * attempt)
        if response.status_code >= 300:
            raise StorageError(f"{action} failed with status {response.status_code}: {response.text[:300]}")
        return response

    def insert_job(self, row: dict[str, Any]) -> None:
        self._send("Saving the verification job", "POST", "/rest/v1/verification_jobs", json=row, headers=_PREFER_MINIMAL)

    def update_job(self, job_id: str, fields: dict[str, Any]) -> None:
        self._send(
            "Updating the verification job",
            "PATCH",
            "/rest/v1/verification_jobs",
            params={"id": f"eq.{job_id}"},
            json=fields,
            headers=_PREFER_MINIMAL,
        )

    def insert_rows(self, table: str, rows: list[dict[str, Any]]) -> None:
        if not rows:
            return
        self._send(f"Saving rows to {table}", "POST", f"/rest/v1/{table}", json=rows, headers=_PREFER_MINIMAL)

    def select_jobs(self, limit: int = 50) -> list[dict[str, Any]]:
        response = self._send(
            "Loading verification history",
            "GET",
            "/rest/v1/verification_jobs",
            params={"select": _JOB_COLUMNS, "order": "created_at.desc", "limit": str(limit)},
        )
        return response.json()

    def upload_path(self, bucket: str, path: str, local: Path, content_type: str) -> None:
        self._send(
            f"Uploading {path}",
            "POST",
            f"/storage/v1/object/{bucket}/{path}",
            content=local.read_bytes(),
            headers={"Content-Type": content_type, "x-upsert": "false"},
        )

    def _probe(self, method: str, path: str, *, params: dict | None = None, json_body: Any = None) -> tuple[bool, str, Any]:
        """Like _send, but returns (ok, detail, body) instead of raising, for setup diagnostics."""
        try:
            response = self._client.request(method, path, params=params, json=json_body)
        except httpx.HTTPError as exc:
            return False, f"Could not reach Supabase: {exc}", None
        if response.status_code >= 300:
            return False, f"HTTP {response.status_code}: {response.text[:200]}", None
        try:
            body = response.json()
        except ValueError:
            body = None
        return True, f"HTTP {response.status_code}", body

    def setup_checks(self, source_bucket: str, report_bucket: str) -> list[dict[str, Any]]:
        """Check the tables, the user's profile row and both buckets, using the user's own access.

        Each check reports what failed and how to fix it, so setup problems show up in the app.
        """
        checks: list[dict[str, Any]] = []

        ok, detail, _ = self._probe("GET", "/rest/v1/verification_jobs", params={"select": "id", "limit": "1"})
        checks.append({
            "name": "Database tables",
            "ok": ok,
            "detail": detail,
            "fix": None if ok else MIGRATION_HINT,
        })

        ok, detail, body = self._probe("GET", "/rest/v1/profiles", params={"select": "id", "limit": "1"})
        profile_found = ok and isinstance(body, list) and len(body) == 1
        checks.append({
            "name": "Your profile row",
            "ok": profile_found,
            "detail": ("found" if profile_found else "missing") if ok else detail,
            "fix": None if profile_found else (PROFILE_HINT if ok else MIGRATION_HINT),
        })

        for bucket in (source_bucket, report_bucket):
            ok, detail, _ = self._probe(
                "POST", f"/storage/v1/object/list/{bucket}", json_body={"prefix": "", "limit": 1}
            )
            checks.append({
                "name": f"Storage bucket '{bucket}'",
                "ok": ok,
                "detail": detail,
                "fix": None if ok else f"Create a private bucket named '{bucket}' in Supabase Storage.",
            })
        return checks
