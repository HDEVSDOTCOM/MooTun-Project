"""Hosting outside Render: PUBLIC_BASE_URL, Vercel-only purge behaviour, and the cron route."""

import logging

import httpx
import pytest
from fastapi.testclient import TestClient

import app as app_module
from test_privacy_retention import (  # noqa: F401 - pytest fixture
    _event_ids,
    _seed_expired,
    _token_names,
    retention_engine,
)
from test_webhook import _post_text, webhook_client  # noqa: F401 - pytest fixture
from webapp_auth import export_base_url

SECRET = "cron-secret-for-tests"


def _production(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    for name in ("LINE_CHANNEL_SECRET", "LINE_CHANNEL_ACCESS_TOKEN", "DATABASE_URL"):
        monkeypatch.setenv(name, "test-placeholder")
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    monkeypatch.setattr(app_module, "init_db", lambda: None)


def test_public_base_url_wins_over_render_url(monkeypatch):
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://old.onrender.com")
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://mootoon.vercel.app/")

    assert export_base_url() == "https://mootoon.vercel.app"


def test_render_url_is_the_fallback(monkeypatch):
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://old.onrender.com")

    assert export_base_url() == "https://old.onrender.com"


def test_invalid_public_base_url_is_named_in_the_error(monkeypatch):
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://old.onrender.com")
    monkeypatch.setenv("PUBLIC_BASE_URL", "http://mootoon.vercel.app")

    with pytest.raises(RuntimeError, match="PUBLIC_BASE_URL"):
        export_base_url()


def test_production_starts_with_only_public_base_url(monkeypatch):
    _production(monkeypatch)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://mootoon.vercel.app")

    with TestClient(app_module.app):
        assert app_module._export_base_url() == "https://mootoon.vercel.app"


def test_production_without_any_base_url_names_both(monkeypatch):
    _production(monkeypatch)

    with pytest.raises(RuntimeError, match="PUBLIC_BASE_URL or RENDER_EXTERNAL_URL"):
        with TestClient(app_module.app):
            pass


def test_vercel_startup_leaves_purging_to_the_cron(retention_engine, monkeypatch):  # noqa: F811
    _seed_expired(retention_engine)
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setattr(app_module, "_last_purge_at", None)

    with TestClient(app_module.app):
        pass

    assert "old-sent" in _event_ids(retention_engine)
    assert _token_names(retention_engine) == {"dead", "live"}


def test_vercel_webhook_schedules_no_purge(webhook_client, monkeypatch):  # noqa: F811
    client, engine, _ = webhook_client
    _seed_expired(engine)
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setattr(app_module, "_last_purge_at", None)

    assert _post_text(client, "evt-1", "U-alice", "จ่าย 50 อาหาร").status_code == 200

    assert "old-sent" in _event_ids(engine)
    assert _token_names(engine) == {"dead", "live"}


def test_purge_route_is_hidden_without_a_cron_secret(retention_engine):  # noqa: F811
    _seed_expired(retention_engine)

    with TestClient(app_module.app) as client:
        response = client.get("/internal/purge", headers={"Authorization": "Bearer "})

    assert response.status_code == 404
    assert "old-sent" in _event_ids(retention_engine)


@pytest.mark.parametrize(
    "header",
    [None, "", SECRET, f"Bearer {SECRET}x", f"bearer {SECRET}", f"Bearer  {SECRET}"],
)
def test_purge_route_rejects_a_wrong_secret(retention_engine, monkeypatch, header):  # noqa: F811
    _seed_expired(retention_engine)
    monkeypatch.setenv("CRON_SECRET", SECRET)
    headers = {} if header is None else {"Authorization": header}

    with TestClient(app_module.app) as client:
        response = client.get("/internal/purge", headers=headers)

    assert response.status_code == 401
    assert "old-sent" in _event_ids(retention_engine)


def test_purge_route_purges_with_the_cron_secret(retention_engine, monkeypatch):  # noqa: F811
    _seed_expired(retention_engine)
    monkeypatch.setenv("CRON_SECRET", SECRET)
    monkeypatch.setenv("VERCEL", "1")

    with TestClient(app_module.app) as client:
        response = client.get("/internal/purge", headers={"Authorization": f"Bearer {SECRET}"})

    assert response.status_code == 204
    assert _event_ids(retention_engine) == {"old-unsent"}
    assert _token_names(retention_engine) == {"live"}


def test_purge_route_failure_returns_503_without_details(
    retention_engine, monkeypatch, caplog  # noqa: F811
):
    monkeypatch.setenv("CRON_SECRET", SECRET)

    def broken(session, now):
        raise RuntimeError("postgres://user:secret@host/db exploded")

    monkeypatch.setattr(app_module, "purge_expired_records", broken)

    with TestClient(app_module.app) as client:
        response = client.get("/internal/purge", headers={"Authorization": f"Bearer {SECRET}"})

    assert response.status_code == 503
    assert "secret@host" not in response.text
    assert "secret@host" not in caplog.text


PING_URL = "https://hc-ping.com/test-check-uuid"


@pytest.fixture
def ping_requests(monkeypatch):
    """Route the purge monitor's outbound pings to a recorder instead of the network."""

    seen: list[str] = []
    state = {"fail": False}
    real_client = httpx.AsyncClient

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if state["fail"]:
            raise httpx.ConnectError("monitor down", request=request)
        return httpx.Response(200, text="OK")

    def fake_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(app_module.httpx, "AsyncClient", fake_client)
    return seen, state


def test_purge_pings_the_monitor_on_success(retention_engine, monkeypatch, ping_requests):  # noqa: F811
    seen, _ = ping_requests
    monkeypatch.setenv("CRON_SECRET", SECRET)
    monkeypatch.setenv("PURGE_PING_URL", PING_URL)

    with TestClient(app_module.app) as client:
        response = client.get("/internal/purge", headers={"Authorization": f"Bearer {SECRET}"})

    assert response.status_code == 204
    assert seen == [PING_URL]


def test_ping_url_never_reaches_the_logs(retention_engine, monkeypatch, ping_requests, caplog):  # noqa: F811
    seen, _ = ping_requests
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv("CRON_SECRET", SECRET)
    monkeypatch.setenv("PURGE_PING_URL", PING_URL)

    with TestClient(app_module.app) as client:
        client.get("/internal/purge", headers={"Authorization": f"Bearer {SECRET}"})

    assert seen == [PING_URL]
    assert "test-check-uuid" not in caplog.text


def test_purge_failure_pings_the_fail_url(retention_engine, monkeypatch, ping_requests):  # noqa: F811
    seen, _ = ping_requests
    monkeypatch.setenv("CRON_SECRET", SECRET)
    monkeypatch.setenv("PURGE_PING_URL", PING_URL + "/")

    def broken(session, now):
        raise RuntimeError("db down")

    monkeypatch.setattr(app_module, "purge_expired_records", broken)

    with TestClient(app_module.app) as client:
        response = client.get("/internal/purge", headers={"Authorization": f"Bearer {SECRET}"})

    assert response.status_code == 503
    assert seen == [PING_URL + "/fail"]


def test_monitor_outage_does_not_fail_the_purge(
    retention_engine, monkeypatch, ping_requests, caplog  # noqa: F811
):
    seen, state = ping_requests
    state["fail"] = True
    monkeypatch.setenv("CRON_SECRET", SECRET)
    monkeypatch.setenv("PURGE_PING_URL", PING_URL)

    with TestClient(app_module.app) as client:
        response = client.get("/internal/purge", headers={"Authorization": f"Bearer {SECRET}"})

    assert response.status_code == 204
    assert seen == [PING_URL]
    assert "test-check-uuid" not in caplog.text


@pytest.mark.parametrize("ping_url", [None, "", "http://hc-ping.com/plain-http"])
def test_purge_sends_no_ping_without_an_https_url(
    retention_engine, monkeypatch, ping_requests, ping_url  # noqa: F811
):
    seen, _ = ping_requests
    monkeypatch.setenv("CRON_SECRET", SECRET)
    if ping_url is None:
        monkeypatch.delenv("PURGE_PING_URL", raising=False)
    else:
        monkeypatch.setenv("PURGE_PING_URL", ping_url)

    with TestClient(app_module.app) as client:
        response = client.get("/internal/purge", headers={"Authorization": f"Bearer {SECRET}"})

    assert response.status_code == 204
    assert seen == []


def test_rejected_purge_sends_no_ping(retention_engine, monkeypatch, ping_requests):  # noqa: F811
    seen, _ = ping_requests
    monkeypatch.setenv("CRON_SECRET", SECRET)
    monkeypatch.setenv("PURGE_PING_URL", PING_URL)

    with TestClient(app_module.app) as client:
        response = client.get("/internal/purge", headers={"Authorization": "Bearer wrong"})

    assert response.status_code == 401
    assert seen == []


def test_init_db_acquires_advisory_lock_on_postgresql(monkeypatch):
    import contextlib
    import types

    import database

    events: list[str] = []

    class FakeConn:
        dialect = types.SimpleNamespace(name="postgresql")

        def execute(self, stmt, params=None):
            events.append(f"exec:{stmt}:{params}")

    fake_conn = FakeConn()

    class FakeEngine:
        dialect = types.SimpleNamespace(name="postgresql")

        @contextlib.contextmanager
        def begin(self):
            events.append("begin")
            yield fake_conn
            events.append("commit")

    monkeypatch.setattr(
        database.Base.metadata,
        "create_all",
        lambda bind: events.append(f"create_all:{bind is fake_conn}"),
    )
    for name in (
        "_upgrade_webhook_event_table",
        "_upgrade_pending_transaction_table",
        "_upgrade_pending_action_table",
        "_upgrade_transaction_table",
        "_upgrade_ai_consent_table",
    ):
        monkeypatch.setattr(database, name, lambda bind, n=name: events.append(f"{n}:{bind is fake_conn}"))

    database.init_db(FakeEngine())

    assert events[0] == "begin"
    assert events[1] == f"exec:SELECT pg_advisory_xact_lock(:key):{{'key': {database._INIT_DB_LOCK_KEY}}}"
    assert events[2] == "create_all:True"
    assert events[-1] == "commit"
