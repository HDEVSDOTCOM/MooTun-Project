"""Phase 4B chat flow: the AI layer wired into the webhook, with a FAKE client only.

The real Anthropic API is never called: ``app.AI_CLIENT`` is always a fake here,
and conftest removes any AI env a developer's shell or .env may carry.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json as jsonlib
import logging
import time as _time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import ai_parser
import app as app_module
from database import configure_database
from line_api import LineTransportError
from line_fakes import LineRecorder
from messages import (
    AI_CANCELLED,
    AI_CONSENT,
    AI_CONSENT_DECLINED,
    AI_CONSENT_GRANTED,
    AI_EXPIRED,
    AI_LIMIT_NOTICE,
    AI_PROPOSAL_TITLE,
    format_unknown_message,
)
from models import AiConsent, AiConsentPrompt, AiUsage, AiUsageMonthly, PendingAction, ProcessedWebhookEvent, Transaction
from repository import AI_PROPOSAL_ACTION

SECRET = "ai-flow-secret"
USER = "U-ai-flow-owner"
OTHER = "U-ai-flow-other"
FAKE_KEY = "test-key-not-real"
# Rules leave it unresolved (two amounts) and it holds money: the AI's case.
AI_TEXT = "จ่าย 50 กับ 30"
FALLBACK = format_unknown_message("พบจำนวนเงินมากกว่าหนึ่งค่า")
GOOD = {
    "status": "ok",
    "transaction_type": "expense",
    "amount": "80",
    "category": "อาหาร",
    "description": "ข้าวกับน้ำปั่น",
    "occurred_on": None,
    "occurred_time": None,
}


class FakeClient:
    """Stands in for httpx.Client.post; records every request it would have sent."""

    def __init__(self, tool_input=GOOD, *, status=200, content=None, error=None, delay=0.0, on_post=None):
        self.tool_input = tool_input
        self.status = status
        self.content = content
        self.error = error
        self.delay = delay
        self.on_post = on_post
        self.calls: list[dict] = []

    def post(self, url, *, headers, json, timeout):
        self.calls.append({"url": url, "headers": dict(headers), "json": json})
        if self.on_post is not None:
            self.on_post()
        if self.delay:
            _time.sleep(self.delay)
        if self.error is not None:
            raise self.error
        content = self.content
        if content is None:
            content = jsonlib.dumps(
                {"content": [{"type": "tool_use", "name": ai_parser.TOOL_NAME, "input": self.tool_input}]},
                ensure_ascii=False,
            ).encode()
        return SimpleNamespace(status_code=self.status, content=content)


@pytest.fixture()
def bot(tmp_path, monkeypatch):
    engine = configure_database(f"sqlite:///{tmp_path / 'ai-flow.db'}")
    monkeypatch.setattr(app_module, "LINE_CHANNEL_SECRET", SECRET)
    monkeypatch.setattr(app_module, "LINE_CHANNEL_ACCESS_TOKEN", "test-access-token")
    monkeypatch.setenv("MINIAPP_DEVELOPING_LIFF_ID", "123-abc")
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    monkeypatch.setenv("AI_PARSER_ENABLED", "on")
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    fake = FakeClient()
    monkeypatch.setattr(app_module, "AI_CLIENT", fake)
    line = LineRecorder().install(monkeypatch, app_module)
    with TestClient(app_module.app) as client:
        yield SimpleNamespace(client=client, engine=engine, line=line, fake=fake)
    engine.dispose()


def _post(client, *events):
    body = jsonlib.dumps({"events": list(events)}, ensure_ascii=False, separators=(",", ":")).encode()
    signature = base64.b64encode(hmac.new(SECRET.encode(), body, hashlib.sha256).digest()).decode()
    return client.post("/webhook", content=body,
                       headers={"content-type": "application/json", "x-line-signature": signature})


def text(event_id, message, user=USER):
    return {"type": "message", "webhookEventId": event_id, "timestamp": 1_793_500_000_000,
            "replyToken": f"rt-{event_id}", "source": {"type": "user", "userId": user},
            "message": {"type": "text", "id": f"m-{event_id}", "text": message}}


def postback(event_id, data, user=USER):
    return {"type": "postback", "webhookEventId": event_id, "timestamp": 1_793_500_000_000,
            "replyToken": f"rt-{event_id}", "source": {"type": "user", "userId": user},
            "postback": {"data": data}}


def _send(bot, *events):
    response = _post(bot.client, *events)
    assert response.status_code == 200
    return response


def _last(bot) -> dict:
    return bot.line.messages[-1][-1]


def _visible(bot) -> str:
    message = _last(bot)
    return message.get("altText") or message.get("text", "")


def _datas(message) -> list[str]:
    found: list[str] = []

    def walk(node):
        if isinstance(node, dict):
            action = node.get("action")
            if isinstance(action, dict) and "data" in action:
                found.append(action["data"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(message)
    return found


def _count(engine, model, *where) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(model).where(*where))


def _transactions(engine, user=USER) -> list[Transaction]:
    with Session(engine) as session:
        return list(session.scalars(select(Transaction).where(Transaction.line_user_id == user)))


def _action(engine, user=USER) -> PendingAction | None:
    with Session(engine) as session:
        return session.get(PendingAction, user)


def _consent(bot, user=USER, n=[0]):
    n[0] += 1
    _send(bot, postback(f"consent-{user}-{n[0]}", "a=aic&v=1", user=user))
    assert _visible(bot) == AI_CONSENT_GRANTED.text


def _propose(bot, event_id="ai-1", user=USER) -> str:
    """Send AI_TEXT and return the proposal's action id from the card."""

    _send(bot, text(event_id, AI_TEXT, user=user))
    assert _visible(bot).startswith(AI_PROPOSAL_TITLE)
    save = [data for data in _datas(_last(bot)) if data.startswith("a=ais&id=")]
    assert len(save) == 1
    return save[0].removeprefix("a=ais&id=")


