"""Webhook behaviour for chat cards, postbacks, quick replies and loading."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
from datetime import date, datetime, timezone

import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

import app as app_module
from database import configure_database
from flex import help_quick_reply
from line_api import LineTransportError
from line_fakes import LineRecorder
from messages import (
    HELP_TOPIC_TEXT,
    format_already_deleted,
    format_card_datetime,
    format_compose_prompt,
    format_help_message,
    format_monthly_summary,
    format_undo_button_expired,
)
from models import PendingTransaction, ProcessedWebhookEvent, SavingsGoal, Transaction
from postback import COMPOSE_DATA, COMPOSE_KEYBOARD_DATA
from richmenu_config import build_pages

SECRET = "cards-secret"


@pytest.fixture()
def bot(tmp_path, monkeypatch):
    engine = configure_database(f"sqlite:///{tmp_path / 'cards-webhook.db'}")
    monkeypatch.setattr(app_module, "LINE_CHANNEL_SECRET", SECRET)
    monkeypatch.setattr(app_module, "LINE_CHANNEL_ACCESS_TOKEN", "test-access-token")
    monkeypatch.setenv("MINIAPP_DEVELOPING_LIFF_ID", "123-abc")
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    line = LineRecorder().install(monkeypatch, app_module)
    with TestClient(app_module.app) as client:
        yield client, engine, line
    engine.dispose()


def _post(client, *events):
    body = json.dumps({"events": list(events)}, ensure_ascii=False, separators=(",", ":")).encode()
    signature = base64.b64encode(hmac.new(SECRET.encode(), body, hashlib.sha256).digest()).decode()
    return client.post("/webhook", content=body,
                       headers={"content-type": "application/json", "x-line-signature": signature})


def _source(user):
    return {"type": "user", "userId": user}


def text(event_id, message, user="U-a"):
    return {"type": "message", "webhookEventId": event_id, "timestamp": 1_793_500_000_000,
            "replyToken": f"rt-{event_id}", "source": _source(user),
            "message": {"type": "text", "id": f"m-{event_id}", "text": message}}


def postback(event_id, data, user="U-a"):
    return {"type": "postback", "webhookEventId": event_id, "timestamp": 1_793_500_000_000,
            "replyToken": f"rt-{event_id}", "source": _source(user), "postback": {"data": data}}


def follow(event_id, user="U-a"):
    return {"type": "follow", "webhookEventId": event_id, "timestamp": 1_793_500_000_000,
            "replyToken": f"rt-{event_id}", "source": _source(user)}


def _last(line) -> dict:
    return line.messages[-1][-1]


def _datas(message) -> list[str]:
    found = []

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


def _only_tx(engine):
    with Session(engine) as session:
        return list(session.scalars(select(Transaction)))


def test_record_reply_is_flex_with_alt_text(bot):
    client, engine, line = bot
    assert _post(client, text("e1", "ข้าวมันไก่ 50")).status_code == 200
    message = _last(line)
    assert message["type"] == "flex"
    assert message["altText"].startswith("✅ จดแล้ว! รายจ่าย 50 บาท")
    tx = _only_tx(engine)[0]
    assert f"a=del&t={tx.id}" in _datas(message)
    assert "https://liff.line.me/123-abc/transactions" in json.dumps(message)


def test_postback_delete_then_undo_end_to_end(bot):
    client, engine, line = bot
    _post(client, text("e1", "ข้าว 50"))
    tx_id = _only_tx(engine)[0].id
    assert _post(client, postback("e2", f"a=del&t={tx_id}")).status_code == 200
    deleted = _last(line)
    assert deleted["type"] == "flex" and "line-through" not in json.dumps(deleted)
    assert "ลบสำเร็จ" in json.dumps(deleted, ensure_ascii=False)
    assert _only_tx(engine) == []
    undo = next(d for d in _datas(deleted) if d.startswith("a=undo&id="))
    assert _post(client, postback("e3", undo)).status_code == 200
    restored = _last(line)
    assert restored["type"] == "flex" and "เอาคืนสำเร็จ" in json.dumps(restored, ensure_ascii=False)
    assert [t.id for t in _only_tx(engine)] == [tx_id]


def test_double_delete_postback_second_reports_already_deleted(bot):
    client, engine, line = bot
    _post(client, text("e1", "ข้าว 50"))
    tx_id = _only_tx(engine)[0].id
    _post(client, postback("e2", f"a=del&t={tx_id}"))
    _post(client, postback("e3", f"a=del&t={tx_id}"))
    assert line.replies[-1][1] == format_already_deleted()


def test_stale_undo_button_does_not_restore_other_deletion(bot):
    client, engine, line = bot
    _post(client, text("e1", "ข้าว 50"))
    _post(client, text("e2", "กาแฟ 40"))
    first, second = [t.id for t in _only_tx(engine)]
    _post(client, postback("e3", f"a=del&t={first}"))
    stale = next(d for d in _datas(_last(line)) if d.startswith("a=undo"))
    _post(client, postback("e4", f"a=del&t={second}"))
    _post(client, postback("e5", stale))
    assert line.replies[-1][1] == format_undo_button_expired()
    assert _only_tx(engine) == []


def test_other_users_transaction_id_is_not_found(bot):
    client, engine, line = bot
    _post(client, text("e1", "ข้าว 50", user="U-a"))
    tx_id = _only_tx(engine)[0].id
    _post(client, postback("e2", f"a=del&t={tx_id}", user="U-b"))
    assert line.replies[-1][1] == format_already_deleted()
    assert len(_only_tx(engine)) == 1


@pytest.mark.parametrize("data", ["richmenu=compose", "richmenu=page2", "a=del&t=abc"])
def test_rich_menu_postback_claimed_without_reply(bot, data):
    client, engine, line = bot
    assert _post(client, postback("e1", data)).status_code == 200
    assert line.replies == []
    assert line.loading == []
    with Session(engine) as session:
        row = session.get(ProcessedWebhookEvent, "e1")
        assert row is not None and row.response_text is None
    assert _post(client, postback("e1", data)).status_code == 200
    assert line.replies == []


def test_help_topic_postback_replies_topic_text(bot):
    client, _, line = bot
    _post(client, postback("e1", "a=help&t=categories"))
    assert line.replies[-1][1] == HELP_TOPIC_TEXT["categories"]


def test_help_has_quick_reply(bot):
    client, _, line = bot
    _post(client, text("e1", "ช่วยเหลือ"))
    items = _last(line)["quickReply"]["items"]
    assert [i["action"]["data"] for i in items][0] == "a=help&t=expense" and len(items) == 5


def test_direction_prompt_has_quick_reply(bot):
    client, _, line = bot
    _post(client, text("e1", "50"))
    labels = [i["action"]["text"] for i in _last(line)["quickReply"]["items"]]
    assert labels == ["รายจ่าย", "รายรับ"]


def test_delete_prompts_have_confirm_quick_reply(bot):
    client, _, line = bot
    _post(client, text("e1", "ข้าว 50"))
    _post(client, text("e2", "ลบล่าสุด"))
    assert [i["action"]["text"] for i in _last(line)["quickReply"]["items"]] == ["ยืนยัน", "ยกเลิก"]
    _post(client, text("e3", "ยกเลิก"))
    _post(client, text("e4", "ลบข้อมูลทั้งหมด"))
    assert [i["action"]["text"] for i in _last(line)["quickReply"]["items"]] == ["ยืนยัน", "ยกเลิก"]


def test_text_confirmed_delete_replies_with_undo_card(bot):
    client, engine, line = bot
    _post(client, text("e1", "ข้าว 50"))
    _post(client, text("e2", "ลบล่าสุด"))
    _post(client, text("e3", "ยืนยัน"))
    undo = [d for d in _datas(_last(line)) if d.startswith("a=undo&id=")]
    assert undo and _only_tx(engine) == []
    _post(client, postback("e4", undo[0]))
    assert len(_only_tx(engine)) == 1


def test_delete_keeps_pending_draft(bot):
    client, engine, line = bot
    _post(client, text("e1", "ข้าว 50"))
    tx_id = _only_tx(engine)[0].id
    _post(client, text("e2", "80"))
    with Session(engine) as session:
        draft = session.get(PendingTransaction, "U-a")
        before = (draft.draft_id, draft.version)
    _post(client, postback("e3", f"a=del&t={tx_id}"))
    with Session(engine) as session:
        draft = session.get(PendingTransaction, "U-a")
        assert (draft.draft_id, draft.version) == before


def test_redelivery_replays_cached_flex(bot, monkeypatch):
    client, engine, line = bot
    failing = LineRecorder(fail_times=1, error=LineTransportError("down")).install(monkeypatch, app_module)
    assert _post(client, text("e1", "ข้าว 50")).status_code == 502
    first = failing.attempts[0]
    assert _post(client, text("e1", "ข้าว 50")).status_code == 200
    assert failing.messages[-1][-1]["type"] == "flex"
    assert failing.replies[-1][1] == first[1]
    assert len(_only_tx(engine)) == 1


@pytest.mark.parametrize("summary_command", ["สรุป", build_pages()["page1"]["R1A"]["text"]])
def test_summary_replies_with_carousel_and_the_original_alt_text(bot, summary_command):
    client, engine, line = bot
    assert _post(client, text("entry", "ข้าว 50"), text("draft", "ของขวัญ 10")).status_code == 200
    with Session(engine) as session:
        draft = session.get(PendingTransaction, "U-a")
        before = (draft.draft_id, draft.version, draft.expires_at)
    assert _post(client, text("summary", summary_command)).status_code == 200
    card = _last(line)
    assert card["type"] == "flex" and card["contents"]["type"] == "carousel"
    assert card["altText"] == format_monthly_summary({
        "month": app_module._thai_month_label(app_module._event_datetime(text("summary", summary_command)["timestamp"])),
        "income": 0, "expense": 50, "transaction_count": 1,
    })
    assert _help_datas(card) == HELP_DATAS
    assert all(len(item["action"]["label"].encode("utf-16-le")) <= 40 for item in card["quickReply"]["items"])
    assert len(_only_tx(engine)) == 1
    with Session(engine) as session:
        draft = session.get(PendingTransaction, "U-a")
        assert (draft.draft_id, draft.version, draft.expires_at) == before


def test_summary_redelivery_replays_original_carousel_after_ledger_changes(bot, monkeypatch):
    client, engine, _ = bot
    failing = LineRecorder(fail_times=1, error=LineTransportError("down")).install(monkeypatch, app_module)
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://example.com")
    event = text("dash", "สรุป")
    assert _post(client, event).status_code == 502
    with Session(engine) as session:
        cached = json.loads(session.get(ProcessedWebhookEvent, "dash").response_messages)
    assert cached[0]["contents"]["type"] == "carousel"
    assert "รายจ่าย 0 บาท" in cached[0]["altText"]

    assert _post(client, text("new", "ข้าว 50")).status_code == 200
    monkeypatch.setattr(app_module, "_dashboard_reply", lambda *_: pytest.fail("recomputed cached reply"))
    assert _post(client, event).status_code == 200
    assert failing.messages[-1] == app_module._with_help_chips(cached)
    assert failing.loading.count("U-a") == 2  # initial request and new entry
    with Session(engine) as session:
        row = session.get(ProcessedWebhookEvent, "dash")
        assert row.reply_sent and row.response_messages is None


def test_summary_prefix_cannot_become_a_transaction_or_draft(bot):
    client, engine, line = bot
    assert _post(client, text("dash-prefix", "สรุป จ่ายค่าข้าว 50")).status_code == 200
    assert _last(line)["type"] == "text"
    assert not _only_tx(engine)
    with Session(engine) as session:
        assert session.get(PendingTransaction, "U-a") is None


def test_dashboard_reads_bangkok_month_and_owner_streak_and_savings(bot):
    client, engine, line = bot
    event = text("dash", "สรุป")
    bangkok_midnight = datetime(2026, 4, 30, 17, tzinfo=timezone.utc)
    event["timestamp"] = int(bangkok_midnight.timestamp() * 1000)
    with Session(engine) as session:
        for owner, occurred_on, created_at, amount in (
            ("U-a", date(2026, 4, 1), datetime(2026, 4, 28, 17, tzinfo=timezone.utc), 1000),
            ("U-a", date(2026, 4, 30), datetime(2026, 4, 29, 17, tzinfo=timezone.utc), 1200),
            ("U-a", date(2026, 5, 1), bangkok_midnight, 3000),
            ("U-b", date(2026, 5, 1), bangkok_midnight, 9900),
        ):
            session.add(Transaction(line_user_id=owner, transaction_type="expense", category="อาหาร",
                                    amount_satang=amount, occurred_on=occurred_on, created_at=created_at))
        session.add(SavingsGoal(line_user_id="U-a", title="ทริป", target_satang=30001, saved_satang=10000,
                                deadline=date(2026, 7, 1)))
        session.commit()

    assert _post(client, event).status_code == 200
    message = _last(line)
    assert "สรุปเดือนพฤษภาคม 2569" in message["altText"]
    hero, categories, pig, goal, calendar = message["contents"]["contents"]
    assert "↗ รายจ่ายเพิ่ม ฿20\nเทียบถึงวันเดียวกันของเดือนก่อน" in _card_texts(hero)
    assert "−฿30" in _card_texts(categories)
    assert "จดต่อเนื่อง 3 วัน" in _card_texts(pig)
    assert "จดติดกันครบ 3 วันแล้วครับ!" in _card_texts(pig)
    assert "ออมเดือนละ 100.01 บาท จะถึงเป้าทันกำหนด" in _card_texts(goal)
    assert "สีเข้มขึ้นเมื่อใช้จ่ายมากขึ้น" in _card_texts(calendar)


def test_legacy_row_without_messages_replays_text(bot):
    client, engine, line = bot
    with Session(engine) as session:
        session.add(ProcessedWebhookEvent(webhook_event_id="old", response_text="ข้อความเก่า", reply_sent=False))
        session.commit()
    assert _post(client, text("old", "ข้าว 50")).status_code == 200
    assert line.messages[-1] == [{"type": "text", "text": "ข้อความเก่า", "quickReply": {"items": list(help_quick_reply())}}]
    assert _only_tx(engine) == []


def test_loading_called_for_message_and_postback_not_follow(bot):
    client, _, line = bot
    _post(client, text("e1", "ข้าว 50", user="U-x"))
    _post(client, postback("e2", "a=help&t=income", user="U-y"))
    _post(client, follow("e3", user="U-z"))
    assert line.loading == ["U-x", "U-y"]


def test_loading_skipped_for_redelivered_events(bot):
    client, _, line = bot
    _post(client, text("e1", "ข้าว 50", user="U-x"))
    _post(client, text("e1", "ข้าว 50", user="U-x"))
    assert line.loading == ["U-x"]


def test_loading_failure_does_not_block_reply(bot, monkeypatch):
    client, engine, line = bot

    async def broken(*args, **kwargs):
        raise LineTransportError("no loading")

    monkeypatch.setattr(app_module, "start_loading", broken)
    assert _post(client, text("e1", "ข้าว 50")).status_code == 200
    assert line.messages and len(_only_tx(engine)) == 1


def _help_datas(message) -> list[str]:
    return [i["action"].get("data") for i in message.get("quickReply", {}).get("items", [])]


HELP_DATAS = [f"a=help&t={t}" for t in ("expense", "income", "categories", "privacy", "other")]


@pytest.mark.parametrize("message", ["ข้าว 50", "รายการล่าสุด", "สรุปเดือนนี้", "อะไรก็ไม่รู้"])
def test_every_reply_carries_help_chips(bot, message):
    client, _, line = bot
    _post(client, text("e1", message))
    assert _help_datas(_last(line)) == HELP_DATAS


def test_postback_and_follow_replies_carry_help_chips(bot):
    client, engine, line = bot
    _post(client, follow("e1"))
    assert _help_datas(_last(line)) == HELP_DATAS
    _post(client, postback("e2", "a=help&t=privacy"))
    assert _help_datas(_last(line)) == HELP_DATAS
    _post(client, text("e3", "ข้าว 50"))
    _post(client, postback("e4", f"a=del&t={_only_tx(engine)[0].id}"))
    assert _help_datas(_last(line)) == HELP_DATAS


def test_help_chips_not_cached_for_plain_text(bot):
    client, engine, _ = bot
    _post(client, text("e1", "รายการล่าสุด"))
    with Session(engine) as session:
        assert session.get(ProcessedWebhookEvent, "e1").response_messages is None


def _recording_sleep(monkeypatch):
    slept = []

    async def sleep(seconds):
        slept.append(seconds)

    monkeypatch.setattr(app_module, "asyncio", SimpleNamespace(sleep=sleep, get_running_loop=asyncio.get_running_loop))
    monkeypatch.setattr(app_module, "LOADING_MIN_SECONDS", 5)
    return slept


def test_reply_waits_so_loading_dots_are_seen(bot, monkeypatch):
    client, _, line = bot
    slept = _recording_sleep(monkeypatch)
    _post(client, text("e1", "ข้าว 50"))
    assert len(slept) == 1 and 0 < slept[0] <= 5
    assert line.messages


def test_no_wait_without_loading_indicator(bot, monkeypatch):
    client, _, line = bot
    slept = _recording_sleep(monkeypatch)
    _post(client, follow("e1"))
    assert slept == []

    async def broken(*args, **kwargs):
        raise LineTransportError("no loading")

    monkeypatch.setattr(app_module, "start_loading", broken)
    _post(client, text("e2", "ข้าว 50"))
    assert slept == []


# --- Edit receipt: the Mini App says "แก้รายการ #<id> แล้ว" and the bot answers with a fresh card ---

def test_edit_receipt_replies_with_current_values(bot):
    client, engine, line = bot
    _post(client, text("e1", "ข้าว 50"))
    tx = _only_tx(engine)[0]
    with Session(engine) as session:
        session.get(Transaction, tx.id).amount_satang = 7000
        session.commit()

    assert _post(client, text("e2", f"แก้รายการ #{tx.id} แล้ว")).status_code == 200

    message = _last(line)
    assert message["type"] == "flex"
    assert "แก้แล้ว" in message["altText"] and "70 บาท" in message["altText"]
    dumped = json.dumps(message, ensure_ascii=False)
    assert "แก้ไขสำเร็จ" in dumped and "-฿70" in dumped
    assert f"a=del&t={tx.id}" in _datas(message)
    assert len(_only_tx(engine)) == 1


def test_edit_receipt_for_missing_or_foreign_row_says_deleted(bot):
    client, engine, line = bot
    _post(client, text("e1", "ข้าว 50", user="U-b"))
    foreign = _only_tx(engine)[0]

    _post(client, text("e2", f"แก้รายการ #{foreign.id} แล้ว"))
    assert _last(line)["text"] == format_already_deleted()
    _post(client, text("e3", "แก้รายการ #999999999 แล้ว"))
    assert _last(line)["text"] == format_already_deleted()
    assert len(_only_tx(engine)) == 1


def test_edit_receipt_leaves_pending_draft_alone(bot):
    client, engine, line = bot
    _post(client, text("e1", "ข้าว 50"))
    tx_id = _only_tx(engine)[0].id
    _post(client, text("e2", "กาแฟ"))
    with Session(engine) as session:
        before = session.get(PendingTransaction, "U-a")
        assert before is not None
        version, expires = before.version, before.expires_at

    _post(client, text("e3", f"แก้รายการ #{tx_id} แล้ว"))

    with Session(engine) as session:
        after = session.get(PendingTransaction, "U-a")
        assert after is not None and (after.version, after.expires_at) == (version, expires)
    assert len(_only_tx(engine)) == 1


@pytest.mark.parametrize("message", ["แก้รายการ #0 แล้ว", "แก้รายการ #1234567890 แล้ว", "แก้รายการ 5 แล้ว"])
def test_edit_receipt_lookalikes_are_not_receipts(bot, message):
    client, engine, line = bot
    _post(client, text("e1", message))
    assert "แก้ไขสำเร็จ" not in json.dumps(_last(line), ensure_ascii=False)


def _struck_texts(message) -> list[str]:
    found = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "span" and node.get("decoration") == "line-through":
                found.append(node["text"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(message)
    return found


def _mini_app_edit(engine, tx_id, *, amount="70", now=None):
    from datetime import date, datetime, timezone
    from repository import update_transaction
    with Session(engine) as session:
        update_transaction("U-a", tx_id, transaction_type="expense", amount=amount, category="อาหาร",
                           description="ข้าว", occurred_on=date(2026, 11, 1), session=session,
                           now=now or datetime.now(timezone.utc))
        session.commit()


def test_edit_receipt_strikes_through_the_replaced_amount(bot):
    client, engine, line = bot
    _post(client, text("e1", "ข้าว 50 1/11/2569"))
    tx = _only_tx(engine)[0]
    _mini_app_edit(engine, tx.id)

    _post(client, text("e2", f"แก้รายการ #{tx.id} แล้ว"))

    message = _last(line)
    assert _struck_texts(message) == ["-฿50"]
    assert "เดิม: -฿50" in message["altText"]
    assert "-฿70" in json.dumps(message, ensure_ascii=False)


def test_late_edit_receipt_shows_no_old_values(bot):
    from datetime import datetime, timedelta, timezone
    client, engine, line = bot
    _post(client, text("e1", "ข้าว 50 1/11/2569"))
    tx = _only_tx(engine)[0]
    _mini_app_edit(engine, tx.id, now=datetime.now(timezone.utc) - timedelta(minutes=11))

    _post(client, text("e2", f"แก้รายการ #{tx.id} แล้ว"))

    assert _struck_texts(_last(line)) == []
    assert "เดิม" not in _last(line)["altText"]


def test_chat_edit_card_strikes_through_the_old_amount(bot):
    client, engine, line = bot
    _post(client, text("e1", "ข้าว 50"))
    _post(client, text("e2", "แก้ ข้าว 60"))
    assert _struck_texts(_last(line)) == ["-฿50"]


# --- Batch 1: ref-matched cards, the "จดเลย" card and Help ---

def _card_texts(message) -> list[str]:
    found = []

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "text":
                found.append(node["text"])
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(message)
    return found


def test_record_card_matches_ref_and_uses_created_at(bot):
    client, engine, line = bot
    _post(client, text("e1", "ข้าวมันไก่ 50"))
    tx = _only_tx(engine)[0]
    texts = _card_texts(_last(line))
    assert texts[:2] == ["จดสำเร็จ", "อย่าลืมตรวจสอบรายการที่จดด้วยนะครับ"]
    assert "- อาหาร" in texts and "✕" in texts and "✎" in texts
    assert format_card_datetime(tx.occurred_on, tx.created_at) in texts


def test_edit_and_delete_cards_show_bangkok_time_when_recorded_that_day(bot):
    client, engine, line = bot
    _post(client, text("e1", "ข้าวมันไก่ 50"))  # the event falls on 1 Nov 2026 in Bangkok
    tx_id = _only_tx(engine)[0].id
    with Session(engine) as session:
        # 15:42 UTC is 22:42 in Bangkok: the ref card's "1 พ.ย. 2569 22:42".
        session.get(Transaction, tx_id).created_at = datetime(2026, 11, 1, 15, 42, tzinfo=timezone.utc)
        session.commit()
    _post(client, text("e2", f"แก้รายการ #{tx_id} แล้ว"))
    edited = _card_texts(_last(line))
    assert edited[0] == "แก้ไขสำเร็จ" and "1 พ.ย. 2569 22:42" in edited
    _post(client, postback("e3", f"a=del&t={tx_id}"))
    deleted = _card_texts(_last(line))
    assert deleted[0] == "ลบสำเร็จ" and "1 พ.ย. 2569 22:42" in deleted
    assert "฿0" in deleted and "✕" not in deleted


def test_compose_tile_replies_with_jot_card_without_help_chips(bot):
    client, engine, line = bot
    assert _post(client, postback("e1", COMPOSE_DATA)).status_code == 200
    message = _last(line)
    assert message["type"] == "flex" and message["altText"] == format_compose_prompt()
    assert "quickReply" not in message
    (button,) = message["contents"]["footer"]["contents"]
    assert button["action"]["inputOption"] == "openKeyboard"
    assert button["action"]["data"] == COMPOSE_KEYBOARD_DATA
    assert line.loading == ["U-a"]
    assert _only_tx(engine) == []
    # Tapping [จดเลย] only opens the keyboard: claimed, no second reply.
    assert _post(client, postback("e2", button["action"]["data"])).status_code == 200
    assert len(line.messages) == 1


def test_compose_card_redelivery_still_has_no_help_chips(bot, monkeypatch):
    client, _, _ = bot
    failing = LineRecorder(fail_times=1, error=LineTransportError("down")).install(monkeypatch, app_module)
    assert _post(client, postback("e1", COMPOSE_DATA)).status_code == 502
    assert _post(client, postback("e1", COMPOSE_DATA)).status_code == 200
    replayed = failing.messages[-1][-1]
    assert replayed["type"] == "flex" and "quickReply" not in replayed


def test_help_lead_in_and_five_topic_chips_fit_line_limits(bot):
    client, _, line = bot
    _post(client, text("e1", "ช่วยเหลือ"))
    message = _last(line)
    assert message["text"] == format_help_message()
    items = message["quickReply"]["items"]
    assert [i["action"]["data"] for i in items] == HELP_DATAS
    assert all(0 < len(i["action"]["label"].encode("utf-16-le")) // 2 <= 20 for i in items)


@pytest.mark.parametrize("topic", ["expense", "income", "categories", "privacy", "other"])
def test_each_help_topic_answers_with_bracketed_title(bot, topic):
    client, _, line = bot
    _post(client, postback("e1", f"a=help&t={topic}"))
    reply = line.replies[-1][1]
    assert reply == HELP_TOPIC_TEXT[topic] and reply.startswith("[")


@pytest.mark.parametrize("data", ["a=help&t=savings", "a=help&t=edit"])
def test_retired_help_topics_are_claimed_without_reply(bot, data):
    client, _, line = bot
    assert _post(client, postback("e1", data)).status_code == 200
    assert line.replies == []


def test_help_chips_get_icons_when_media_is_served(bot, monkeypatch):
    client, _, line = bot
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://bot.example")
    _post(client, text("e1", "ช่วยเหลือ"))
    items = {i["action"]["data"]: i for i in _last(line)["quickReply"]["items"]}
    assert items["a=help&t=privacy"]["action"]["label"] == "นโยบายข้อมูลส่วนตัว"
    assert re.fullmatch(r"https://bot\.example/media/icon-lock\.[0-9a-f]{8}\.png", items["a=help&t=privacy"]["imageUrl"])
    assert all("imageUrl" in i for i in items.values())
    _post(client, text("e2", "รายการล่าสุด"))  # chips added at send time carry it too
    assert any("imageUrl" in i for i in _last(line)["quickReply"]["items"])
