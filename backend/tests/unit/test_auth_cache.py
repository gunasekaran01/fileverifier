"""The token check is cached briefly, so repeat requests skip the Supabase round trip."""

from types import SimpleNamespace

import httpx
import pytest

from app.api import auth

URL = "https://example.supabase.co"


@pytest.fixture(autouse=True)
def configured(monkeypatch):
    auth._clear_cache()
    monkeypatch.setattr(auth, "get_settings", lambda: SimpleNamespace(supabase_url=URL, supabase_anon_key="anon"))
    yield
    auth._clear_cache()


def _counting_get(status, body):
    calls = []

    def fake_get(url, headers, timeout):
        calls.append(url)
        return httpx.Response(status, json=body, request=httpx.Request("GET", url))

    fake_get.calls = calls
    return fake_get


def test_second_request_with_same_token_skips_supabase(monkeypatch):
    fake = _counting_get(200, {"id": "user-9"})
    monkeypatch.setattr(auth.httpx, "get", fake)
    assert auth.current_user("Bearer cache-token-1") == "user-9"
    assert auth.current_user("Bearer cache-token-1") == "user-9"
    assert len(fake.calls) == 1


def test_rejected_tokens_are_not_cached(monkeypatch):
    fake = _counting_get(401, {"msg": "invalid"})
    monkeypatch.setattr(auth.httpx, "get", fake)
    for _ in range(2):
        with pytest.raises(auth.HTTPException):
            auth.current_user("Bearer cache-token-2")
    assert len(fake.calls) == 2


def test_cache_entries_expire(monkeypatch):
    fake = _counting_get(200, {"id": "user-7"})
    monkeypatch.setattr(auth.httpx, "get", fake)
    clock = [1000.0]
    monkeypatch.setattr(auth.time, "monotonic", lambda: clock[0])
    auth.current_user("Bearer cache-token-3")
    clock[0] += auth._CACHE_SECONDS + 1
    auth.current_user("Bearer cache-token-3")
    assert len(fake.calls) == 2
