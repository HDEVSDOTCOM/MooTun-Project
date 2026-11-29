"""The webhook reply cache lives only until LINE accepts the reply, and expired
dedupe rows and export capabilities are purged."""

import logging
import time
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import app as app_module
from database import configure_database, init_db
from line_api import LineTransportError
from line_fakes import LineRecorder
from models import ExportToken, ProcessedWebhookEvent, Transaction
from repository import PurgeResult, mark_webhook_processed, purge_expired_records
from test_webhook import _post_text, webhook_client  # noqa: F401 - pytest fixture

NOW = datetime(2026, 9, 20, 12, 0, tzinfo=timezone.utc)
TICK = timedelta(microseconds=1)
BANGKOK = timezone(timedelta(hours=7))


@pytest.fixture()
def retention_engine(tmp_path):
    engine = configure_database(f"sqlite:///{tmp_path / 'retention-test.db'}")
    init_db(engine)
    yield engine
    engine.dispose()


def _event(event_id: str, processed_at: datetime, *, sent: bool, cached: bool = False):
    return ProcessedWebhookEvent(
        webhook_event_id=event_id,
        processed_at=processed_at,
        reply_sent=sent,
        response_text="บันทึกรายจ่าย 50 บาท" if cached else None,
        response_messages='[{"type": "text", "text": "x"}]' if cached else None,
    )


def _token(name: str, expires_at: datetime):
    return ExportToken(
        token_hash=name.ljust(64, "0"),
        line_user_id="U-alice",
        created_at=expires_at - timedelta(minutes=10),
        expires_at=expires_at,
    )


def _seed(engine, *rows) -> None:
    with Session(engine) as session:
        session.add_all(rows)
        session.commit()


def _event_ids(engine) -> set[str]:
    with Session(engine) as session:
        return set(session.scalars(select(ProcessedWebhookEvent.webhook_event_id)))


def _token_names(engine) -> set[str]:
    with Session(engine) as session:
        return {value.rstrip("0") for value in session.scalars(select(ExportToken.token_hash))}


def _purge(engine, now: datetime = NOW, **kwargs) -> PurgeResult:
    with Session(engine) as session:
        result = purge_expired_records(session, now, **kwargs)
        session.commit()
        return result


def _seed_expired(engine) -> None:
    """Rows that are stale against the real clock, which the app purges with."""

    real_now = datetime.now(timezone.utc)
    _seed(
        engine,
        _event("old-sent", real_now - timedelta(days=15), sent=True),
        _event("old-unsent", real_now - timedelta(days=15), sent=False, cached=True),
        _token("dead", real_now - timedelta(seconds=1)),
        _token("live", real_now + timedelta(minutes=10)),
    )


def test_purge_removes_only_sent_events_older_than_the_ttl(retention_engine):
    cutoff = NOW - timedelta(days=14)
    _seed(
        retention_engine,
        _event("sent-old", cutoff - TICK, sent=True),
        _event("sent-at-cutoff", cutoff, sent=True),
        _event("sent-recent", NOW, sent=True),
        _event("unsent-old", cutoff - timedelta(days=365), sent=False, cached=True),
        _event("unsent-claimed-only", cutoff - TICK, sent=False),
    )

    assert _purge(retention_engine) == PurgeResult(1, 0, 0)

    assert _event_ids(retention_engine) == {
        "sent-at-cutoff",
        "sent-recent",
        "unsent-old",
        "unsent-claimed-only",
    }
    sent, text, messages_json = _cached(retention_engine, "unsent-old")
    assert sent is False and text and messages_json
    assert _purge(retention_engine) == PurgeResult(0, 0, 0)


def test_purge_honours_a_custom_ttl_and_rejects_a_non_positive_one(retention_engine):
    _seed(retention_engine, _event("two-days", NOW - timedelta(days=2), sent=True))

    for ttl in (0, -1):
        with pytest.raises(ValueError):
            _purge(retention_engine, webhook_ttl_days=ttl)
    assert _purge(retention_engine) == PurgeResult(0, 0, 0)
    assert _purge(retention_engine, webhook_ttl_days=1) == PurgeResult(1, 0, 0)
    assert _event_ids(retention_engine) == set()


@pytest.mark.parametrize(
    "now",
    [NOW, NOW.replace(tzinfo=None), NOW.astimezone(BANGKOK)],
    ids=["utc", "naive-is-utc", "bangkok"],
)
def test_purge_removes_expired_export_tokens_only(retention_engine, now):
    _seed(
        retention_engine,
        _token("past", NOW - timedelta(days=1)),
        _token("exact", NOW),
        _token("live", NOW + TICK),
    )

    assert _purge(retention_engine, now) == PurgeResult(0, 2, 0)
    assert _token_names(retention_engine) == {"live"}


def test_purge_empties_leftover_cache_on_sent_events_but_not_unsent(retention_engine):
    _seed(
        retention_engine,
        _event("legacy-sent", NOW, sent=True, cached=True),
        _event("pending", NOW, sent=False, cached=True),
    )

    assert _purge(retention_engine) == PurgeResult(0, 0, 1)

    assert _cached(retention_engine, "legacy-sent") == (True, None, None)
    sent, text, messages_json = _cached(retention_engine, "pending")
    assert sent is False and text and messages_json


