"""HTTP tests for the verification API.

The pipeline is replaced by a fast fake, Supabase sign-in by a stub, and
Supabase storage and tables by a recording fake, so these tests cover uploads,
ownership, downloads, history and cleanup only.
"""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api import verifications
from app.main import app
from app.services.supabase_store import StorageError
from app.workers import runner

DOCX_BYTES = b"PK\x03\x04" + b"fake docx body"
PDF_BYTES = b"%PDF-1.4 fake pdf body"


class FakeSupabase:
    rows = []
    uploads = []
    refuse_uploads = False

    def __init__(self, base_url, anon_key, access_token, **kwargs):
        self.token = access_token

    def upload_path(self, bucket, path, local, content_type):
        if FakeSupabase.refuse_uploads:
            raise StorageError("refused")
        FakeSupabase.uploads.append((bucket, path))

    def insert_job(self, row):
        FakeSupabase.rows.append(row)

    def select_jobs(self, limit=50):
        return [{"id": r["id"], "status": r["status"]} for r in FakeSupabase.rows]

    def close(self):
        pass


def _fake_run(docx_path, pdf_path, out_dir, **kwargs):
    out_dir.mkdir(parents=True, exist_ok=True)
    outputs = {"annotated_pdf": "verified_document_annotated.pdf", "summary_md": "verified_document_summary.md"}
    (out_dir / outputs["annotated_pdf"]).write_bytes(PDF_BYTES)
    (out_dir / outputs["summary_md"]).write_text("# summary", encoding="utf-8")
    return SimpleNamespace(outputs=outputs, to_dict=lambda: {"error_count": 0, "outputs": outputs})


def _token(sub):
    # The stub below maps a token "user-N" to user ID "user-N" without calling Supabase.
    return {"Authorization": f"Bearer {sub}"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    FakeSupabase.rows = []
    FakeSupabase.uploads = []
    FakeSupabase.refuse_uploads = False
    settings = SimpleNamespace(
        supabase_url="https://example.supabase.co",
        supabase_anon_key="public-anon-key-for-tests",
        supabase_source_bucket="source-documents",
        supabase_report_bucket="reports",
        tmp_dir=tmp_path,
        max_docx_bytes=1000,
        max_pdf_bytes=1000,
    )
    monkeypatch.setattr("app.api.auth.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.auth._lookup_user", lambda token: token if token.startswith("user-") else None)
    monkeypatch.setattr("app.api.verifications.get_settings", lambda: settings)
    monkeypatch.setattr("app.api.verifications.SupabaseStore", FakeSupabase)
    monkeypatch.setattr("app.workers.runner.get_settings", lambda: settings)
    monkeypatch.setattr("app.workers.runner.run_verification", _fake_run)
    monkeypatch.setattr("app.workers.runner.open_store", lambda token: None)  # no DB writes from the job itself
    monkeypatch.setattr(verifications, "enqueue", lambda job_id, token: runner.execute_job(job_id, None))
    return TestClient(app)


def _upload(client, headers, docx=DOCX_BYTES, pdf=PDF_BYTES):
    files = {
        "docx": ("paper.docx", docx, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        "pdf": ("typeset.pdf", pdf, "application/pdf"),
    }
    return client.post("/api/verifications", files=files, headers=headers)


def test_upload_runs_and_results_can_be_downloaded(client):
    r = _upload(client, _token("user-1"))
    assert r.status_code == 202
    job_id = r.json()["job_id"]

    status = client.get(f"/api/verifications/{job_id}", headers=_token("user-1")).json()
    assert status["status"] == "done"
    assert "owner" not in status
    assert set(status["outputs"]) == {"annotated_pdf", "summary_md"}

    file = client.get(f"/api/verifications/{job_id}/files/annotated_pdf", headers=_token("user-1"))
    assert file.status_code == 200
    assert file.content == PDF_BYTES
    assert file.headers["content-type"] == "application/pdf"


def test_sources_and_job_row_are_saved_to_supabase_under_the_user(client):
    job_id = _upload(client, _token("user-1")).json()["job_id"]
    assert ("source-documents", f"user-1/{job_id}/source.docx") in FakeSupabase.uploads
    row = FakeSupabase.rows[0]
    assert row["id"] == job_id and row["user_id"] == "user-1" and row["status"] == "queued"
    assert len(row["original_docx_sha256"]) == 64


def test_refused_storage_returns_503_and_leaves_no_job(client, tmp_path):
    FakeSupabase.refuse_uploads = True
    r = _upload(client, _token("user-1"))
    assert r.status_code == 503
    jobs = tmp_path / "jobs"
    assert not jobs.exists() or list(jobs.iterdir()) == []


def test_history_lists_the_users_jobs(client):
    job_id = _upload(client, _token("user-1")).json()["job_id"]
    r = client.get("/api/verifications", headers=_token("user-1"))
    assert r.status_code == 200
    assert r.json()[0]["id"] == job_id


def test_other_users_cannot_see_or_download_a_job(client):
    job_id = _upload(client, _token("user-1")).json()["job_id"]
    assert client.get(f"/api/verifications/{job_id}", headers=_token("user-2")).status_code == 404
    assert client.get(f"/api/verifications/{job_id}/files/annotated_pdf", headers=_token("user-2")).status_code == 404


def test_requests_with_rejected_token_are_refused(client):
    assert _upload(client, headers={"Authorization": "Bearer forged"}).status_code == 401


def test_requests_without_token_are_refused(client):
    assert _upload(client, headers={}).status_code == 401


def test_unknown_or_malformed_job_ids_return_404(client):
    assert client.get("/api/verifications/not-a-job", headers=_token("user-1")).status_code == 404
    assert client.get("/api/verifications/" + "a" * 32, headers=_token("user-1")).status_code == 404


def test_unknown_output_key_returns_404(client):
    job_id = _upload(client, _token("user-1")).json()["job_id"]
    r = client.get(f"/api/verifications/{job_id}/files/source_docx", headers=_token("user-1"))
    assert r.status_code == 404


def test_wrong_file_type_is_rejected_and_job_folder_removed(client, tmp_path):
    r = _upload(client, _token("user-1"), pdf=b"just some text")
    assert r.status_code == 400
    jobs = tmp_path / "jobs"
    assert not jobs.exists() or list(jobs.iterdir()) == []


def test_oversized_upload_is_rejected(client):
    r = _upload(client, _token("user-1"), docx=b"PK\x03\x04" + b"x" * 2000)
    assert r.status_code == 413


def test_download_before_done_returns_409(client, monkeypatch):
    monkeypatch.setattr(verifications, "enqueue", lambda job_id, token: None)  # leave the job queued
    job_id = _upload(client, _token("user-1")).json()["job_id"]
    r = client.get(f"/api/verifications/{job_id}/files/annotated_pdf", headers=_token("user-1"))
    assert r.status_code == 409
