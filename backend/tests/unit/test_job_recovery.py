"""Startup recovery and retention of job folders (Phase 8 known limits)."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from app.workers import runner


@pytest.fixture
def tmp_root(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "get_settings", lambda: SimpleNamespace(tmp_dir=tmp_path))
    return tmp_path


def _make_job(root, status: str, finished_at: str | None = None) -> str:
    job_id = str(uuid.uuid4())
    folder = root / "jobs" / job_id
    folder.mkdir(parents=True)
    payload = {
        "job_id": job_id,
        "owner": "user-1",
        "status": status,
        "created_at": "2026-01-01T00:00:00+00:00",
        "started_at": None,
        "finished_at": finished_at,
        "error": None,
        "outputs": {},
        "result": None,
    }
    (folder / runner.STATUS_FILE).write_text(json.dumps(payload), encoding="utf-8")
    return job_id


def _status(root, job_id: str) -> dict:
    return json.loads((root / "jobs" / job_id / runner.STATUS_FILE).read_text(encoding="utf-8"))


def test_recover_marks_queued_and_running_jobs_failed(tmp_root):
    queued = _make_job(tmp_root, "queued")
    running = _make_job(tmp_root, "running")
    done = _make_job(tmp_root, "done", finished_at=datetime.now(timezone.utc).isoformat())

    assert runner.recover_interrupted_jobs() == 2

    assert _status(tmp_root, queued)["status"] == "failed"
    assert _status(tmp_root, queued)["error"] == runner.INTERRUPTED_MESSAGE
    assert _status(tmp_root, running)["status"] == "failed"
    assert _status(tmp_root, done)["status"] == "done"


def test_recover_with_no_jobs_folder_returns_zero(tmp_root):
    assert runner.recover_interrupted_jobs() == 0


def test_cleanup_removes_only_old_finished_jobs(tmp_root):
    now = datetime.now(timezone.utc)
    old_done = _make_job(tmp_root, "done", finished_at=(now - timedelta(days=10)).isoformat())
    old_failed = _make_job(tmp_root, "failed", finished_at=(now - timedelta(days=10)).isoformat())
    recent_done = _make_job(tmp_root, "done", finished_at=(now - timedelta(days=1)).isoformat())
    old_running = _make_job(tmp_root, "running")

    assert runner.cleanup_old_jobs(max_age_days=7) == 2

    assert not (tmp_root / "jobs" / old_done).exists()
    assert not (tmp_root / "jobs" / old_failed).exists()
    assert (tmp_root / "jobs" / recent_done).exists()
    assert (tmp_root / "jobs" / old_running).exists()


def test_cleanup_skips_finished_job_without_timestamp(tmp_root):
    job_id = _make_job(tmp_root, "done", finished_at=None)
    assert runner.cleanup_old_jobs(max_age_days=7) == 0
    assert (tmp_root / "jobs" / job_id).exists()


def test_cleanup_ignores_folders_that_are_not_job_ids(tmp_root):
    stray = tmp_root / "jobs" / "not-a-job"
    stray.mkdir(parents=True)
    assert runner.cleanup_old_jobs(max_age_days=0) == 0
    assert stray.exists()
