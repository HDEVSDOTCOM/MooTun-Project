"""A delete-all confirmation may only be executed on the channel that asked for it.

Regression: a Mini App delete-all (step 1 only) used to replace a chat "ลบล่าสุด"
confirmation with an ordinary ``confirm_delete_all``, so the user's next chat
"ยืนยัน" wiped every record without a delete-all prompt ever appearing in chat.
"""

from __future__ import annotations

from datetime import timedelta
from itertools import count

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import app as app_module
import webapp_routes as routes
from line_fakes import LineRecorder
from models import PendingAction, PendingTransaction, Transaction
from test_phase2_cross import _json_req, _text_event, _webhook_post
from test_webapp import A, B, NOW, seed, web  # noqa: F401

_EVENT_IDS = count()


@pytest.fixture()
def channels(web, monkeypatch):
    client, engine, _ = web
    seed(engine)
    LineRecorder().install(monkeypatch, app_module)
    monkeypatch.setattr(app_module, "_utc_now", lambda: NOW)

    def chat(message: str) -> None:
        event_id = f"ev-channel-{next(_EVENT_IDS)}"
        assert _webhook_post(client, _text_event(event_id, message)).status_code == 200

    return client, engine, chat


def _count(engine, owner: str = A) -> int:
    with Session(engine) as session:
        return session.scalar(
            select(func.count(Transaction.id)).where(Transaction.line_user_id == owner)
        )


def _action(engine) -> tuple[str, str, int] | None:
    with Session(engine) as session:
        row = session.get(PendingAction, A)
        return None if row is None else (row.action_type, row.action_id, row.version)


def _web_start(client) -> dict:
    response = _json_req(client, "POST", "/api/me/delete-all", {})
    assert response.status_code == 200
    body = response.json()
    return {"action_id": body["action_id"], "version": body["version"]}


def _web_step(client, step: str, ids: dict) -> int:
    return _json_req(client, "POST", f"/api/me/delete-all/{step}", ids).status_code


@pytest.mark.parametrize("earlier_chat_command", [None, "ลบล่าสุด", "ลบข้อมูลทั้งหมด"])
def test_chat_confirm_never_executes_a_miniapp_delete_all(channels, earlier_chat_command):
    client, engine, chat = channels
    if earlier_chat_command is not None:
        chat(earlier_chat_command)
    ids = _web_start(client)
    before = _count(engine)
    others = _count(engine, B)
    pending = _action(engine)
    assert pending == ("web_delete_all", ids["action_id"], ids["version"])

    chat("ยืนยัน")

    assert _count(engine) == before > 0
    assert _action(engine) == pending

    # The Mini App confirmation the user actually saw still works, once.
    assert _web_step(client, "confirm", ids) == 204
    assert _count(engine) == 0
    assert _count(engine, B) == others > 0


def test_chat_cancel_with_draft_leaves_miniapp_delete_all_unconfirmed(channels):
    client, engine, chat = channels
    chat("ข้าว")  # incomplete: leaves a draft waiting for the amount
    with Session(engine) as session:
        assert session.get(PendingTransaction, A) is not None
    ids = _web_start(client)
    before = _count(engine)

    chat("ยืนยัน")
    assert _count(engine) == before
    chat("ยกเลิก")

    with Session(engine) as session:
        assert session.get(PendingTransaction, A) is None
    assert _count(engine) == before
    assert _action(engine) == ("web_delete_all", ids["action_id"], ids["version"])


def test_chat_confirm_after_miniapp_delete_all_expires_deletes_nothing(channels, monkeypatch):
    client, engine, chat = channels
    _web_start(client)
    before = _count(engine)
    monkeypatch.setattr(app_module, "_utc_now", lambda: NOW + timedelta(minutes=2))

    chat("ยืนยัน")

    assert _count(engine) == before
    assert _action(engine) is None


@pytest.mark.parametrize("step", ["confirm", "cancel"])
def test_miniapp_cannot_consume_a_chat_delete_all(channels, step):
    client, engine, chat = channels
    chat("ลบข้อมูลทั้งหมด")
    pending = _action(engine)
    assert pending is not None and pending[0] == "confirm_delete_all"
    before = _count(engine)

    assert _web_step(client, step, {"action_id": pending[1], "version": pending[2]}) == 409
    assert _count(engine) == before
    assert _action(engine) == pending

    chat("ยืนยัน")
    assert _count(engine) == 0