def test_purge_works_with_rows_already_loaded_and_leaves_commit_to_caller(retention_engine):
    _seed(
        retention_engine,
        _event("sent-old", NOW - timedelta(days=30), sent=True),
        _token("past", NOW - timedelta(days=1)),
    )

    with Session(retention_engine) as session:
        loaded = [
            *session.scalars(select(ProcessedWebhookEvent)),
            *session.scalars(select(ExportToken)),
        ]
        assert len(loaded) == 2
        assert purge_expired_records(session, NOW) == PurgeResult(1, 1, 0)
        session.rollback()

    assert _event_ids(retention_engine) == {"sent-old"}
    assert _token_names(retention_engine) == {"past"}


def test_startup_purges_expired_records(retention_engine, monkeypatch):
    _seed_expired(retention_engine)
    monkeypatch.setattr(app_module, "_last_purge_at", None)

    with TestClient(app_module.app):
        pass

    assert _event_ids(retention_engine) == {"old-unsent"}
    assert _token_names(retention_engine) == {"live"}


def test_webhook_purges_after_the_reply_at_most_once_per_interval(
    webhook_client, monkeypatch  # noqa: F811
):
    client, engine, replies = webhook_client
    _seed_expired(engine)
    replies_at_purge: list[int] = []
    real_purge = app_module.purge_expired_records

    def spy(session, now):
        replies_at_purge.append(len(replies))
        return real_purge(session, now)

    monkeypatch.setattr(app_module, "purge_expired_records", spy)
    monkeypatch.setattr(app_module, "_last_purge_at", None)

    assert _post_text(client, "evt-1", "U-alice", "จ่าย 50 อาหาร").status_code == 200
    assert replies_at_purge == [1]
    assert _event_ids(engine) == {"old-unsent", "evt-1"}
    assert _token_names(engine) == {"live"}

    assert _post_text(client, "evt-2", "U-alice", "จ่าย 50 อาหาร").status_code == 200
    assert replies_at_purge == [1]

    monkeypatch.setattr(
        app_module,
        "_last_purge_at",
        time.monotonic() - app_module.PURGE_INTERVAL_SECONDS - 1,
    )
    assert _post_text(client, "evt-3", "U-alice", "จ่าย 50 อาหาร").status_code == 200
    assert replies_at_purge == [1, 3]
    assert _transaction_count(engine) == 3


def test_unsigned_webhook_never_triggers_a_purge(webhook_client, monkeypatch):  # noqa: F811
    client, engine, _ = webhook_client
    _seed_expired(engine)
    monkeypatch.setattr(app_module, "_last_purge_at", None)

    response = client.post(
        "/webhook", content=b'{"events": []}', headers={"x-line-signature": "invalid"}
    )

    assert response.status_code == 400
    assert "old-sent" in _event_ids(engine)
    assert _token_names(engine) == {"dead", "live"}


def test_purge_failure_is_logged_without_details_and_never_breaks_the_webhook(
    webhook_client, monkeypatch, caplog  # noqa: F811
):
    client, engine, replies = webhook_client
    calls: list[int] = []

    def broken(session, now):
        calls.append(1)
        raise RuntimeError("private-detail")

    monkeypatch.setattr(app_module, "purge_expired_records", broken)
    monkeypatch.setattr(app_module, "_last_purge_at", None)

    with caplog.at_level(logging.WARNING):
        for event_id in ("evt-1", "evt-2"):
            assert _post_text(client, event_id, "U-alice", "จ่าย 50 อาหาร").status_code == 200

    assert len(replies) == 2
    assert _transaction_count(engine) == 2
    assert calls == [1]  # a failure is not retried on every request
    assert "Retention purge failed: RuntimeError" in caplog.text
    assert "private-detail" not in caplog.text


def _cached(engine, event_id: str) -> tuple[bool, str | None, str | None]:
    with Session(engine) as session:
        event = session.get(ProcessedWebhookEvent, event_id)
        return event.reply_sent, event.response_text, event.response_messages


def _transaction_count(engine) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count(Transaction.id)))


def test_unsent_reply_stays_cached_replays_once_then_is_cleared(
    webhook_client, monkeypatch  # noqa: F811
):
    client, engine, replies = webhook_client
    recorder = LineRecorder(
        replies, fail_times=1, error=LineTransportError("x")
    ).install(monkeypatch, app_module)

    assert _post_text(client, "evt-retry", "U-alice", "จ่าย 50 อาหาร").status_code == 502
    sent, text, messages_json = _cached(engine, "evt-retry")
    assert sent is False
    assert text
    assert messages_json
    assert replies == []
    assert _transaction_count(engine) == 1

    assert _post_text(client, "evt-retry", "U-alice", "จ่าย 50 อาหาร").status_code == 200
    # The redelivery replays the cached reply instead of handling the text again.
    assert recorder.attempts[1] == recorder.attempts[0]
    assert len(replies) == 1
    assert _cached(engine, "evt-retry") == (True, None, None)
    assert _transaction_count(engine) == 1


def test_sent_reply_leaves_no_content_and_redelivery_is_skipped(
    webhook_client, monkeypatch  # noqa: F811
):
    client, engine, replies = webhook_client
    recorder = LineRecorder(replies).install(monkeypatch, app_module)

    assert _post_text(client, "evt-sent", "U-alice", "จ่าย 50 อาหาร").status_code == 200
    assert _cached(engine, "evt-sent") == (True, None, None)

    assert _post_text(client, "evt-sent", "U-alice", "จ่าย 50 อาหาร").status_code == 200

    assert len(recorder.attempts) == 1
    assert _cached(engine, "evt-sent") == (True, None, None)
    assert _transaction_count(engine) == 1
    # The emptied row is still the dedupe record.
    with Session(engine) as session:
        assert mark_webhook_processed("evt-sent", session=session) is False
