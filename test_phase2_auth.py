"""Short-lived verified-token cache contracts for webapp_auth.py."""

from __future__ import annotations

import base64
from collections import OrderedDict
import hashlib
import logging

import httpx
import pytest
from fastapi.testclient import TestClient

import app as app_module
import webapp_auth as auth
from test_webapp import (  # noqa: F401  (``web`` is a pytest fixture)
    A,
    B,
    CHANNEL,
    LIFF_ID,
    NOW,
    PATHS,
    QUERY_PATHS,
    TOKEN_A,
    TOKEN_B,
    assert_secure,
    claims,
    headers,
    raw_token,
    seed,
    web,
)


def test_second_request_uses_cache_without_calling_line_and_never_stores_raw_token(web, caplog):
    client, engine, state = web
    seed(engine)
    cache = app_module.app.state.webapp_verify_cache
    assert isinstance(cache, OrderedDict)
    assert len(cache) == 0

    with caplog.at_level(logging.DEBUG):
        first = client.get("/api/me/summary", headers=headers(TOKEN_A))
        second = client.get("/api/me/transactions/recent", headers=headers(TOKEN_A))
        third = client.get("/api/me/savings", headers={"authorization": f"bearer {TOKEN_A}"})

    assert (first.status_code, second.status_code, third.status_code) == (200, 200, 200)
    assert len(state["calls"]) == 1
    assert len(cache) == 1

    ((stored_key, stored_val),) = cache.items()
    assert len(stored_key) == 64
    assert stored_key == hashlib.sha256(f"{CHANNEL}:{TOKEN_A}".encode("utf-8")).hexdigest()
    assert stored_val == (A, int(NOW.timestamp()) + 3600, NOW.timestamp())
    assert TOKEN_A not in repr(cache)
    assert TOKEN_A not in caplog.text


def test_re_verifies_at_and_after_60_seconds(web, monkeypatch):
    client, _, state = web
    now = [NOW.timestamp()]
    monkeypatch.setattr(auth.time, "time", lambda: now[0])

    assert client.get(PATHS[0], headers=headers(TOKEN_A)).status_code == 200
    assert len(state["calls"]) == 1

    # Still fresh just before 60s.
    now[0] = NOW.timestamp() + 59.999
    assert client.get(PATHS[0], headers=headers(TOKEN_A)).status_code == 200
    assert len(state["calls"]) == 1

    # At exactly cached_at + 60s, time.time() < min(cached_at + 60, exp) is False: evict & re-verify.
    now[0] = NOW.timestamp() + 60.0
    assert client.get(PATHS[0], headers=headers(TOKEN_A)).status_code == 200
    assert len(state["calls"]) == 2

    # If re-verification now fails at 120s, 401 is returned rather than serving stale cache.
    now[0] = NOW.timestamp() + 120.0
    state["response"] = httpx.Response(401, json={"error": "invalid_token"})
    rejected = client.get(PATHS[0], headers=headers(TOKEN_A))
    assert rejected.status_code == 401
    assert len(state["calls"]) == 3
    assert len(app_module.app.state.webapp_verify_cache) == 0


def test_clock_jump_backwards_evicts_and_reverifies(web, monkeypatch):
    client, _, state = web
    now = [NOW.timestamp()]
    monkeypatch.setattr(auth.time, "time", lambda: now[0])

    assert client.get(PATHS[0], headers=headers(TOKEN_A)).status_code == 200
    assert len(state["calls"]) == 1

    now[0] = NOW.timestamp() - 0.001
    assert client.get(PATHS[0], headers=headers(TOKEN_A)).status_code == 200
    assert len(state["calls"]) == 2


def test_token_exp_sooner_than_60s_rejected_401_immediately_after_exp(web, monkeypatch):
    client, _, state = web
    now = [NOW.timestamp()]
    monkeypatch.setattr(auth.time, "time", lambda: now[0])

    short_exp = int(NOW.timestamp()) + 10
    short_claims = {**claims(A), "exp": short_exp}
    state["response"] = httpx.Response(200, json=short_claims)

    assert client.get(PATHS[0], headers=headers(TOKEN_A)).status_code == 200
    assert len(state["calls"]) == 1

    # Cached before exp (t + 9.9s) -> no LINE call.
    now[0] = float(short_exp) - 0.1
    assert client.get(PATHS[0], headers=headers(TOKEN_A)).status_code == 200
    assert len(state["calls"]) == 1

    # At exact exp -> evicted from cache, re-verified with LINE, and rejected 401 because exp <= now.
    now[0] = float(short_exp)
    rejected = client.get(PATHS[0], headers=headers(TOKEN_A))
    assert rejected.status_code == 401
    assert rejected.json()["code"] == "UNAUTHORIZED"
    assert len(state["calls"]) == 2
    assert len(app_module.app.state.webapp_verify_cache) == 0
    assert_secure(rejected)


