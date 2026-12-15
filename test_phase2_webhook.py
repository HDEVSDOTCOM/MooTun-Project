"""Phase 2 webhook tests: threadpool DB execution and per-event reply error isolation."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import threading
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event as sa_event, func, select
from sqlalchemy.orm import Session

import app as app_module
from database import configure_database
from line_api import (
    LineConfigurationError,
    LinePayloadError,
    LineRequestError,
    LineTransportError,
)
from line_fakes import LineRecorder, visible_text
from models import ProcessedWebhookEvent, Transaction

SECRET = "phase2-webhook-secret"
# 2026-11-01 10:00:00+07:00 -> 2026-11-01 03:00:00Z
EVENT_TS = int(datetime(2026, 11, 1, 3, 0, tzinfo=timezone.utc).timestamp() * 1000)


def _signed_body(payload: object) -> tuple[bytes, dict[str, str]]:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    signature = base64.b64encode(
        hmac.new(SECRET.encode(), body, hashlib.sha256).digest()
    ).decode()
    return body, {
        "content-type": "application/json",
        "x-line-signature": signature,
    }


def _text_event(
    event_id: str,
    user_id: str,
    text: str,
    *,
    timestamp: int = EVENT_TS,
) -> dict[str, object]:
    return {
        "type": "message",
        "webhookEventId": event_id,
        "timestamp": timestamp,
        "replyToken": f"reply-{event_id}",
        "source": {"type": "user", "userId": user_id},
        "message": {"type": "text", "id": f"message-{event_id}", "text": text},
    }


def _follow_event(
    event_id: str,
    user_id: str,
    *,
    timestamp: int = EVENT_TS,
) -> dict[str, object]:
    return {
        "type": "follow",
        "webhookEventId": event_id,
        "timestamp": timestamp,
        "replyToken": f"reply-{event_id}",
        "source": {"type": "user", "userId": user_id},
    }


def _postback_event(
    event_id: str,
    user_id: str,
    data: str,
    *,
    timestamp: int = EVENT_TS,
) -> dict[str, object]:
    return {
        "type": "postback",
        "webhookEventId": event_id,
        "timestamp": timestamp,
        "replyToken": f"reply-{event_id}",
        "source": {"type": "user", "userId": user_id},
        "postback": {"data": data},
    }


def _event_state(engine, event_id: str) -> tuple[bool, str | None, str | None] | None:
    with Session(engine) as session:
        row = session.get(ProcessedWebhookEvent, event_id)
        if row is None:
            return None
        return row.reply_sent, row.response_text, row.response_messages


@pytest.fixture()
def webhook_bot(tmp_path, monkeypatch):
    engine = configure_database(f"sqlite:///{tmp_path / 'phase2-webhook.db'}")
    replies: list[tuple[str, str, str]] = []
    monkeypatch.setattr(app_module, "LINE_CHANNEL_SECRET", SECRET)
    monkeypatch.setattr(app_module, "LINE_CHANNEL_ACCESS_TOKEN", "test-access-token")
    monkeypatch.setenv("MINIAPP_DEVELOPING_LIFF_ID", "123-abc")
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    line = LineRecorder(replies).install(monkeypatch, app_module)

    with TestClient(app_module.app) as client:
        yield client, engine, replies, line
    engine.dispose()


def test_bad_signature_writes_nothing_and_skips_db_helpers(webhook_bot, monkeypatch):
    client, engine, replies, line = webhook_bot
    sql_calls: list[str] = []

    def record_sql(connection, cursor, statement, params, context, many):
        sql_calls.append(statement)

    def forbidden(*args, **kwargs):
        raise AssertionError("DB helper must not run when signature is invalid")

    monkeypatch.setattr(app_module, "_webhook_event_seen", forbidden)
    monkeypatch.setattr(app_module, "_process_webhook_event", forbidden)
    monkeypatch.setattr(app_module, "_finalize_webhook_replied", forbidden)

    payload = {
        "events": [
            _text_event("evt-bad-1", "U-alice", "กะเพรา 50"),
            _text_event("evt-bad-2", "U-bob", "ชาไทย 45"),
        ]
    }
    body, headers = _signed_body(payload)
    headers["x-line-signature"] = "invalid-signature"

    sa_event.listen(engine, "before_cursor_execute", record_sql)
    try:
        missing_sig = client.post("/webhook", content=body, headers={"content-type": "application/json"})
        wrong_sig = client.post("/webhook", content=body, headers=headers)
    finally:
        sa_event.remove(engine, "before_cursor_execute", record_sql)

    assert missing_sig.status_code == 400
    assert wrong_sig.status_code == 400
    assert sql_calls == []
    assert replies == []
    assert line.loading == []

    with Session(engine) as session:
        assert session.scalar(select(func.count(Transaction.id))) == 0
        assert session.scalar(select(func.count(ProcessedWebhookEvent.webhook_event_id))) == 0


def test_db_helpers_and_sql_run_off_event_loop_thread(webhook_bot, monkeypatch):
    client, engine, replies, _ = webhook_bot
    loop_threads: list[int] = []
    helper_threads: list[tuple[str, int]] = []
    sql_threads: list[int] = []

    real_seen = app_module._webhook_event_seen
    real_process = app_module._process_webhook_event
    real_finalize = app_module._finalize_webhook_replied
    real_send_reply = app_module._send_reply

    def wrapped_seen(event_id: str) -> bool:
        with pytest.raises(RuntimeError):
            asyncio.get_running_loop()
        helper_threads.append(("seen", threading.get_ident()))
        return real_seen(event_id)

    def wrapped_process(*args, **kwargs):
        with pytest.raises(RuntimeError):
            asyncio.get_running_loop()
        helper_threads.append(("process", threading.get_ident()))
        return real_process(*args, **kwargs)

    def wrapped_finalize(event_id: str) -> None:
        with pytest.raises(RuntimeError):
            asyncio.get_running_loop()
        helper_threads.append(("finalize", threading.get_ident()))
        real_finalize(event_id)

    async def wrapped_send_reply(reply_token: str, messages: list[dict]) -> None:
        assert asyncio.get_running_loop() is not None
        loop_threads.append(threading.get_ident())
        await real_send_reply(reply_token, messages)

    def record_sql_thread(connection, cursor, statement, params, context, many):
        sql_threads.append(threading.get_ident())

    monkeypatch.setattr(app_module, "_webhook_event_seen", wrapped_seen)
    monkeypatch.setattr(app_module, "_process_webhook_event", wrapped_process)
    monkeypatch.setattr(app_module, "_finalize_webhook_replied", wrapped_finalize)
    monkeypatch.setattr(app_module, "_send_reply", wrapped_send_reply)

    body, headers = _signed_body(
        {
            "events": [
                _text_event("evt-tp-1", "U-alice", "กะเพรา 50"),
                _follow_event("evt-tp-2", "U-bob"),
                _postback_event("evt-tp-3", "U-alice", "a=help&t=expense"),
            ]
        }
    )

    sa_event.listen(engine, "before_cursor_execute", record_sql_thread)
    try:
        response = client.post("/webhook", content=body, headers=headers)
    finally:
        sa_event.remove(engine, "before_cursor_execute", record_sql_thread)

    assert response.status_code == 200
    assert len(replies) == 3
    assert len(loop_threads) == 3
    event_loop_tid = loop_threads[0]
    assert set(loop_threads) == {event_loop_tid}

    names = [name for name, _ in helper_threads]
    assert names.count("seen") == 3  # every first-seen event may start the loading indicator
    assert names.count("process") == 3
    assert names.count("finalize") == 3

    assert all(tid != event_loop_tid for _, tid in helper_threads)
    assert sql_threads
    assert all(tid != event_loop_tid for tid in sql_threads)


def test_three_event_batch_with_expired_reply_token_returns_200_and_saves_all(
    webhook_bot, monkeypatch, caplog
):
    client, engine, replies, _ = webhook_bot
    attempts: list[str] = []

    async def send_with_middle_400(reply_token: str, messages: list[dict], token: str) -> None:
        attempts.append(reply_token)
        if reply_token == "reply-evt-exp-2":
            raise LineRequestError(400, "Invalid reply token")
        replies.append((reply_token, visible_text(messages), token))

    monkeypatch.setattr(app_module, "reply_messages", send_with_middle_400)

    batch = {
        "events": [
            _text_event("evt-exp-1", "U-alice", "กะเพรา 50"),
            _text_event("evt-exp-2", "U-alice", "ชาไทย 45"),
            _text_event("evt-exp-3", "U-bob", "วิน 20"),
        ]
    }
    body, headers = _signed_body(batch)

    with caplog.at_level(logging.WARNING):
        response = client.post("/webhook", content=body, headers=headers)

    assert response.status_code == 200
    assert attempts == ["reply-evt-exp-1", "reply-evt-exp-2", "reply-evt-exp-3"]
    assert [r[0] for r in replies] == ["reply-evt-exp-1", "reply-evt-exp-3"]

    # Logged with event id + exception class name, without leaking reply token or access token.
    assert "evt-exp-2" in caplog.text
    assert "LineRequestError" in caplog.text
    assert "reply-evt-exp-2" not in caplog.text
    assert "test-access-token" not in caplog.text

    with Session(engine) as session:
        rows = list(session.scalars(select(Transaction).order_by(Transaction.id)))
        assert [(r.line_user_id, r.description, r.amount_satang) for r in rows] == [
            ("U-alice", "กะเพรา", 5000),
            ("U-alice", "ชาไทย", 4500),
            ("U-bob", "วิน", 2000),
        ]

    # All three events are finalized with cleared reply caches so redelivery skips all three.
    assert _event_state(engine, "evt-exp-1") == (True, None, None)
    assert _event_state(engine, "evt-exp-2") == (True, None, None)
    assert _event_state(engine, "evt-exp-3") == (True, None, None)

    redelivery = client.post("/webhook", content=body, headers=headers)
    assert redelivery.status_code == 200
    assert len(attempts) == 3
    with Session(engine) as session:
        assert session.scalar(select(func.count(Transaction.id))) == 3


def test_transient_failure_on_first_event_processes_rest_returns_502_and_redelivers_only_unsent(
    webhook_bot, monkeypatch, caplog
):
    client, engine, replies, line = webhook_bot
    attempts: list[tuple[str, str]] = []
    fail_first = True

    async def send_flaky_first(reply_token: str, messages: list[dict], token: str) -> None:
        nonlocal fail_first
        text = visible_text(messages)
        attempts.append((reply_token, text))
        if reply_token == "reply-evt-tr-1" and fail_first:
            fail_first = False
            raise LineTransportError("temporary network failure")
        replies.append((reply_token, text, token))

    monkeypatch.setattr(app_module, "reply_messages", send_flaky_first)

    batch = {
        "events": [
            _text_event("evt-tr-1", "U-alice", "กะเพรา 50"),
            _text_event("evt-tr-2", "U-alice", "ชาไทย 45"),
            _text_event("evt-tr-3", "U-bob", "เงินเดือน 20000"),
        ]
    }
    body, headers = _signed_body(batch)

    with caplog.at_level(logging.ERROR):
        first = client.post("/webhook", content=body, headers=headers)

    assert first.status_code == 502
    assert [token for token, _ in attempts] == [
        "reply-evt-tr-1",
        "reply-evt-tr-2",
        "reply-evt-tr-3",
    ]
    assert [r[0] for r in replies] == ["reply-evt-tr-2", "reply-evt-tr-3"]
    assert "evt-tr-1" in caplog.text
    assert "LineTransportError" in caplog.text

    # First event keeps its cached reply and reply_sent=False; events 2 & 3 are finalized.
    sent_1, text_1, msgs_1 = _event_state(engine, "evt-tr-1")  # type: ignore[misc]
    assert sent_1 is False
    assert text_1 is not None
    assert msgs_1 is not None
    assert _event_state(engine, "evt-tr-2") == (True, None, None)
    assert _event_state(engine, "evt-tr-3") == (True, None, None)

    with Session(engine) as session:
        assert session.scalar(select(func.count(Transaction.id))) == 3

    # Prove redelivery uses the cached reply rather than re-running handle_text_message.
    def forbidden_handler(*args, **kwargs):
        raise AssertionError("handle_text_message must not re-run on redelivery")

    monkeypatch.setattr(app_module, "handle_text_message", forbidden_handler)
    line.loading.clear()

    redelivery = client.post("/webhook", content=body, headers=headers)
    assert redelivery.status_code == 200

    # Only evt-tr-1 was retried, with identical visible reply text, and loading was not re-triggered.
    assert len(attempts) == 4
    assert attempts[3] == attempts[0]
    assert [r[0] for r in replies] == ["reply-evt-tr-2", "reply-evt-tr-3", "reply-evt-tr-1"]
    assert line.loading == []

    assert _event_state(engine, "evt-tr-1") == (True, None, None)
    assert _event_state(engine, "evt-tr-2") == (True, None, None)
    assert _event_state(engine, "evt-tr-3") == (True, None, None)
    with Session(engine) as session:
        assert session.scalar(select(func.count(Transaction.id))) == 3


@pytest.mark.parametrize(
    "retryable_error",
    [
        LineRequestError(429, "Too Many Requests"),
        LineRequestError(500, "Internal Server Error"),
        LineRequestError(503, "Service Unavailable"),
        LineConfigurationError("missing token"),
        LinePayloadError("invalid payload"),
    ],
)
def test_non_400_line_api_errors_isolate_per_event_and_return_502(
    webhook_bot, monkeypatch, retryable_error
):
    client, engine, replies, _ = webhook_bot
    failed_once = False

    async def send_error_then_ok(reply_token: str, messages: list[dict], token: str) -> None:
        nonlocal failed_once
        if reply_token == "reply-evt-err-1" and not failed_once:
            failed_once = True
            raise retryable_error
        replies.append((reply_token, visible_text(messages), token))

    monkeypatch.setattr(app_module, "reply_messages", send_error_then_ok)

    batch = {
        "events": [
            _text_event("evt-err-1", "U-alice", "ข้าว 60"),
            _text_event("evt-err-2", "U-alice", "กาแฟ 45"),
        ]
    }
    body, headers = _signed_body(batch)

    first = client.post("/webhook", content=body, headers=headers)
    assert first.status_code == 502
    assert [r[0] for r in replies] == ["reply-evt-err-2"]

    sent_1, text_1, _ = _event_state(engine, "evt-err-1")  # type: ignore[misc]
    assert sent_1 is False and text_1 is not None
    assert _event_state(engine, "evt-err-2") == (True, None, None)

    second = client.post("/webhook", content=body, headers=headers)
    assert second.status_code == 200
    assert [r[0] for r in replies] == ["reply-evt-err-2", "reply-evt-err-1"]
    assert _event_state(engine, "evt-err-1") == (True, None, None)
    with Session(engine) as session:
        assert session.scalar(select(func.count(Transaction.id))) == 2


def test_mixed_400_expired_token_and_transient_error_in_same_batch(webhook_bot, monkeypatch):
    client, engine, replies, _ = webhook_bot
    attempts: list[str] = []
    fail_transient = True

    async def send_mixed(reply_token: str, messages: list[dict], token: str) -> None:
        nonlocal fail_transient
        attempts.append(reply_token)
        if reply_token == "reply-evt-mix-1":
            raise LineRequestError(400, "Invalid reply token")
        if reply_token == "reply-evt-mix-2" and fail_transient:
            fail_transient = False
            raise LineRequestError(503, "Service Unavailable")
        replies.append((reply_token, visible_text(messages), token))

    monkeypatch.setattr(app_module, "reply_messages", send_mixed)

    batch = {
        "events": [
            _text_event("evt-mix-1", "U-alice", "กะเพรา 50"),
            _text_event("evt-mix-2", "U-alice", "ชาไทย 45"),
            _text_event("evt-mix-3", "U-alice", "วิน 20"),
        ]
    }
    body, headers = _signed_body(batch)

    first = client.post("/webhook", content=body, headers=headers)
    assert first.status_code == 502
    assert attempts == ["reply-evt-mix-1", "reply-evt-mix-2", "reply-evt-mix-3"]
    assert [r[0] for r in replies] == ["reply-evt-mix-3"]

    # 400 is marked replied immediately; 503 stays unsent; ok is marked replied.
    assert _event_state(engine, "evt-mix-1") == (True, None, None)
    sent_2, text_2, _ = _event_state(engine, "evt-mix-2")  # type: ignore[misc]
    assert sent_2 is False and text_2 is not None
    assert _event_state(engine, "evt-mix-3") == (True, None, None)

    redelivery = client.post("/webhook", content=body, headers=headers)
    assert redelivery.status_code == 200
    # Only evt-mix-2 is retried on redelivery; evt-mix-1 (400) and evt-mix-3 (already sent) are skipped.
    assert attempts == [
        "reply-evt-mix-1",
        "reply-evt-mix-2",
        "reply-evt-mix-3",
        "reply-evt-mix-2",
    ]
    assert [r[0] for r in replies] == ["reply-evt-mix-3", "reply-evt-mix-2"]
    assert _event_state(engine, "evt-mix-2") == (True, None, None)
    with Session(engine) as session:
        assert session.scalar(select(func.count(Transaction.id))) == 3


def test_event_loop_remains_responsive_while_db_helper_blocks(webhook_bot, monkeypatch):
    _, engine, replies, _ = webhook_bot
    helper_entered = threading.Event()
    release_helper = threading.Event()
    real_process = app_module._process_webhook_event

    def slow_process(
        event_id: str,
        event_type: str,
        user_id: str,
        text: str,
        event_time: datetime,
        postback_command,
    ):
        if event_id == "evt-slow":
            helper_entered.set()
            assert release_helper.wait(timeout=5.0)
        return real_process(event_id, event_type, user_id, text, event_time, postback_command)

    monkeypatch.setattr(app_module, "_process_webhook_event", slow_process)

    body, headers = _signed_body({"events": [_text_event("evt-slow", "U-alice", "กะเพรา 50")]})

    async def run_concurrent_requests() -> tuple[int, int]:
        transport = app_module.httpx.ASGITransport(app=app_module.app)
        async with app_module.httpx.AsyncClient(
            transport=transport, base_url="http://testserver"
        ) as async_client:
            webhook_task = asyncio.create_task(
                async_client.post("/webhook", content=body, headers=headers)
            )
            await asyncio.to_thread(helper_entered.wait, 5.0)
            assert helper_entered.is_set()
            # Same single asyncio event loop: health completes before releasing slow_process!
            health_resp = await asyncio.wait_for(async_client.get("/"), timeout=2.0)
            release_helper.set()
            webhook_resp = await asyncio.wait_for(webhook_task, timeout=5.0)
            return health_resp.status_code, webhook_resp.status_code

    health_status, webhook_status = asyncio.run(run_concurrent_requests())
    assert health_status == 200
    assert webhook_status == 200
    assert len(replies) == 1
    assert _event_state(engine, "evt-slow") == (True, None, None)