def test_chat_delete_all_supersedes_miniapp_one(channels):
    client, engine, chat = channels
    ids = _web_start(client)

    chat("ลบข้อมูลทั้งหมด")

    assert _action(engine)[0] == "confirm_delete_all"
    assert _web_step(client, "confirm", ids) == 409
    assert _count(engine) > 0
    chat("ยืนยัน")
    assert _count(engine) == 0


@pytest.mark.parametrize(
    "message",
    [
        "ข้าว 50",
        "กะเพรา 55\nชาไทย 45",
        "แก้ 60",
        "แก้ ข้าว 60",
        "ตั้งเป้า 1500 ซื้อหนังสือ",
        "ออม 100",
        "เสนอแนะ 5",
        "ลบล่าสุด",
    ],
)
def test_chat_writes_discard_miniapp_delete_all(channels, message):
    client, engine, chat = channels
    ids = _web_start(client)

    chat(message)

    action = _action(engine)
    assert action is None or action[0] == "confirm_delete"
    assert _web_step(client, "confirm", ids) == 409
    assert _count(engine) > 0


@pytest.mark.parametrize(
    "method, path, body",
    [
        (
            "POST",
            "/api/me/transactions",
            {
                "request_id": "c" * 32,
                "transaction_type": "expense",
                "amount_baht": "40",
                "category": "เดินทาง",
                "description": "วิน",
                "occurred_on": "2026-10-10",
                "occurred_time": None,
            },
        ),
        ("PUT", "/api/me/savings", {"title": "เที่ยว", "target_baht": "5000", "deadline": None}),
        ("POST", "/api/me/feedback", {"request_id": "d" * 32, "rating": 5, "comment": None}),
    ],
)
def test_miniapp_writes_discard_miniapp_delete_all(channels, method, path, body):
    client, engine, _ = channels
    assert routes.utc_now() == NOW
    ids = _web_start(client)

    assert _json_req(client, method, path, body).status_code in {200, 201, 204}

    assert _action(engine) is None
    assert _web_step(client, "confirm", ids) == 409
    assert _count(engine) > 0


# 2026-12-04 audit P2-10: the Mini App PATCH edit was the one web write that left a pending
# delete-all (of either channel) alive.

_EDIT_BODY = {
    "transaction_type": "income",
    "amount_baht": "100",
    "category": "รายรับ A",
    "description": "แก้จาก Mini App",
    "occurred_on": "2026-10-05",
    "occurred_time": None,
}


def _first_tx(engine) -> int:
    with Session(engine) as session:
        return session.scalar(
            select(func.min(Transaction.id)).where(Transaction.line_user_id == A)
        )


@pytest.mark.parametrize("origin", ["web", "chat"])
def test_miniapp_edit_discards_both_delete_all_types(channels, origin):
    client, engine, chat = channels
    if origin == "web":
        ids = _web_start(client)
        assert _action(engine)[0] == "web_delete_all"
    else:
        chat("ลบข้อมูลทั้งหมด")
        assert _action(engine)[0] == "confirm_delete_all"
    before = _count(engine)

    response = _json_req(client, "PATCH", f"/api/me/transactions/{_first_tx(engine)}", _EDIT_BODY)

    assert response.status_code == 200
    assert response.json()["description"] == "แก้จาก Mini App"
    assert _action(engine) is None
    if origin == "web":
        assert _web_step(client, "confirm", ids) == 409
    else:
        chat("ยืนยัน")
    assert _count(engine) == before > 0


def test_invalid_miniapp_edit_keeps_the_pending_delete_all(channels):
    client, engine, _ = channels
    ids = _web_start(client)

    bad = _json_req(client, "PATCH", f"/api/me/transactions/{_first_tx(engine)}", {**_EDIT_BODY, "amount_baht": "-1"})

    assert bad.status_code == 422
    assert _action(engine) == ("web_delete_all", ids["action_id"], ids["version"])


def test_miniapp_edit_of_a_missing_row_keeps_the_pending_delete_all(channels):
    client, engine, _ = channels
    ids = _web_start(client)

    assert _json_req(client, "PATCH", "/api/me/transactions/999999", _EDIT_BODY).status_code == 404
    assert _action(engine) == ("web_delete_all", ids["action_id"], ids["version"])