# --- consent ----------------------------------------------------------------------


def test_not_consented_sends_nothing_and_shows_consent_card(bot):
    _send(bot, text("e1", AI_TEXT))
    assert bot.fake.calls == []
    message = _last(bot)
    assert message["type"] == "flex"
    assert message["altText"].startswith(AI_CONSENT.title)
    assert set(_datas(message)) >= {"a=aic&v=1", "a=aic&v=0"}
    assert len(bot.line.replies) == 1
    # Nothing counted, nothing decided: only the question was asked.
    assert _count(bot.engine, AiUsage) == 0
    assert _count(bot.engine, AiConsent) == 0


def test_consent_only_stores_the_decision_then_resend_proposes(bot):
    _send(bot, text("e1", AI_TEXT))
    _send(bot, postback("p1", "a=aic&v=1"))
    assert _visible(bot) == AI_CONSENT_GRANTED.text
    # The earlier message was not kept, so consenting itself calls nothing.
    assert bot.fake.calls == []
    with Session(bot.engine) as session:
        row = session.get(AiConsent, USER)
        assert row is not None and row.consented is True and row.decided_at is not None

    action_id = _propose(bot, "e2")
    assert len(bot.fake.calls) == 1
    assert "ยังไม่ได้บันทึก" in jsonlib.dumps(_last(bot), ensure_ascii=False)
    stored = _action(bot.engine)
    assert stored is not None and stored.action_type == AI_PROPOSAL_ACTION
    assert stored.action_id == action_id
    assert _transactions(bot.engine) == []  # proposed, never saved yet


def test_declined_gives_the_plain_unresolved_reply(bot):
    _send(bot, postback("p1", "a=aic&v=0"))
    assert _visible(bot) == AI_CONSENT_DECLINED.text
    _send(bot, text("e1", AI_TEXT))
    assert _last(bot)["type"] == "flex"
    assert _visible(bot) == FALLBACK
    assert bot.fake.calls == []
    assert _count(bot.engine, AiUsage) == 0


def test_consent_can_be_withdrawn_from_an_old_card(bot):
    _consent(bot)
    _send(bot, postback("p-off", "a=aic&v=0"))
    _send(bot, text("e1", AI_TEXT))
    assert _visible(bot) == FALLBACK
    assert bot.fake.calls == []


# --- save, cancel, expiry -----------------------------------------------------------


