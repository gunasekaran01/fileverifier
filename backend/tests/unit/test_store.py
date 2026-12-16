import httpx
import pytest

from app.services.supabase_store import StorageError, SupabaseStore


def _store(handler):
    return SupabaseStore("https://x.supabase.co/", "anon-key", "user-token", transport=httpx.MockTransport(handler))


def test_requests_carry_anon_key_and_user_token():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(201)

    _store(handler).insert_job({"id": "j"})
    assert seen[0].url.path == "/rest/v1/verification_jobs"
    assert seen[0].headers["apikey"] == "anon-key"
    assert seen[0].headers["Authorization"] == "Bearer user-token"


def test_refused_request_raises_storage_error():
    store = _store(lambda r: httpx.Response(403, text="new row violates row-level security policy"))
    with pytest.raises(StorageError):
        store.insert_job({"id": "j"})


def test_update_filters_by_job_id():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(204)

    _store(handler).update_job("abc", {"status": "completed"})
    assert seen[0].method == "PATCH"
    assert seen[0].url.params["id"] == "eq.abc"


def test_upload_sends_bytes_to_storage_path_without_overwrite(tmp_path):
    local = tmp_path / "a.pdf"
    local.write_bytes(b"%PDF-1.4")
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200)

    _store(handler).upload_path("reports", "u1/j1/a.pdf", local, "application/pdf")
    assert seen[0].url.path == "/storage/v1/object/reports/u1/j1/a.pdf"
    assert seen[0].content == b"%PDF-1.4"
    assert seen[0].headers["x-upsert"] == "false"


def test_empty_row_list_makes_no_request():
    seen = []
    _store(lambda r: (seen.append(r), httpx.Response(201))[1]).insert_rows("detected_errors", [])
    assert seen == []
