"""The webhook reply cache lives only until LINE accepts the reply."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

import app as app_module
from line_api import LineTransportError
from line_fakes import LineRecorder
from models import ProcessedWebhookEvent, Transaction
from repository import mark_webhook_processed
from test_webhook import _post_text, webhook_client  # noqa: F401 - pytest fixture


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
