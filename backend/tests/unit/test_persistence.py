from types import SimpleNamespace

import pytest

from app.core.integrity import SourceIntegrityError
from app.extraction.docx import DocxExtractionError
from app.pipeline.run import VerificationRun
from app.services.supabase_store import StorageError
from app.workers import runner


class FakeStore:
    def __init__(self, fail_on=None):
        self.calls = []
        self.fail_on = fail_on
        self.closed = False

    def _record(self, name, *args):
        self.calls.append((name, *args))
        if self.fail_on == name:
            raise StorageError(f"{name} refused")

    def upload_path(self, bucket, path, local, content_type):
        self._record("upload_path", bucket, path, content_type)

    def insert_rows(self, table, rows):
        self._record("insert_rows", table, rows)

    def update_job(self, job_id, fields):
        self._record("update_job", job_id, fields)

    def close(self):
        self.closed = True


@pytest.fixture
def job(tmp_path, monkeypatch):
    settings = SimpleNamespace(tmp_dir=tmp_path, supabase_url="https://x.supabase.co",
                               supabase_anon_key="anon", supabase_source_bucket="source-documents",
                               supabase_report_bucket="reports")
    monkeypatch.setattr(runner, "get_settings", lambda: settings)
    job_id, folder = runner.create_job(owner="user-1")
    (folder / "output").mkdir()
    (folder / "output" / "verified_document_summary.md").write_text("# s")
    (folder / "output" / "verified_document_annotated.pdf").write_bytes(b"%PDF")
    return job_id, folder


def _run(folder):
    return VerificationRun(
        outputs={"annotated_pdf": "verified_document_annotated.pdf", "summary_md": "verified_document_summary.md"},
        error_count=1,
        severity_counts={"critical": 1},
        comparison_summary={},
        warnings=["w"],
        errors=[{
            "error_id": "ERR-001", "category": "text", "error_type": "changed_number", "severity": "critical",
            "page_number": 1, "object_id": "PB-1", "expected_content": "120", "detected_content": "130",
            "coordinates": None, "confidence": 0.95, "description": "Number changed.", "review_status": "open",
        }],
    )


def test_persist_uploads_outputs_then_saves_errors_and_marks_completed(job):
    job_id, folder = job
    store = FakeStore()
    runner.persist_results(store, job_id, "user-1", _run(folder), folder)

    names = [c[0] for c in store.calls]
    assert names == ["upload_path", "upload_path", "insert_rows", "insert_rows", "update_job"]
    assert store.calls[0][1] == "reports"
    assert store.calls[0][2].startswith(f"user-1/{job_id}/")
    errors_rows = store.calls[3][2]
    assert errors_rows[0]["verification_id"] == job_id and errors_rows[0]["severity"] == "critical"
    final = store.calls[4][2]
    assert final["status"] == "completed" and final["total_errors"] == 1 and final["total_warnings"] == 1


def test_execute_job_marks_failed_in_supabase_when_extraction_fails(job, monkeypatch):
    job_id, _ = job
    store = FakeStore()
    monkeypatch.setattr(runner, "open_store", lambda token: store)

    def broken(*a, **k):
        raise DocxExtractionError("not a docx")
    monkeypatch.setattr(runner, "run_verification", broken)

    runner.execute_job(job_id, "token")
    final = store.calls[-1]
    assert final[0] == "update_job" and final[2]["status"] == "failed"
    assert "not a docx" in final[2]["error_message"]
    assert store.closed
    assert runner.read_status(job_id)["status"] == "failed"


def test_storage_failure_during_save_is_reported_as_failure(job, monkeypatch):
    job_id, folder = job
    store = FakeStore(fail_on="insert_rows")
    monkeypatch.setattr(runner, "open_store", lambda token: store)
    monkeypatch.setattr(runner, "run_verification", lambda *a, **k: _run(folder))

    runner.execute_job(job_id, "token")
    assert runner.read_status(job_id)["error"].startswith("Results could not be saved to Supabase.")
    assert store.calls[-1][2]["status"] == "failed"


def test_integrity_failure_is_recorded(job, monkeypatch):
    job_id, _ = job
    monkeypatch.setattr(runner, "open_store", lambda token: FakeStore())

    def changed(*a, **k):
        raise SourceIntegrityError("changed")
    monkeypatch.setattr(runner, "run_verification", changed)

    runner.execute_job(job_id, "token")
    assert "changed during processing" in runner.read_status(job_id)["error"]


def test_no_token_runs_locally_without_supabase(job, monkeypatch):
    job_id, folder = job
    monkeypatch.setattr(runner, "run_verification", lambda *a, **k: _run(folder))
    runner.execute_job(job_id, None)
    assert runner.read_status(job_id)["status"] == "done"


def test_access_token_is_never_written_to_disk(job, monkeypatch):
    job_id, folder = job
    monkeypatch.setattr(runner, "open_store", lambda token: FakeStore())
    monkeypatch.setattr(runner, "run_verification", lambda *a, **k: _run(folder))
    runner.execute_job(job_id, "SECRET-TOKEN-VALUE")
    assert "SECRET-TOKEN-VALUE" not in (folder / "job.json").read_text(encoding="utf-8")