def test_other_channel_id_misses_cache_and_rejects_mismatched_aud(web, monkeypatch):
    client, _, state = web
    assert client.get(PATHS[0], headers=headers(TOKEN_A)).status_code == 200
    assert len(state["calls"]) == 1

    other_channel = "9876543210"
    monkeypatch.setattr(
        app_module.app.state,
        "webapp_config",
        auth.WebAppConfig(True, f"{other_channel}-Developing", other_channel),
    )

    # Mock still returns aud=CHANNEL, so other_channel misses cache and rejects aud mismatch with 401.
    miss_bad_aud = client.get(PATHS[0], headers=headers(TOKEN_A))
    assert miss_bad_aud.status_code == 401
    assert len(state["calls"]) == 2

    # When LINE returns claims for other_channel, it caches separately from CHANNEL.
    state["response"] = httpx.Response(200, json={**claims(A), "aud": other_channel})
    assert client.get(PATHS[0], headers=headers(TOKEN_A)).status_code == 200
    assert client.get(PATHS[0], headers=headers(TOKEN_A)).status_code == 200
    assert len(state["calls"]) == 3
    assert len(app_module.app.state.webapp_verify_cache) == 2


def _signed_token(subject: str, nonce: int) -> str:
    sig = base64.urlsafe_b64encode(f"sig-{nonce}".encode("utf-8")).decode("ascii").rstrip("=")
    prefix = raw_token(subject).rsplit(".", 1)[0]
    return f"{prefix}.{sig}"


def test_different_tokens_and_users_stay_strictly_isolated(web):
    client, engine, state = web
    seed(engine)

    # Even if an unverified JWT payload claims user B, cache binds to LINE's verified subject.
    spoofed_token_for_a = _signed_token(B, 1)
    state["response"] = httpx.Response(200, json=claims(A))
    r_a1 = client.get("/api/me/summary", headers=headers(spoofed_token_for_a))
    r_a2 = client.get("/api/me/summary", headers=headers(spoofed_token_for_a))
    assert r_a1.status_code == 200 and r_a2.status_code == 200
    assert r_a1.json()["income_baht"] == "100.01"
    assert r_a2.json()["income_baht"] == "100.01"
    assert len(state["calls"]) == 1

    state["response"] = None
    r_b1 = client.get("/api/me/summary", headers=headers(TOKEN_B))
    r_b2 = client.get("/api/me/summary", headers=headers(TOKEN_B))
    assert r_b1.status_code == 200 and r_b2.status_code == 200
    assert r_b1.json()["expense_baht"] == "90.12"
    assert r_b2.json()["expense_baht"] == "90.12"
    assert len(state["calls"]) == 2


@pytest.mark.parametrize(
    "failure_mode,expected_status",
    [
        (("status", 400), 401),
        (("status", 401), 401),
        (("status", 500), 503),
        (("status", 503), 503),
        (("timeout", None), 503),
        (("bad_json", None), 503),
        (("claims", {**claims(A), "iss": "https://evil.example"}), 401),
        (("claims", {**claims(A), "aud": "wrong-channel"}), 401),
        (("claims", {**claims(A), "exp": int(NOW.timestamp())}), 401),
        (("claims", {**claims(A), "sub": "bad-sub"}), 401),
        (("claims", {"iss": "https://access.line.me", "aud": CHANNEL, "exp": "bad"}), 503),
    ],
)
def test_failures_are_never_cached_and_recovery_verifies_again(web, failure_mode, expected_status):
    client, _, state = web
    kind, payload = failure_mode
    if kind == "status":
        state["response"] = httpx.Response(payload, json={"error": "fail"})
    elif kind == "timeout":
        state["exception"] = httpx.ReadTimeout("timeout")
    elif kind == "bad_json":
        state["response"] = httpx.Response(200, content=b"{not-json")
    else:
        state["response"] = httpx.Response(200, json=payload)

    failed = client.get(PATHS[0], headers=headers(TOKEN_A))
    assert failed.status_code == expected_status
    assert len(state["calls"]) == 1
    assert len(app_module.app.state.webapp_verify_cache) == 0

    # Clear failure: next request must hit LINE and succeed, then hit cache on the 3rd request.
    state["response"] = None
    state["exception"] = None
    ok1 = client.get(PATHS[0], headers=headers(TOKEN_A))
    ok2 = client.get(PATHS[0], headers=headers(TOKEN_A))
    assert ok1.status_code == 200 and ok2.status_code == 200
    assert len(state["calls"]) == 2
    assert len(app_module.app.state.webapp_verify_cache) == 1