def test_save_writes_one_transaction_and_a_second_press_writes_nothing(bot):
    _consent(bot)
    action_id = _propose(bot)
    _send(bot, postback("s1", f"a=ais&id={action_id}"))
    saved = _transactions(bot.engine)
    assert len(saved) == 1
    item = saved[0]
    assert (item.transaction_type, item.amount_satang, item.category, item.description) == (
        "expense", 8000, "อาหาร", "ข้าวกับน้ำปั่น",
    )
    assert _last(bot)["type"] == "flex"  # the normal record card
    assert _action(bot.engine) is None

    _send(bot, postback("s2", f"a=ais&id={action_id}"))
    assert _visible(bot) == AI_EXPIRED.text
    assert len(_transactions(bot.engine)) == 1


def test_cancel_saves_nothing(bot):
    _consent(bot)
    action_id = _propose(bot)
    _send(bot, postback("x1", f"a=aix&id={action_id}"))
    assert _visible(bot) == AI_CANCELLED.text
    _send(bot, postback("s1", f"a=ais&id={action_id}"))
    assert _visible(bot) == AI_EXPIRED.text
    assert _transactions(bot.engine) == []
    assert _action(bot.engine) is None


def test_expired_proposal_cannot_be_saved(bot, monkeypatch):
    _consent(bot)
    action_id = _propose(bot)
    later = datetime.now(timezone.utc) + timedelta(minutes=11)
    monkeypatch.setattr(app_module, "_utc_now", lambda: later)
    _send(bot, postback("s1", f"a=ais&id={action_id}"))
    assert _visible(bot) == AI_EXPIRED.text
    assert _transactions(bot.engine) == []


def test_another_users_press_cannot_save_the_proposal(bot):
    _consent(bot)
    action_id = _propose(bot)
    _send(bot, postback("s-other", f"a=ais&id={action_id}", user=OTHER))
    assert _visible(bot) == AI_EXPIRED.text
    assert _transactions(bot.engine) == [] and _transactions(bot.engine, OTHER) == []
    assert _action(bot.engine) is not None


@pytest.mark.parametrize("word", ["ยืนยัน", "ยืนยัน ", "บันทึก"])
def test_typing_confirm_never_saves_the_proposal(bot, word):
    _consent(bot)
    action_id = _propose(bot)
    _send(bot, text("typed", word))
    assert _transactions(bot.engine) == []
    stored = _action(bot.engine)
    assert stored is not None and stored.action_id == action_id
    assert len(bot.fake.calls) == 1


def test_a_new_chat_record_discards_the_open_proposal(bot):
    _consent(bot)
    action_id = _propose(bot)
    _send(bot, text("rec", "ข้าว 50"))
    assert _action(bot.engine) is None
    _send(bot, postback("s1", f"a=ais&id={action_id}"))
    assert _visible(bot) == AI_EXPIRED.text
    assert [t.amount_satang for t in _transactions(bot.engine)] == [5000]


def test_a_newer_proposal_replaces_the_old_card(bot):
    _consent(bot)
    first = _propose(bot, "ai-1")
    second = _propose(bot, "ai-2")
    assert first != second
    _send(bot, postback("s-old", f"a=ais&id={first}"))
    assert _visible(bot) == AI_EXPIRED.text
    _send(bot, postback("s-new", f"a=ais&id={second}"))
    assert len(_transactions(bot.engine)) == 1


def test_open_delete_confirmation_is_never_displaced(bot):
    _consent(bot)
    _send(bot, text("rec", "ข้าว 50"))
    _send(bot, text("del", "ลบล่าสุด"))
    _send(bot, text("e1", AI_TEXT))
    assert _visible(bot) == FALLBACK
    assert bot.fake.calls == []
    assert _action(bot.engine).action_type == "confirm_delete"


# --- failures: always the existing unresolved reply, exactly once ---------------------


def test_timeout_saves_nothing_and_sends_one_reply(bot, monkeypatch):
    _consent(bot)
    monkeypatch.setenv("AI_TIMEOUT_SECONDS", "0.05")
    bot.fake.delay = 0.5
    before = len(bot.line.replies)
    started = _time.monotonic()
    _send(bot, text("slow", AI_TEXT))
    assert _time.monotonic() - started < 0.45  # the deadline, not the slow server
    assert len(bot.line.replies) == before + 1
    assert _visible(bot) == FALLBACK
    assert _action(bot.engine) is None
    assert _transactions(bot.engine) == []
    with Session(bot.engine) as session:
        assert session.get(AiUsage, USER).call_count == 1  # counted before the call


