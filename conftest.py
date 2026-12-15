"""Shared pytest setup."""

import pytest

import app as app_module


@pytest.fixture(autouse=True)
def _no_loading_pause(monkeypatch):
    """The webhook holds replies so "..." is visible; tests don't need to wait."""

    monkeypatch.setattr(app_module, "LOADING_MIN_SECONDS", 0)


@pytest.fixture(autouse=True)
def _retention_purge_not_due(monkeypatch):
    """Tests use fixed dates, so the wall-clock purge must not run by surprise.

    Retention tests set ``_last_purge_at`` back to None to opt in.
    """

    monkeypatch.setattr(app_module, "_last_purge_at", float("inf"))


@pytest.fixture(autouse=True)
def _no_hosting_env(monkeypatch):
    """A developer's shell or .env must not switch tests to another host's behaviour."""

    for name in ("PUBLIC_BASE_URL", "VERCEL", "CRON_SECRET", "TRIPFUND_LIFF_ID"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def _no_sheets_env(monkeypatch):
    """A real service account in .env must never make a test call Google; Sheets tests use a fake."""

    monkeypatch.delenv("GOOGLE_SERVICE_ACCOUNT_JSON", raising=False)


@pytest.fixture(autouse=True)
def _no_ai_env(monkeypatch):
    """A real ANTHROPIC_API_KEY in .env must never make a test call the real API.

    AI tests opt in explicitly and always inject a fake client.
    """

    for name in (
        "AI_PARSER_ENABLED",
        "ANTHROPIC_API_KEY",
        "AI_API_KEY",
        "AI_BASE_URL",
        "AI_MODEL",
        "AI_TIMEOUT_SECONDS",
        "AI_DAILY_LIMIT_PER_USER",
        "AI_MONTHLY_LIMIT_GLOBAL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(app_module, "AI_CLIENT", None)
