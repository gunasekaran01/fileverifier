"""Network failures and setup diagnostics in the Supabase client."""

import httpx
import pytest

from app.services.supabase_store import MIGRATION_HINT, PROFILE_HINT, StorageError, SupabaseStore


def _store(handler):
    return SupabaseStore("https://x.supabase.co", "anon-key", "user-token", transport=httpx.MockTransport(handler))


def test_unreachable_supabase_raises_storage_error_not_httpx_error():
    def handler(request):
        raise httpx.ConnectError("no route to host", request=request)

    with pytest.raises(StorageError) as exc:
        _store(handler).insert_job({"id": "j"})
    assert "could not reach Supabase" in str(exc.value)


def test_refusal_message_includes_status_and_supabase_text():
    store = _store(lambda r: httpx.Response(404, text="Could not find the table 'public.verification_jobs'"))
    with pytest.raises(StorageError) as exc:
        store.select_jobs()
    assert "404" in str(exc.value) and "verification_jobs" in str(exc.value)


def test_setup_checks_all_passing():
    def handler(request):
        if request.url.path == "/rest/v1/profiles":
            return httpx.Response(200, json=[{"id": "u1"}])
        return httpx.Response(200, json=[])

    checks = _store(handler).setup_checks("source-documents", "reports")
    assert [c["ok"] for c in checks] == [True, True, True, True]
    assert all(c["fix"] is None for c in checks)


def test_missing_tables_point_to_the_migrations():
    def handler(request):
        if request.url.path == "/rest/v1/verification_jobs":
            return httpx.Response(404, text="Could not find the table")
        return httpx.Response(200, json=[{"id": "u1"}])

    tables = _store(handler).setup_checks("source-documents", "reports")[0]
    assert tables["ok"] is False
    assert tables["fix"] == MIGRATION_HINT


def test_missing_profile_row_gets_the_profile_fix():
    def handler(request):
        if request.url.path == "/rest/v1/profiles":
            return httpx.Response(200, json=[])
        return httpx.Response(200, json=[])

    profile = _store(handler).setup_checks("source-documents", "reports")[1]
    assert profile["ok"] is False and profile["detail"] == "missing"
    assert profile["fix"] == PROFILE_HINT


def test_missing_bucket_is_named_in_the_check():
    def handler(request):
        if request.url.path == "/storage/v1/object/list/reports":
            return httpx.Response(400, text='{"message":"Bucket not found"}')
        return httpx.Response(200, json=[{"id": "u1"}])

    checks = _store(handler).setup_checks("source-documents", "reports")
    reports = next(c for c in checks if "reports" in c["name"])
    assert reports["ok"] is False
    assert "reports" in reports["fix"]


def test_unreachable_supabase_is_reported_by_setup_checks_without_raising():
    def handler(request):
        raise httpx.ConnectError("offline", request=request)

    checks = _store(handler).setup_checks("source-documents", "reports")
    assert all(c["ok"] is False for c in checks)
    assert all("Could not reach Supabase" in c["detail"] for c in checks)
