from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException

from app.api import auth

URL = "https://example.supabase.co"
ANON = "public-anon-key-for-tests"


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr(auth, "get_settings", lambda: SimpleNamespace(supabase_url=URL, supabase_anon_key=ANON))


def _fake_response(status, body=None):
    def fake_get(url, headers, timeout):
        fake_get.calls.append((url, headers))
        return httpx.Response(status, json=body, request=httpx.Request("GET", url))
    fake_get.calls = []
    return fake_get


def test_valid_token_returns_user_id_and_sends_anon_key(configured, monkeypatch):
    fake = _fake_response(200, {"id": "user-1", "aud": "authenticated"})
    monkeypatch.setattr(auth.httpx, "get", fake)
    assert auth.current_user("Bearer abc.def.ghi") == "user-1"
    url, headers = fake.calls[0]
    assert url == f"{URL}/auth/v1/user"
    assert headers["apikey"] == ANON
    assert headers["Authorization"] == "Bearer abc.def.ghi"


def test_rejected_token_returns_401(configured, monkeypatch):
    monkeypatch.setattr(auth.httpx, "get", _fake_response(401, {"msg": "invalid JWT"}))
    with pytest.raises(HTTPException) as exc:
        auth.current_user("Bearer bad")
    assert exc.value.status_code == 401


def test_200_without_user_id_returns_401(configured, monkeypatch):
    monkeypatch.setattr(auth.httpx, "get", _fake_response(200, {}))
    with pytest.raises(HTTPException) as exc:
        auth.current_user("Bearer x")
    assert exc.value.status_code == 401


def test_unexpected_status_from_supabase_returns_503(configured, monkeypatch):
    monkeypatch.setattr(auth.httpx, "get", _fake_response(500))
    with pytest.raises(HTTPException) as exc:
        auth.current_user("Bearer x")
    assert exc.value.status_code == 503


def test_network_failure_returns_503(configured, monkeypatch):
    def boom(url, headers, timeout):
        raise httpx.ConnectError("no route")
    monkeypatch.setattr(auth.httpx, "get", boom)
    with pytest.raises(HTTPException) as exc:
        auth.current_user("Bearer x")
    assert exc.value.status_code == 503


def test_missing_header_returns_401(configured):
    with pytest.raises(HTTPException) as exc:
        auth.current_user(None)
    assert exc.value.status_code == 401


def test_unconfigured_server_refuses_requests(monkeypatch):
    monkeypatch.setattr(auth, "get_settings", lambda: SimpleNamespace(supabase_url="", supabase_anon_key=""))
    with pytest.raises(HTTPException) as exc:
        auth.current_user("Bearer x")
    assert exc.value.status_code == 503
