"""Supabase sign-in check for API requests.

Uses only the project URL and the public anon key. Each bearer token is sent to
Supabase's own /auth/v1/user endpoint, which confirms it and returns the user.
No secret key is needed or read by this server.

A confirmed token is cached for a short time, keyed by a hash of the token, so
a page that makes several requests does not wait on Supabase for each one.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass

import httpx
from fastapi import Header, HTTPException

from app.core.config import get_settings

_TIMEOUT_SECONDS = 10.0
_UNAUTHORIZED = {"WWW-Authenticate": "Bearer"}
_CACHE_SECONDS = 60.0
_CACHE_MAX_ENTRIES = 1000
_user_cache: dict[str, tuple[float, str]] = {}  # sha256(token) -> (expires at, user id)


@dataclass(frozen=True)
class Session:
    user_id: str
    access_token: str  # kept in memory for this request and its job only; never written to disk


def _clear_cache() -> None:
    _user_cache.clear()


_RETRIES = 2
_RETRY_PAUSE_SECONDS = 0.5


def _get_with_retry(url: str, headers: dict[str, str]) -> httpx.Response:
    """GET with a retry when the network drops the connection.

    A GET has no side effects, so repeating it is safe. Each attempt opens a new
    connection, so a connection the network already dropped is not reused.
    """
    for attempt in range(_RETRIES + 1):
        try:
            return httpx.get(url, headers=headers, timeout=_TIMEOUT_SECONDS)
        except httpx.TransportError:
            if attempt == _RETRIES:
                raise
            time.sleep(_RETRY_PAUSE_SECONDS * (attempt + 1))
    raise RuntimeError("unreachable")


def _lookup_user(token: str) -> str | None:
    """Return the user ID for a valid Supabase access token, or None if the token is rejected."""
    key = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = time.monotonic()
    cached = _user_cache.get(key)
    if cached and cached[0] > now:
        return cached[1]

    settings = get_settings()
    url = f"{settings.supabase_url.rstrip('/')}/auth/v1/user"
    try:
        response = _get_with_retry(
            url,
            {"apikey": settings.supabase_anon_key, "Authorization": f"Bearer {token}"},
        )
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=503,
            detail=f"Could not reach the authentication service ({exc.__class__.__name__}: {exc})",
        )

    if response.status_code in (401, 403):
        return None
    if response.status_code != 200:
        raise HTTPException(status_code=503, detail="Authentication service returned an error")

    user_id = response.json().get("id")
    if not user_id:
        return None

    if len(_user_cache) >= _CACHE_MAX_ENTRIES:
        _user_cache.clear()
    _user_cache[key] = (now + _CACHE_SECONDS, str(user_id))
    return str(user_id)


def current_session(authorization: str | None = Header(default=None)) -> Session:
    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_anon_key:
        raise HTTPException(status_code=503, detail="Authentication is not configured on this server")

    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token", headers=_UNAUTHORIZED)
    token = authorization.split(" ", 1)[1].strip()

    user_id = _lookup_user(token)
    if not user_id:
        raise HTTPException(status_code=401, detail="Invalid or expired token", headers=_UNAUTHORIZED)
    return Session(user_id=user_id, access_token=token)


def current_user(authorization: str | None = Header(default=None)) -> str:
    return current_session(authorization).user_id
