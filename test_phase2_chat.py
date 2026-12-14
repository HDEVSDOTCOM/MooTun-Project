"""Phase 2 chat tests: partial edit of latest transaction and atomic multi-line batch."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import app as app_module
from database import configure_database
from line_api import LineTransportError
from line_fakes import LineRecorder, text_sender
from messages import (
    SAFE_LINE_TEXT_LIMIT,
    format_batch_confirmation,
    format_batch_error,
    friendly_reason,
)
from models import (
    PendingAction,
    PendingTransaction,
    ProcessedWebhookEvent,
    Transaction,
)
from repository import add_transaction, update_latest_transaction_fields

SECRET = "phase2-chat-secret"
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


def _post_text(
    client: TestClient,
    event_id: str,
    user_id: str,
    text: str,
    *,
    timestamp: int = EVENT_TS,
):
    body, headers = _signed_body(
        {"events": [_text_event(event_id, user_id, text, timestamp=timestamp)]}
    )
    return client.post("/webhook", content=body, headers=headers)


def _row_state(item):
    return tuple(getattr(item, column.name) for column in item.__table__.columns)


def _struck_texts(message: dict) -> list[str]:
    found: list[str] = []

    def walk(node: object) -> None:
        if isinstance(node, dict):
            if node.get("type") == "span" and node.get("decoration") == "line-through":
                found.append(str(node["text"]))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(message)
    return found


@pytest.fixture()
def chat_bot(tmp_path, monkeypatch):
    engine = configure_database(f"sqlite:///{tmp_path / 'phase2-chat.db'}")
    replies: list[tuple[str, str, str]] = []
    monkeypatch.setattr(app_module, "LINE_CHANNEL_SECRET", SECRET)
    monkeypatch.setattr(app_module, "LINE_CHANNEL_ACCESS_TOKEN", "test-access-token")
    monkeypatch.setenv("MINIAPP_DEVELOPING_LIFF_ID", "123-abc")
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    line = LineRecorder(replies).install(monkeypatch, app_module)

    with TestClient(app_module.app) as client:
        yield client, engine, replies, line
    engine.dispose()


# --- Repository unit checks for update_latest_transaction_fields ---


def test_repository_update_latest_transaction_fields_empty_and_selection_order(chat_bot):
    _, engine, _, _ = chat_bot
    now = datetime(2026, 11, 1, 3, 0, tzinfo=timezone.utc)

    with Session(engine) as session:
        assert (
            update_latest_transaction_fields(
                "U-alice", amount=Decimal("60"), session=session, now=now
            )
            is None
        )
        with pytest.raises(ValueError, match="at least one field"):
            update_latest_transaction_fields("U-alice", session=session, now=now)

        first = add_transaction(
            "U-alice",
            "expense",
            Decimal("40"),
            "อาหาร",
            description="ข้าวเช้า",
            occurred_on=date(2026, 11, 1),
            session=session,
        )
        second = add_transaction(
            "U-alice",
            "income",
            Decimal("500"),
            "รายรับอื่นๆ",
            description="ขายของ",
            occurred_on=date(2026, 10, 20),
            session=session,
        )
        # Same created_at tie broken by id DESC -> second wins; other user ignored.
        first.created_at = now
        second.created_at = now
        foreign = add_transaction(
            "U-bob",
            "expense",
            Decimal("999"),
            "อาหาร",
            description="ของบ๊อบ",
            occurred_on=date(2026, 11, 1),
            session=session,
        )
        foreign.created_at = now + timedelta(minutes=5)
        session.commit()
        second_id = second.id

    with Session(engine) as session:
        updated = update_latest_transaction_fields(
            "U-alice",
            amount=Decimal("650.50"),
            session=session,
            now=now + timedelta(seconds=10),
        )
        session.commit()
        assert updated is not None
        assert updated.id == second_id
        assert updated.transaction_type == "income"
        assert updated.category == "รายรับอื่นๆ"
        assert updated.description == "ขายของ"
        assert updated.occurred_on == date(2026, 10, 20)
        assert updated.amount_satang == 65050
        assert json.loads(updated.edited_from) == {
            "type": "income",
            "amount_satang": 50000,
            "category": "รายรับอื่นๆ",
            "description": "ขายของ",
            "occurred_on": "2026-10-20",
        }


# --- Partial edit through webhook ---


def test_partial_amount_edit_keeps_other_fields_and_strikes_old_amount(chat_bot):
    client, engine, replies, line = chat_bot
    assert (
        _post_text(client, "e-seed-inc", "U-alice", "เงินเดือน 20000 15/10/2569").status_code
        == 200
    )

    assert _post_text(client, "e-part-amt", "U-alice", "แก้ไข 25,000.50 บาท").status_code == 200

    with Session(engine) as session:
        items = list(session.scalars(select(Transaction)))
        assert len(items) == 1
        item = items[0]
        assert item.transaction_type == "income"
        assert item.category == "เงินเดือน"
        assert item.description == "เงินเดือน"
        assert item.occurred_on == date(2026, 10, 15)
        assert item.amount_satang == 2500050
        assert item.edited_from is not None
        assert json.loads(item.edited_from)["amount_satang"] == 2000000

    card_msg = line.messages[-1][-1]
    assert card_msg["type"] == "flex"
    assert _struck_texts(card_msg) == ["+฿20,000"]
    assert "เดิม: +฿20,000" in card_msg["altText"]
    assert "+฿25,000.5" in json.dumps(card_msg, ensure_ascii=False)
    assert "เงินเดือน · 15 ต.ค. 69" in replies[-1][1]


def test_partial_date_edit_keeps_other_fields_and_strikes_old_date(chat_bot):
    client, engine, replies, line = chat_bot
    assert _post_text(client, "e-seed-exp", "U-alice", "กะเพรา 55").status_code == 200

    assert _post_text(client, "e-part-date", "U-alice", "แก้ เมื่อวาน").status_code == 200

    with Session(engine) as session:
        item = session.scalar(select(Transaction))
        assert item is not None
        assert item.transaction_type == "expense"
        assert item.amount_satang == 5500
        assert item.category == "อาหาร"
        assert item.description == "กะเพรา"
        assert item.occurred_on == date(2026, 10, 31)
        assert json.loads(item.edited_from) == {
            "type": "expense",
            "amount_satang": 5500,
            "category": "อาหาร",
            "description": "กะเพรา",
            "occurred_on": "2026-11-01",
        }

    card_msg = line.messages[-1][-1]
    assert card_msg["type"] == "flex"
    assert _struck_texts(card_msg) == ["1 พ.ย. 69"]
    assert "เดิม: 1 พ.ย. 69" in card_msg["altText"]
    assert "31 ต.ค. 69" in replies[-1][1]


def test_partial_amount_and_date_edit_strikes_both_values(chat_bot):
    client, engine, _, line = chat_bot
    assert _post_text(client, "e-seed-both", "U-alice", "กะเพรา 50").status_code == 200
    assert _post_text(client, "e-part-both", "U-alice", "แก้ 60 เมื่อวาน").status_code == 200

    with Session(engine) as session:
        item = session.scalar(select(Transaction))
        assert item is not None
        assert item.amount_satang == 6000
        assert item.occurred_on == date(2026, 10, 31)
        assert item.description == "กะเพรา"
        assert item.category == "อาหาร"

    card_msg = line.messages[-1][-1]
    assert _struck_texts(card_msg) == ["-฿50", "1 พ.ย. 69"]
    assert "เดิม: -฿50 · 1 พ.ย. 69" in card_msg["altText"]


def test_full_edit_syntax_unchanged_alongside_partial_edit(chat_bot):
    client, engine, _, line = chat_bot
    assert _post_text(client, "e-full-seed", "U-alice", "แท็กซี่ 100").status_code == 200
    assert _post_text(client, "e-full-edit", "U-alice", "แก้ ข้าว 60").status_code == 200

    with Session(engine) as session:
        item = session.scalar(select(Transaction))
        assert item is not None
        assert item.transaction_type == "expense"
        assert item.category == "อาหาร"
        assert item.description == "ข้าว"
        assert item.amount_satang == 6000
        assert item.occurred_on == date(2026, 11, 1)

    card_msg = line.messages[-1][-1]
    assert _struck_texts(card_msg) == ["-฿100", "เดินทาง", "แท็กซี่"]


def test_partial_edit_without_transactions_and_with_pending_draft_and_delete_action(chat_bot):
    client, engine, replies, _ = chat_bot
    assert _post_text(client, "e-empty-part", "U-alice", "แก้ 60").status_code == 200
    assert replies[-1][1] == "ไม่มีรายการให้แก้ไข"

    assert _post_text(client, "e-seed", "U-alice", "ข้าว 40").status_code == 200
    assert _post_text(client, "e-del-req", "U-alice", "ลบล่าสุด").status_code == 200
    assert _post_text(client, "e-draft", "U-alice", "กาแฟ").status_code == 200

    with Session(engine) as session:
        pending_before = _row_state(session.get(PendingTransaction, "U-alice"))
        assert session.get(PendingAction, "U-alice") is not None

    # Partial edit invalidates confirm_delete, leaves draft untouched, edits saved row.
    assert _post_text(client, "e-part-60", "U-alice", "แก้ 60").status_code == 200
    with Session(engine) as session:
        assert session.get(PendingAction, "U-alice") is None
        assert _row_state(session.get(PendingTransaction, "U-alice")) == pending_before
        item = session.scalar(select(Transaction))
        assert item is not None and item.amount_satang == 6000

    # Partial edit also invalidates confirm_delete_all while preserving draft.
    assert _post_text(client, "e-del-all", "U-alice", "ลบข้อมูลทั้งหมด").status_code == 200
    with Session(engine) as session:
        action = session.get(PendingAction, "U-alice")
        assert action is not None and action.action_type == "confirm_delete_all"
    assert _post_text(client, "e-part-70", "U-alice", "แก้ 70").status_code == 200
    with Session(engine) as session:
        assert session.get(PendingAction, "U-alice") is None
        assert _row_state(session.get(PendingTransaction, "U-alice")) == pending_before
        item = session.scalar(select(Transaction))
        assert item is not None and item.amount_satang == 7000


def test_partial_edit_occ_loser_on_pending_action_is_cached(chat_bot, monkeypatch):
    client, engine, replies, _ = chat_bot
    assert _post_text(client, "e-occ-seed", "U-alice", "ข้าว 40").status_code == 200
    assert _post_text(client, "e-occ-del", "U-alice", "ลบล่าสุด").status_code == 200

    calls = 0

    def lose_invalidation(*args, **kwargs):
        nonlocal calls
        calls += 1
        return False

    monkeypatch.setattr(app_module, "invalidate_pending_action", lose_invalidation)
    body, headers = _signed_body(
        {"events": [_text_event("e-part-occ-loser", "U-alice", "แก้ 60")]}
    )
    assert client.post("/webhook", content=body, headers=headers).status_code == 200
    assert replies[-1][1] == app_module.PENDING_ACTION_RETRY_REPLY
    assert calls == 1

    # Redelivery returns cached retry reply without re-running invalidation or mutating row.
    assert client.post("/webhook", content=body, headers=headers).status_code == 200
    assert calls == 1
    with Session(engine) as session:
        item = session.scalar(select(Transaction))
        assert item is not None and item.amount_satang == 4000
        assert session.get(PendingAction, "U-alice") is not None


# --- Multi-line batch through webhook ---


def test_batch_saves_all_items_with_optional_header_and_clears_pending_state(chat_bot):
    client, engine, replies, line = chat_bot
    assert _post_text(client, "e-b-seed", "U-alice", "ข้าว 10").status_code == 200
    assert _post_text(client, "e-b-del", "U-alice", "ลบล่าสุด").status_code == 200
    assert _post_text(client, "e-b-draft", "U-alice", "กาแฟ").status_code == 200

    batch_text = "เมื่อวาน\nกะเพรา 50\nชาไทย 45\nเงินเดือน 20,000"
    assert _post_text(client, "e-b-ok", "U-alice", batch_text).status_code == 200

    with Session(engine) as session:
        assert session.get(PendingAction, "U-alice") is None
        assert session.get(PendingTransaction, "U-alice") is None
        items = list(session.scalars(select(Transaction).order_by(Transaction.id)))
        assert [
            (i.description, i.transaction_type, i.amount_satang, i.occurred_on)
            for i in items
        ] == [
            ("ข้าว", "expense", 1000, date(2026, 11, 1)),
            ("กะเพรา", "expense", 5000, date(2026, 10, 31)),
            ("ชาไทย", "expense", 4500, date(2026, 10, 31)),
            ("เงินเดือน", "income", 2000000, date(2026, 10, 31)),
        ]

    reply_msg = line.messages[-1][-1]
    assert reply_msg["type"] == "text"
    reply_text = replies[-1][1]
    assert len(reply_text) <= 5000
    assert "บันทึกครบ 3 รายการแล้ว" in reply_text
    assert "กะเพรา" in reply_text and "ชาไทย" in reply_text and "เงินเดือน" in reply_text
    assert "รวมรายรับ 20,000 บาท" in reply_text
    assert "รวมรายจ่าย 95 บาท" in reply_text


def test_batch_bad_line_saves_zero_rows_and_preserves_pending_state(chat_bot):
    client, engine, replies, _ = chat_bot
    assert _post_text(client, "e-err-seed", "U-alice", "ข้าว 10").status_code == 200
    assert _post_text(client, "e-err-del", "U-alice", "ลบล่าสุด").status_code == 200
    assert _post_text(client, "e-err-draft", "U-alice", "กาแฟ").status_code == 200

    with Session(engine) as session:
        draft_before = _row_state(session.get(PendingTransaction, "U-alice"))
        action_before = _row_state(session.get(PendingAction, "U-alice"))

    # Line 1 valid, blank line 2, line 3 ambiguous direction ("ของขวัญเพื่อน 200")
    bad_batch = "กะเพรา 50\n\nของขวัญเพื่อน 200\nวิน 20"
    assert _post_text(client, "e-err-batch", "U-alice", bad_batch).status_code == 200

    reply_text = replies[-1][1]
    assert "ระบบยังไม่ได้บันทึกรายการใด" in reply_text
    assert "บรรทัดที่ 3" in reply_text
    assert "ของขวัญเพื่อน 200" in reply_text
    assert friendly_reason("กรุณาระบุว่าเป็นรายรับหรือรายจ่าย") in reply_text

    with Session(engine) as session:
        items = list(session.scalars(select(Transaction)))
        assert len(items) == 1 and items[0].description == "ข้าว"
        assert _row_state(session.get(PendingTransaction, "U-alice")) == draft_before
        assert _row_state(session.get(PendingAction, "U-alice")) == action_before


def test_batch_forced_exception_on_second_insert_leaves_zero_new_rows(chat_bot, monkeypatch):
    client, engine, _, _ = chat_bot
    assert _post_text(client, "e-roll-draft", "U-alice", "กาแฟ").status_code == 200

    real_add = app_module.add_transaction
    insert_calls = 0

    def fail_on_second_insert(*args, **kwargs):
        nonlocal insert_calls
        insert_calls += 1
        if insert_calls == 2:
            raise RuntimeError("simulated second insert failure")
        return real_add(*args, **kwargs)

    monkeypatch.setattr(app_module, "add_transaction", fail_on_second_insert)
    with pytest.raises(RuntimeError, match="simulated second insert failure"):
        _post_text(client, "e-roll-batch", "U-alice", "กะเพรา 50\nชาไทย 45\nวิน 20")

    assert insert_calls == 2
    with Session(engine) as session:
        assert session.scalar(select(func.count(Transaction.id))) == 0
        # Draft removal and webhook event claim also rolled back with the session.
        assert session.get(PendingTransaction, "U-alice") is not None
        assert session.get(ProcessedWebhookEvent, "e-roll-batch") is None


def test_batch_redelivery_does_not_duplicate_rows(chat_bot, monkeypatch):
    client, engine, replies, _ = chat_bot
    body, headers = _signed_body(
        {"events": [_text_event("e-batch-idem", "U-alice", "กะเพรา 50\nชาไทย 45")]}
    )

    original_reply = app_module.reply_messages
    attempted: list[str] = []

    async def fail_once(reply_token: str, text_out: str, token: str) -> None:
        attempted.append(text_out)
        raise LineTransportError("simulated network error")

    monkeypatch.setattr(app_module, "reply_messages", text_sender(fail_once))
    assert client.post("/webhook", content=body, headers=headers).status_code == 502
    monkeypatch.setattr(app_module, "reply_messages", original_reply)

    # First redelivery sends cached response without re-inserting; second is a no-op.
    assert client.post("/webhook", content=body, headers=headers).status_code == 200
    assert replies[-1][1] == attempted[0]
    reply_count = len(replies)
    assert client.post("/webhook", content=body, headers=headers).status_code == 200
    assert len(replies) == reply_count

    with Session(engine) as session:
        items = list(session.scalars(select(Transaction).order_by(Transaction.id)))
        assert [(i.description, i.amount_satang) for i in items] == [
            ("กะเพรา", 5000),
            ("ชาไทย", 4500),
        ]
        event = session.get(ProcessedWebhookEvent, "e-batch-idem")
        assert event is not None and event.reply_sent is True and event.response_text is None


def test_batch_occ_loser_on_draft_deletion_saves_zero_rows_and_caches_retry(chat_bot, monkeypatch):
    client, engine, replies, _ = chat_bot
    assert _post_text(client, "e-b-occ-draft", "U-alice", "กาแฟ").status_code == 200

    calls = 0

    def lose_draft_delete(*args, **kwargs):
        nonlocal calls
        calls += 1
        return False

    monkeypatch.setattr(app_module, "delete_pending_transaction", lose_draft_delete)
    body, headers = _signed_body(
        {"events": [_text_event("e-b-occ-loser", "U-alice", "กะเพรา 50\nชาไทย 45")]}
    )
    assert client.post("/webhook", content=body, headers=headers).status_code == 200
    assert replies[-1][1] == app_module.PENDING_ACTION_RETRY_REPLY
    assert calls == 1

    assert client.post("/webhook", content=body, headers=headers).status_code == 200
    assert calls == 1
    with Session(engine) as session:
        assert session.scalar(select(func.count(Transaction.id))) == 0
        assert session.get(PendingTransaction, "U-alice") is not None


def test_batch_occ_loser_on_pending_action_saves_zero_rows(chat_bot, monkeypatch):
    client, engine, replies, _ = chat_bot
    assert _post_text(client, "e-ba-seed", "U-alice", "ข้าว 10").status_code == 200
    assert _post_text(client, "e-ba-del", "U-alice", "ลบล่าสุด").status_code == 200
    assert _post_text(client, "e-ba-draft", "U-alice", "กาแฟ").status_code == 200

    monkeypatch.setattr(app_module, "invalidate_pending_action", lambda *a, **kw: False)
    assert (
        _post_text(client, "e-ba-occ", "U-alice", "กะเพรา 50\nชาไทย 45").status_code == 200
    )
    assert replies[-1][1] == app_module.PENDING_ACTION_RETRY_REPLY

    with Session(engine) as session:
        assert session.scalar(select(func.count(Transaction.id))) == 1
        assert session.get(PendingAction, "U-alice") is not None
        assert session.get(PendingTransaction, "U-alice") is not None


def test_batch_confirmation_and_error_stay_within_line_text_limit():
    long_items = [
        {
            "type": "expense" if idx % 2 == 0 else "income",
            "amount": Decimal("1234.50"),
            "category": "อาหาร" if idx % 2 == 0 else "เงินเดือน",
            "note": f"รายการที่ {idx + 1} " + ("ก" * 480),
            "date": date(2026, 11, 1),
        }
        for idx in range(20)
    ]
    text = format_batch_confirmation(long_items)
    assert len(text) <= SAFE_LINE_TEXT_LIMIT <= 5000
    assert "บันทึกครบ 20 รายการแล้ว" in text
    assert "รวมรายรับ" in text and "รวมรายจ่าย" in text

    err = format_batch_error(12, "ข" * 1000, "ไม่รู้จักคำสั่ง")
    assert len(err) <= SAFE_LINE_TEXT_LIMIT <= 5000
    assert "บรรทัดที่ 12" in err


def test_batch_and_partial_edit_preserve_active_undo_delete_snapshot(chat_bot):
    client, engine, _, _ = chat_bot
    assert _post_text(client, "e-u-1", "U-alice", "ข้าว 40").status_code == 200
    assert _post_text(client, "e-u-2", "U-alice", "วิน 20").status_code == 200
    assert _post_text(client, "e-u-del", "U-alice", "ลบล่าสุด").status_code == 200
    assert _post_text(client, "e-u-ok", "U-alice", "ยืนยัน").status_code == 200

    with Session(engine) as session:
        undo = session.get(PendingAction, "U-alice")
        assert undo is not None and undo.action_type == "undo_delete"
        undo_state = _row_state(undo)

    assert _post_text(client, "e-u-part", "U-alice", "แก้ 55").status_code == 200
    assert _post_text(client, "e-u-batch", "U-alice", "กะเพรา 50\nชาไทย 45").status_code == 200

    with Session(engine) as session:
        assert _row_state(session.get(PendingAction, "U-alice")) == undo_state