def test_prechecks_and_query_validation_still_run_when_token_is_cached(web, monkeypatch):
    client, _, state = web
    # Prime cache for TOKEN_A on both verified_owner and owner_with_query routes.
    assert client.get("/api/me/summary", headers=headers(TOKEN_A)).status_code == 200
    assert client.get(QUERY_PATHS[0], headers=headers(TOKEN_A)).status_code == 200
    assert len(state["calls"]) == 1
    state["sql"].clear()

    # Query validation still rejects 400 on cache hits without touching SQL or LINE.
    for bad_query in (
        "/api/me/summary?extra=1",
        f"/api/me/summary?line_user_id={B}",
        "/api/me/transactions/recent?limit=1",
        "/api/me/transactions?month=bad",
        "/api/me/transactions?month=2026-10&month=2026-10",
        f"/api/me/transactions?month=2026-10&owner={B}",
        "/api/me/analytics/categories",
    ):
        resp = client.get(bad_query, headers=headers(TOKEN_A))
        assert resp.status_code == 400
        assert resp.json()["code"] == "INVALID_REQUEST"
        assert_secure(resp)
    assert len(state["calls"]) == 1
    assert state["sql"] == []

    # Duplicate Authorization header and malformed token checks still reject 401 before cache lookup.
    dup = client.get(
        "/api/me/summary",
        headers=[("Authorization", f"Bearer {TOKEN_A}"), ("Authorization", f"Bearer {TOKEN_A}")],
    )
    assert dup.status_code == 401
    bad_shape = client.get("/api/me/summary", headers={"Authorization": "Bearer not-a-jwt"})
    assert bad_shape.status_code == 401
    assert len(state["calls"]) == 1
    assert state["sql"] == []

    # require_webapp still runs before cache lookup.
    monkeypatch.setattr(
        app_module.app.state,
        "webapp_config",
        auth.WebAppConfig(False, LIFF_ID, CHANNEL),
    )
    disabled = client.get("/api/me/summary", headers=headers(TOKEN_A))
    assert disabled.status_code == 503
    assert disabled.json()["code"] == "WEBAPP_UNAVAILABLE"
    assert len(state["calls"]) == 1


def test_lru_eviction_bounded_at_1024_and_refreshes_recency_on_hit(web):
    client, _, state = web
    assert auth.VERIFY_CACHE_MAX_SIZE == 1024

    tokens = [_signed_token(A, i) for i in range(auth.VERIFY_CACHE_MAX_SIZE + 5)]
    for tok in tokens[: auth.VERIFY_CACHE_MAX_SIZE]:
        assert client.get(PATHS[0], headers=headers(tok)).status_code == 200

    cache = app_module.app.state.webapp_verify_cache
    assert len(cache) == 1024
    assert len(state["calls"]) == 1024

    # Touch tokens[0] so it moves to MRU; tokens[1] becomes LRU.
    assert client.get(PATHS[0], headers=headers(tokens[0])).status_code == 200
    assert len(state["calls"]) == 1024

    # Insert 1 new token -> evicts tokens[1], keeps tokens[0], stays bounded at 1024.
    assert client.get(PATHS[0], headers=headers(tokens[1024])).status_code == 200
    assert len(cache) == 1024
    assert len(state["calls"]) == 1025

    # tokens[0] is still a hit (no new call); tokens[1] was evicted so it misses (new call).
    assert client.get(PATHS[0], headers=headers(tokens[0])).status_code == 200
    assert len(state["calls"]) == 1025
    assert client.get(PATHS[0], headers=headers(tokens[1])).status_code == 200
    assert len(state["calls"]) == 1026
    assert len(cache) == 1024


def test_lifespan_creates_fresh_cache_per_app_start(web):
    client, _, _ = web
    assert client.get(PATHS[0], headers=headers(TOKEN_A)).status_code == 200
    first_cache = app_module.app.state.webapp_verify_cache
    assert len(first_cache) == 1

    with TestClient(app_module.app):
        second_cache = app_module.app.state.webapp_verify_cache
        assert second_cache is not first_cache
        assert len(second_cache) == 0
