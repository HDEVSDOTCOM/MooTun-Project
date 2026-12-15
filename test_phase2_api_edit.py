"""Phase 2 contracts for edit amount normalization, field messages, web delete undo, and delete chat receipts."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

import app as app_module
import repository
import webapp_auth as auth
import webapp_routes as routes
from line_fakes import LineRecorder
from messages import (
    format_already_deleted,
    format_not_deleted,
)
from models import PendingAction, PendingTransaction, Transaction
from test_webapp import A, B, NOW, TOKEN_B, headers, seed, web  # noqa: F401 - web is a fixture

SECRET = "test-secret"
BASE_EDIT = {
    "transaction_type": "expense",
    "amount_baht": "120.00",
    "category": "อาหาร",
    "description": "ข้าวมันไก่",
    "occurred_on": "2026-10-10",
    "occurred_time": None,
}


def _ids(engine, owner: str) -> list[int]:
    with Session(engine) as session:
        return [
            t.id
            for t in session.scalars(
                select(Transaction)
                .where(Transaction.line_user_id == owner)
                .order_by(Transaction.id)
            )
        ]


def _patch(client, tx_id, body=None, *, token=None, raw=None):
    content = raw if raw is not None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    auth_headers = headers(token) if token is not None else headers()
    return client.patch(
        f"/api/me/transactions/{tx_id}",
        content=content,
        headers={**auth_headers, "content-type": "application/json"},
    )


def _webhook_post(client, *events):
    body = json.dumps({"events": list(events)}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    signature = base64.b64encode(hmac.new(SECRET.encode("utf-8"), body, hashlib.sha256).digest()).decode("ascii")
    return client.post(
        "/webhook",
        content=body,
        headers={"content-type": "application/json", "x-line-signature": signature},
    )


def _text_event(event_id: str, message: str, *, user: str = A) -> dict:
    return {
        "type": "message",
        "webhookEventId": event_id,
        "timestamp": int(NOW.timestamp() * 1000),
        "replyToken": f"rt-{event_id}",
        "source": {"type": "user", "userId": user},
        "message": {"type": "text", "id": f"m-{event_id}", "text": message},
    }


def _postback_event(event_id: str, data: str, *, user: str = A) -> dict:
    return {
        "type": "postback",
        "webhookEventId": event_id,
        "timestamp": int(NOW.timestamp() * 1000),
        "replyToken": f"rt-{event_id}",
        "source": {"type": "user", "userId": user},
        "postback": {"data": data},
    }


def _postback_datas(message: dict) -> list[str]:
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


@pytest.mark.parametrize(
    "raw_amount, expected_satang, expected_baht",
    [
        ("1,200", 120_000, "1200.00"),
        ("1,200.50", 120_050, "1200.50"),
        ("  ๑,๒๐๐.๕๐  ", 120_050, "1200.50"),
        ("๐๙๙.๕", 9_950, "99.50"),
        ("999,999,999.99", 99_999_999_999, "999999999.99"),
        ("123456789", 12_345_678_900, "123456789.00"),
    ],
)
def test_patch_accepts_commas_and_thai_digits_into_exact_satang(
    web, raw_amount: str, expected_satang: int, expected_baht: str
):
    client, engine, _ = web
    seed(engine)
    tx_id = _ids(engine, A)[1]

    response = _patch(client, tx_id, {**BASE_EDIT, "amount_baht": raw_amount})
    assert response.status_code == 200
    assert response.json()["amount_baht"] == expected_baht

    with Session(engine) as session:
        row = session.get(Transaction, tx_id)
        assert row is not None
        assert row.amount_satang == expected_satang


@pytest.mark.parametrize(
    "bad_amount, expected_substring",
    [
        ("", "กรอกจำนวนเงิน"),
        ("   ", "กรอกจำนวนเงิน"),
        ("12,34", "ลูกน้ำ"),
        ("1,20,000", "ลูกน้ำ"),
        (",100", "ลูกน้ำ"),
        ("100,", "ลูกน้ำ"),
        ("1,,000", "ลูกน้ำ"),
        ("1,200.555", "ทศนิยม"),
        ("12.345", "ทศนิยม"),
        ("0", "มากกว่า 0"),
        ("0.00", "มากกว่า 0"),
        ("๐.๐๐", "มากกว่า 0"),
        ("1,000,000,000", "มากเกินไป"),
        ("1000000000", "มากเกินไป"),
        ("-50", "รูปแบบจำนวนเงิน"),
        ("+50", "รูปแบบจำนวนเงิน"),
        ("1e3", "รูปแบบจำนวนเงิน"),
        (".50", "รูปแบบจำนวนเงิน"),
        ("50.", "รูปแบบจำนวนเงิน"),
        ("١٢٣", "รูปแบบจำนวนเงิน"),  # Arabic-Indic digits rejected (not \d)
        ("１２３", "รูปแบบจำนวนเงิน"),  # Fullwidth digits rejected (not \d)
    ],
)
def test_patch_amount_validation_returns_specific_thai_reason(
    web, bad_amount: str, expected_substring: str
):
    client, engine, _ = web
    seed(engine)
    tx_id = _ids(engine, A)[1]

    response = _patch(client, tx_id, {**BASE_EDIT, "amount_baht": bad_amount})
    assert response.status_code == 422
    payload = response.json()
    assert payload["code"] == "INVALID_FIELD"
    assert payload["field"] == "amount_baht"
    assert payload["message"] != auth.ERROR_MESSAGES["INVALID_FIELD"]
    assert expected_substring in payload["message"]

    with Session(engine) as session:
        assert session.get(Transaction, tx_id).amount_satang == 2050


@pytest.mark.parametrize("json_number", [120, 120.5, 0, True, None, ["100"], {"v": "100"}])
def test_patch_rejects_non_string_amount_json_types(web, json_number):
    client, engine, _ = web
    seed(engine)
    tx_id = _ids(engine, A)[1]

    response = _patch(client, tx_id, {**BASE_EDIT, "amount_baht": json_number})
    assert response.status_code == 422
    payload = response.json()
    assert payload["code"] == "INVALID_FIELD"
    assert payload["field"] == "amount_baht"
    assert "ข้อความ" in payload["message"]


@pytest.mark.parametrize(
    "change, expected_field, expected_substring",
    [
        ({"transaction_type": "move"}, "transaction_type", "ประเภท"),
        ({"category": "   "}, "category", "เลือกหมวดหมู่"),
        ({"category": "เงินเดือน"}, "category", "ไม่ตรงกับประเภท"),
        ({"description": "ก" * 501}, "description", "500"),
        ({"description": 123}, "description", "ข้อความ"),
        ({"occurred_on": "2026-10-11"}, "occurred_on", "อนาคต"),
        ({"occurred_on": "1999-12-31"}, "occurred_on", "2543"),
        ({"occurred_on": "2026-02-30"}, "occurred_on", "ปฏิทิน"),
        ({"occurred_on": "10/10/2026"}, "occurred_on", "รูปแบบวันที่"),
        ({"extra": "x"}, "body", "ไม่ครบหรือมีช่องที่ไม่รู้จัก"),
    ],
)
def test_patch_non_amount_fields_return_specific_thai_messages(
    web, change: dict, expected_field: str, expected_substring: str
):
    client, engine, _ = web
    seed(engine)
    tx_id = _ids(engine, A)[1]

    response = _patch(client, tx_id, {**BASE_EDIT, **change})
    assert response.status_code == 422
    payload = response.json()
    assert payload["code"] == "INVALID_FIELD"
    assert payload["field"] == expected_field
    assert payload["message"] != auth.ERROR_MESSAGES["INVALID_FIELD"]
    assert expected_substring in payload["message"]


def test_web_delete_creates_undo_leaves_draft_alone_and_restores_via_postback(web, monkeypatch):
    client, engine, _ = web
    seed(engine)
    line = LineRecorder().install(monkeypatch, app_module)
    monkeypatch.setattr(app_module, "_utc_now", lambda: NOW)

    tx_id = _ids(engine, A)[0]
    with Session(engine) as session:
        original = session.get(Transaction, tx_id)
        assert original is not None
        snapshot_expected = (
            original.id,
            original.transaction_type,
            original.amount_satang,
            original.category,
            original.description,
            original.occurred_on,
        )
        assert repository.create_pending_transaction(
            A,
            transaction_type=None,
            amount="55",
            category=None,
            description="ชานม",
            occurred_on=date(2026, 10, 10),
            now=NOW,
            session=session,
        )
        draft_before = session.get(PendingTransaction, A)
        assert draft_before is not None
        draft_identity = (draft_before.draft_id, draft_before.version, draft_before.expires_at)
        session.commit()

    del_resp = client.delete(f"/api/me/transactions/{tx_id}", headers=headers())
    assert del_resp.status_code == 204

    with Session(engine) as session:
        assert session.get(Transaction, tx_id) is None
        action = session.get(PendingAction, A)
        assert action is not None
        assert action.action_type == "undo_delete"
        assert action.snapshot_transaction_id == tx_id
        draft_after_delete = session.get(PendingTransaction, A)
        assert draft_after_delete is not None
        assert (
            draft_after_delete.draft_id,
            draft_after_delete.version,
            draft_after_delete.expires_at,
        ) == draft_identity
        action_id = action.action_id
        action_version = action.version
        action_expires = action.expires_at

    # Chat receipt answers with "ลบสำเร็จ" Flex card + undo postback without mutating pending state.
    receipt_resp = _webhook_post(client, _text_event("ev-del-receipt", f"ลบรายการ #{tx_id} แล้ว"))
    assert receipt_resp.status_code == 200
    card_msg = line.messages[-1][-1]
    assert card_msg["type"] == "flex"
    dumped = json.dumps(card_msg, ensure_ascii=False)
    assert "ลบสำเร็จ" in dumped
    assert "+฿100.01" in dumped
    undo_datas = [d for d in _postback_datas(card_msg) if d.startswith("a=undo&id=")]
    assert undo_datas == [f"a=undo&id={action_id}"]

    with Session(engine) as session:
        action_after_receipt = session.get(PendingAction, A)
        assert action_after_receipt is not None
        assert (
            action_after_receipt.action_id,
            action_after_receipt.version,
            action_after_receipt.expires_at,
        ) == (action_id, action_version, action_expires)
        draft_after_receipt = session.get(PendingTransaction, A)
        assert draft_after_receipt is not None
        assert (
            draft_after_receipt.draft_id,
            draft_after_receipt.version,
            draft_after_receipt.expires_at,
        ) == draft_identity

    # Pressing the undo postback button restores the exact row under its original id.
    undo_resp = _webhook_post(client, _postback_event("ev-undo-btn", undo_datas[0]))
    assert undo_resp.status_code == 200
    restored_msg = line.messages[-1][-1]
    assert restored_msg["type"] == "flex"
    assert "กู้คืนสำเร็จ" in json.dumps(restored_msg, ensure_ascii=False)

    with Session(engine) as session:
        restored = session.get(Transaction, tx_id)
        assert restored is not None
        assert (
            restored.id,
            restored.transaction_type,
            restored.amount_satang,
            restored.category,
            restored.description,
            restored.occurred_on,
        ) == snapshot_expected
        assert session.get(PendingAction, A) is None


def test_web_delete_restores_via_chat_undo_text(web, monkeypatch):
    client, engine, _ = web
    seed(engine)
    line = LineRecorder().install(monkeypatch, app_module)
    monkeypatch.setattr(app_module, "_utc_now", lambda: NOW)

    tx_id = _ids(engine, A)[1]
    assert client.delete(f"/api/me/transactions/{tx_id}", headers=headers()).status_code == 204

    resp = _webhook_post(client, _text_event("ev-undo-txt", "เลิกทำ"))
    assert resp.status_code == 200
    restored_msg = line.messages[-1][-1]
    assert restored_msg["type"] == "flex"
    assert "กู้คืนสำเร็จ" in json.dumps(restored_msg, ensure_ascii=False)

    with Session(engine) as session:
        restored = session.get(Transaction, tx_id)
        assert restored is not None
        assert restored.amount_satang == 2050
        assert session.get(PendingAction, A) is None


def test_web_delete_returns_409_conflict_on_pending_action_conflict(web, monkeypatch):
    client, engine, _ = web
    seed(engine)
    tx_id = _ids(engine, A)[0]

    def conflict(*args, **kwargs):
        raise repository.PendingActionConflictError("concurrent action change")

    monkeypatch.setattr(routes, "delete_transaction_with_undo", conflict)
    response = client.delete(f"/api/me/transactions/{tx_id}", headers=headers())
    assert response.status_code == 409
    assert response.json() == {"code": "CONFLICT", "message": auth.ERROR_MESSAGES["CONFLICT"]}


def test_delete_receipt_isolation_still_existing_expired_and_no_pending_cleanup(web, monkeypatch):
    client, engine, _ = web
    seed(engine)
    line = LineRecorder().install(monkeypatch, app_module)
    monkeypatch.setattr(app_module, "_utc_now", lambda: NOW)

    tx_a_still_here, tx_a_deleted = _ids(engine, A)
    tx_b = _ids(engine, B)[0]

    # Other user cannot delete A's row via API (404) and B's delete creates B's own undo.
    assert client.delete(f"/api/me/transactions/{tx_a_still_here}", headers=headers(TOKEN_B)).status_code == 404
    assert client.delete(f"/api/me/transactions/{tx_b}", headers=headers(TOKEN_B)).status_code == 204

    # User A sends delete receipt for B's deleted row -> leaks nothing, says already deleted (same as unknown id).
    _webhook_post(client, _text_event("ev-foreign-del", f"ลบรายการ #{tx_b} แล้ว", user=A))
    foreign_reply = line.messages[-1][-1]
    assert foreign_reply["type"] == "flex" and foreign_reply["altText"] == format_already_deleted()

    _webhook_post(client, _text_event("ev-unknown-del", "ลบรายการ #999999999 แล้ว", user=A))
    assert line.messages[-1][-1] == foreign_reply

    # User A sends delete receipt for A's own row that STILL EXISTS -> says not deleted.
    _webhook_post(client, _text_event("ev-not-deleted", f"ลบรายการ #{tx_a_still_here} แล้ว", user=A))
    not_deleted_reply = line.messages[-1][-1]
    assert not_deleted_reply["type"] == "flex" and not_deleted_reply["altText"] == format_not_deleted()

    # Put an EXPIRED pending_action and an EXPIRED pending_transaction on A, then send delete receipt:
    # strictly read-only means neither expired row is cleaned up or touched.
    expired_time = NOW - timedelta(minutes=30)
    with Session(engine) as session:
        session.add(
            PendingAction(
                line_user_id=A,
                action_id="expired" + "0" * 25,
                version=1,
                action_type="undo_delete",
                target_transaction_id=tx_a_deleted,
                created_at=expired_time - timedelta(minutes=10),
                expires_at=expired_time,
                snapshot_transaction_id=tx_a_deleted,
                snapshot_transaction_type="expense",
                snapshot_amount_satang=2050,
                snapshot_category="อาหาร A",
                snapshot_description=None,
                snapshot_occurred_on=date(2026, 10, 2),
                snapshot_created_at=NOW,
            )
        )
        session.add(
            PendingTransaction(
                line_user_id=A,
                draft_id="draft" + "0" * 27,
                transaction_type=None,
                amount_satang=5000,
                category=None,
                description="ข้าว",
                inference_rule=None,
                occurred_on=date(2026, 10, 10),
                created_at=expired_time - timedelta(minutes=10),
                expires_at=expired_time,
                version=1,
            )
        )
        # Remove tx_a_deleted directly so it is genuinely gone with an expired undo snapshot.
        session.delete(session.get(Transaction, tx_a_deleted))
        session.commit()

    _webhook_post(client, _text_event("ev-expired-receipt", f"ลบรายการ #{tx_a_deleted} แล้ว", user=A))
    expired_reply = line.messages[-1][-1]
    assert expired_reply["type"] == "flex" and expired_reply["altText"] == format_already_deleted()

    with Session(engine) as session:
        # Neither expired pending_actions nor expired pending_transactions was deleted/cleaned up!
        still_action = session.get(PendingAction, A)
        still_draft = session.get(PendingTransaction, A)
        assert still_action is not None and still_action.action_id == "expired" + "0" * 25
        assert still_draft is not None and still_draft.draft_id == "draft" + "0" * 27


@pytest.mark.parametrize(
    "lookalike",
    ["ลบรายการ #0 แล้ว", "ลบรายการ #1234567890 แล้ว", "ลบรายการ 5 แล้ว"],
)
def test_delete_receipt_lookalikes_are_not_treated_as_receipts(web, monkeypatch, lookalike: str):
    client, _, _ = web
    line = LineRecorder().install(monkeypatch, app_module)
    _webhook_post(client, _text_event(f"ev-{hash(lookalike)}", lookalike))
    dumped = json.dumps(line.messages[-1][-1], ensure_ascii=False)
    assert "ลบสำเร็จ" not in dumped
    assert format_already_deleted() not in dumped
    assert format_not_deleted() not in dumped


# --- 2026-12-04 audit P2-10: text PostgreSQL cannot store, and PATCH vs pending delete-all ---


def _raw_json(body: dict) -> bytes:
    # ensure_ascii keeps a lone surrogate as the JSON escape "\ud800" (it has no UTF-8 encoding)
    return json.dumps(body).encode("utf-8")


@pytest.mark.parametrize(
    "description",
    ["\x00", "ข้าว\x00มันไก่", "\ud800", "a\udfffb", "\udc00\ud800"],
)
def test_patch_rejects_nul_and_lone_surrogates_with_thai_422(web, description: str):
    client, engine, _ = web
    seed(engine)
    tx_id = _ids(engine, A)[1]
    with Session(engine) as session:
        before = session.get(Transaction, tx_id)
        before = (before.amount_satang, before.description, before.edited_at)

    response = _patch(client, tx_id, raw=_raw_json({**BASE_EDIT, "description": description}))

    assert response.status_code == 422
    payload = response.json()
    assert payload["code"] == "INVALID_FIELD"
    assert payload["field"] == "description"
    assert "อักขระพิเศษ" in payload["message"]
    with Session(engine) as session:
        row = session.get(Transaction, tx_id)
        assert (row.amount_satang, row.description, row.edited_at) == before


def test_patch_still_accepts_emoji_written_as_a_valid_surrogate_pair(web):
    client, engine, _ = web
    seed(engine)
    tx_id = _ids(engine, A)[1]

    # "🍜" in JSON is one real character (🍜), not a lone surrogate
    response = _patch(client, tx_id, raw=_raw_json({**BASE_EDIT, "description": "ราเมง \U0001f35c"}))

    assert response.status_code == 200
    assert response.json()["description"] == "ราเมง \U0001f35c"


def test_post_transaction_rejects_nul_description(web):
    client, engine, _ = web
    seed(engine)
    before = _ids(engine, A)
    body = {**BASE_EDIT, "request_id": "e" * 32, "description": "x\x00y"}
    response = client.post(
        "/api/me/transactions",
        content=_raw_json(body),
        headers={**headers(), "content-type": "application/json"},
    )
    assert response.status_code == 422
    assert response.json()["field"] == "description"
    assert _ids(engine, A) == before


@pytest.mark.parametrize(
    "parse, raw, field",
    [
        ("parse_savings_goal_body", {"title": "เที่ยว\x00", "target_baht": "100", "deadline": None}, "title"),
        ("parse_savings_goal_body", {"title": "\ud834", "target_baht": "100", "deadline": None}, "title"),
        ("parse_feedback_body", {"request_id": "a" * 32, "rating": 5, "comment": "ดี\x00มาก"}, "comment"),
        ("parse_feedback_body", {"request_id": "a" * 32, "rating": 5, "comment": "\udfff"}, "comment"),
    ],
)
def test_title_and_comment_reject_unsafe_text(parse: str, raw: dict, field: str):
    import webapp_edit

    with pytest.raises(auth.WebAppError) as caught:
        getattr(webapp_edit, parse)(_raw_json(raw))
    error = caught.value
    assert error.status_code == 422
    assert error.field == field
    assert "อักขระพิเศษ" in error.message


def test_patch_returns_409_when_the_pending_delete_all_changes_under_it(web, monkeypatch):
    client, engine, _ = web
    seed(engine)
    tx_id = _ids(engine, A)[1]
    started = client.post(
        "/api/me/delete-all", content=b"{}", headers={**headers(), "content-type": "application/json"}
    )
    assert started.status_code == 200
    monkeypatch.setattr(routes, "invalidate_pending_action", lambda *args, **kwargs: False)

    response = _patch(client, tx_id, BASE_EDIT)

    assert response.status_code == 409
    assert response.json() == {"code": "CONFLICT", "message": auth.ERROR_MESSAGES["CONFLICT"]}
    with Session(engine) as session:
        assert session.get(Transaction, tx_id).amount_satang == 2050  # rolled back