@pytest.mark.parametrize(
    "fake",
    [
        FakeClient(error=httpx.ReadTimeout("slow")),
        FakeClient(error=httpx.ConnectError("down")),
        FakeClient(status=500),
        FakeClient(content=b"not json"),
        FakeClient({**GOOD, "category": "ของเล่นแมว"}),
        FakeClient({**GOOD, "amount": "1000000000"}),
        FakeClient({**GOOD, "amount": 80.0}),
        FakeClient({**GOOD, "amount": "-5"}),
        FakeClient({**GOOD, "transaction_type": "transfer"}),
        FakeClient({**GOOD, "occurred_on": "2099-01-01"}),
        FakeClient({**GOOD, "status": "ไม่แน่ใจ"}),
        FakeClient({**GOOD, "extra": "x"}),
    ],
    ids=["timeout", "network", "http500", "malformed", "unknown-category", "oversized",
         "float-amount", "negative", "bad-type", "future-date", "unsure", "extra-key"],
)
def test_bad_results_are_rejected(bot, monkeypatch, fake):
    monkeypatch.setattr(app_module, "AI_CLIENT", fake)
    _consent(bot)
    before = len(bot.line.replies)
    _send(bot, text("bad", AI_TEXT))
    assert len(fake.calls) == 1
    assert len(bot.line.replies) == before + 1
    assert _visible(bot) == FALLBACK
    assert _action(bot.engine) is None
    assert _transactions(bot.engine) == []


def test_unexpected_exception_still_gives_the_unresolved_reply(bot, monkeypatch):
    _consent(bot)

    def boom(*_args, **_kwargs):
        raise RuntimeError("bug")

    monkeypatch.setattr(app_module.ai_parser, "propose", boom)
    _send(bot, text("boom", AI_TEXT))
    assert _visible(bot) == FALLBACK
    assert _action(bot.engine) is None


def test_consent_withdrawn_during_the_call_stores_no_proposal(bot):
    _consent(bot)

    def withdraw():
        with Session(bot.engine) as session:
            session.get(AiConsent, USER).consented = False
            session.commit()

    bot.fake.on_post = withdraw
    _send(bot, text("e1", AI_TEXT))
    assert _visible(bot) == FALLBACK
    assert _action(bot.engine) is None


# --- limits --------------------------------------------------------------------------


def _assert_fallback_then_limit_card(bot):
    fallback, card = bot.line.messages[-1]
    assert (fallback["type"], fallback["altText"]) == ("flex", FALLBACK)
    assert (card["type"], card["altText"]) == ("flex", AI_LIMIT_NOTICE.text)
    assert card["quickReply"] and "quickReply" not in fallback  # LINE shows only the last chips


def test_daily_limit_gives_unresolved_with_a_notice_once_a_day(bot, monkeypatch):
    monkeypatch.setenv("AI_DAILY_LIMIT_PER_USER", "1")
    _consent(bot)
    _propose(bot, "d1")
    _send(bot, text("d2", AI_TEXT))
    _assert_fallback_then_limit_card(bot)
    _send(bot, text("d3", AI_TEXT))
    assert _visible(bot) == FALLBACK
    assert len(bot.fake.calls) == 1


def test_global_monthly_limit_blocks_every_user(bot, monkeypatch):
    monkeypatch.setenv("AI_MONTHLY_LIMIT_GLOBAL", "1")
    _consent(bot, USER)
    _consent(bot, OTHER)
    _propose(bot, "g1", USER)
    _send(bot, text("g2", AI_TEXT, user=OTHER))
    _assert_fallback_then_limit_card(bot)
    _send(bot, text("g3", AI_TEXT, user=OTHER))
    assert _visible(bot) == FALLBACK
    assert len(bot.fake.calls) == 1
    with Session(bot.engine) as session:
        assert session.scalar(select(AiUsageMonthly.call_count)) == 1


# --- redelivery, privacy, logging ----------------------------------------------------


def test_redelivery_returns_the_stored_reply_without_calling_the_ai(bot, monkeypatch):
    _consent(bot)
    failing = LineRecorder(fail_times=1, error=LineTransportError("down")).install(monkeypatch, app_module)
    assert _post(bot.client, text("re1", AI_TEXT)).status_code == 502
    assert len(bot.fake.calls) == 1
    assert _post(bot.client, text("re1", AI_TEXT)).status_code == 200
    assert len(bot.fake.calls) == 1
    assert len(failing.replies) == 1
    assert failing.replies[0][1].startswith(AI_PROPOSAL_TITLE)
    with Session(bot.engine) as session:
        assert session.scalar(select(func.count()).select_from(PendingAction)) == 1
    _send(bot, text("re1", AI_TEXT))  # already replied: claimed, silent
    assert len(failing.replies) == 1 and len(bot.fake.calls) == 1


def test_redelivery_during_the_call_is_silent_and_calls_nothing(bot):
    _consent(bot)
    seen: list = []

    def redeliver():
        seen.append(app_module._process_webhook_event(
            "during", "message", USER, AI_TEXT, datetime.now(timezone.utc), None,
        ))

    bot.fake.on_post = redeliver
    before = len(bot.line.replies)
    _send(bot, text("during", AI_TEXT))
    assert seen == [None]
    assert len(bot.fake.calls) == 1
    assert len(bot.line.replies) == before + 1
    assert _visible(bot).startswith(AI_PROPOSAL_TITLE)


def test_payload_has_only_text_date_and_categories_never_the_line_id(bot):
    _consent(bot)
    _propose(bot)
    call = bot.fake.calls[0]
    assert call["url"] == ai_parser.API_URL
    sent = jsonlib.dumps(call, ensure_ascii=False)
    assert USER not in sent
    assert "U-" not in sent
    assert AI_TEXT in jsonlib.dumps(call["json"], ensure_ascii=False)
    assert call["headers"]["x-api-key"] == FAKE_KEY


def test_logs_never_hold_the_message_or_the_ai_reply(bot, caplog):
    caplog.set_level(logging.DEBUG)
    _consent(bot)
    _propose(bot)
    assert any("ai_parser" in record.getMessage() for record in caplog.records)
    for secret in (AI_TEXT, GOOD["description"], FAKE_KEY, USER):
        assert secret not in caplog.text


# --- the rules path never touches the AI ---------------------------------------------


@pytest.mark.parametrize("message", ["ข้าว 50", "หมดไป 250", "สรุปเดือนนี้", "ช่วยเหลือ", "สวัสดี"])
def test_messages_the_rules_handle_never_reach_the_ai(bot, message):
    _consent(bot)
    _send(bot, text("rules", message))
    assert bot.fake.calls == []
    assert _count(bot.engine, AiUsage) == 0


def test_unresolved_without_money_never_reaches_the_ai(bot):
    _consent(bot)
    _send(bot, text("nomoney", "บ่าย 2 นัดเพื่อน"))
    assert bot.fake.calls == []
    assert _count(bot.engine, AiUsage) == 0


# --- kill switch / no key: byte-identical, no extra DB reads --------------------------

TABLE = ["ข้าว 50", AI_TEXT, "พรุ่งนี้จ่าย 50", "ไม่ได้จ่าย 50", "สวัสดี", "บ่าย 2 นัดเพื่อน",
         "หมดไป 250", "ยืนยัน", "ช่วยเหลือ"]


def _run_table(tmp_path, monkeypatch, name: str, env: dict[str, str | None]) -> list[list[dict]]:
    for key, value in env.items():
        if value is None:
            monkeypatch.delenv(key, raising=False)
        else:
            monkeypatch.setenv(key, value)
    engine = configure_database(f"sqlite:///{tmp_path / f'{name}.db'}")
    line = LineRecorder().install(monkeypatch, app_module)
    fake = FakeClient()
    monkeypatch.setattr(app_module, "AI_CLIENT", fake)
    with TestClient(app_module.app) as client:
        # A consented user: even then nothing AI-related may happen.
        assert _post(client, postback(f"{name}-c", "a=aic&v=1")).status_code == 200
        for index, message in enumerate(TABLE):
            assert _post(client, text(f"{name}-{index}", message)).status_code == 200
    assert fake.calls == []
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(AiUsage)) == 0
        assert session.scalar(select(func.count()).select_from(AiUsageMonthly)) == 0
    engine.dispose()
    return line.messages[1:]


def _no_ai_reads(monkeypatch):
    def forbidden(*_args, **_kwargs):
        pytest.fail("AI storage touched while the AI layer is off")

    for name in ("get_ai_consent", "reserve_ai_call", "create_ai_proposal"):
        monkeypatch.setattr(app_module, name, forbidden)


def test_kill_switch_off_and_missing_key_are_byte_identical(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "LINE_CHANNEL_SECRET", SECRET)
    monkeypatch.setattr(app_module, "LINE_CHANNEL_ACCESS_TOKEN", "test-access-token")
    monkeypatch.setenv("MINIAPP_DEVELOPING_LIFF_ID", "123-abc")
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    baseline = _run_table(tmp_path, monkeypatch, "unset",
                          {"AI_PARSER_ENABLED": None, "ANTHROPIC_API_KEY": None})
    _no_ai_reads(monkeypatch)
    off = _run_table(tmp_path, monkeypatch, "off",
                     {"AI_PARSER_ENABLED": "off", "ANTHROPIC_API_KEY": FAKE_KEY})
    no_key = _run_table(tmp_path, monkeypatch, "nokey",
                        {"AI_PARSER_ENABLED": "on", "ANTHROPIC_API_KEY": None})
    blank_key = _run_table(tmp_path, monkeypatch, "blankkey",
                           {"AI_PARSER_ENABLED": "on", "ANTHROPIC_API_KEY": "  "})
    dump = lambda value: jsonlib.dumps(value, ensure_ascii=False, sort_keys=True)  # noqa: E731
    assert dump(off) == dump(baseline)
    assert dump(no_key) == dump(baseline)
    assert dump(blank_key) == dump(baseline)
    # And the unresolved money messages are exactly today's rules-only replies.
    by_message = dict(zip(TABLE, baseline))
    assert by_message[AI_TEXT][-1]["altText"] == FALLBACK
    assert by_message["พรุ่งนี้จ่าย 50"][-1]["altText"] == format_unknown_message(
        "ข้อความนี้ดูเป็นรายการที่ยังไม่เกิดขึ้น จึงยังไม่บันทึก"
    )


def test_old_cached_rows_are_untouched_by_the_ai_path(bot):
    """The AI path stores its one reply on the same dedupe row as every other reply."""

    _consent(bot)
    _propose(bot, "row")
    with Session(bot.engine) as session:
        row = session.get(ProcessedWebhookEvent, "row")
        assert row is not None and row.reply_sent is True and row.response_text is None


# --- when the consent card appears ---------------------------------------------------


def test_nothing_asks_on_the_first_message_or_on_follow(bot):
    follow = {"type": "follow", "webhookEventId": "f1", "timestamp": 1_793_500_000_000,
              "replyToken": "rt-f1", "source": {"type": "user", "userId": USER}}
    _send(bot, follow)
    assert len(bot.line.messages[-1]) == 2 and "a=aic&v=1" not in jsonlib.dumps(bot.line.messages[-1])  # greeting + carousel
    _send(bot, text("first", "ข้าว 50"))
    assert len(bot.line.messages[-1]) == 1 and "a=aic&v=1" not in _datas(_last(bot))
    assert _count(bot.engine, AiConsentPrompt) == 0


def test_every_unreadable_money_message_asks_until_answered(bot):
    _send(bot, text("u1", AI_TEXT))
    _send(bot, text("u2", AI_TEXT))
    assert _visible(bot).startswith(AI_CONSENT.title) and bot.fake.calls == []
    _send(bot, postback("no", "a=aic&v=0"))
    _send(bot, text("u3", AI_TEXT))
    assert _visible(bot) == FALLBACK


def test_consent_card_links_to_the_settings_section(bot):
    _send(bot, text("u1", AI_TEXT))
    assert "https://liff.line.me/123-abc/settings?section=ai" in jsonlib.dumps(_last(bot))


def test_delete_all_removes_an_old_asked_mark(bot):
    with Session(bot.engine) as session:
        session.add(AiConsentPrompt(line_user_id=USER, provider="api.anthropic.com",
                                    asked_at=datetime.now(timezone.utc)))
        session.commit()
    _send(bot, text("one", "ข้าว 50"))
    _send(bot, text("wipe", "ลบข้อมูลทั้งหมด"))
    _send(bot, text("yes", "ยืนยัน"))
    assert len(bot.line.messages[-1]) == 1
    assert _count(bot.engine, AiConsentPrompt) == 0
