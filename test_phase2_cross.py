"""Cross-feature integration contracts spanning Chat, Mini App APIs, auth cache, and retention."""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import re
from pathlib import Path

from sqlalchemy.orm import Session

import app as app_module
from line_fakes import LineRecorder
from models import PendingAction, ProcessedWebhookEvent, Transaction
from repository import purge_expired_records
from test_webapp import A, B, NOW, TOKEN_B, assert_secure, headers, seed, web  # noqa: F401
import webapp_edit

SECRET = "test-secret"
BASE_URL = "https://mootoon.example"


def _webhook_post(client, *events):
    body = json.dumps({"events": list(events)}, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )
    signature = base64.b64encode(
        hmac.new(SECRET.encode("utf-8"), body, hashlib.sha256).digest()
    ).decode("ascii")
    return client.post(
        "/webhook",
        content=body,
        headers={"content-type": "application/json", "x-line-signature": signature},
    )


def _text_event(event_id: str, message: str, *, user: str = A, ts: datetime = NOW) -> dict:
    return {
        "type": "message",
        "webhookEventId": event_id,
        "timestamp": int(ts.timestamp() * 1000),
        "replyToken": f"rt-{event_id}",
        "source": {"type": "user", "userId": user},
        "message": {"type": "text", "id": f"m-{event_id}", "text": message},
    }


def _postback_event(event_id: str, data: str, *, user: str = A, ts: datetime = NOW) -> dict:
    return {
        "type": "postback",
        "webhookEventId": event_id,
        "timestamp": int(ts.timestamp() * 1000),
        "replyToken": f"rt-{event_id}",
        "source": {"type": "user", "userId": user},
        "postback": {"data": data},
    }


def _json_req(client, method: str, path: str, body: dict, *, token: str | None = None):
    auth_headers = headers(token) if token is not None else headers()
    return client.request(
        method,
        path,
        content=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={**auth_headers, "content-type": "application/json"},
    )


def test_amount_normalizer_parity_between_python_and_typescript():
    """Ensure frontend/src/amount.ts and webapp_edit.py share identical constants and messages."""
    ts_src = (
        Path(__file__).resolve().parent / "frontend" / "src" / "amount.ts"
    ).read_text(encoding="utf-8")
    assert r"const PLAIN_AMOUNT = /^[0-9]+(?:\.[0-9]{1,2})?$/;" in ts_src
    assert r"const GROUPED_AMOUNT = /^[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]{1,2})?$/;" in ts_src
    assert r"const TOO_MANY_DECIMALS = /^(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)\.[0-9]{3,}$/;" in ts_src
    assert f"const MAX_INTEGER_DIGITS = {webapp_edit.MAX_INTEGER_DIGITS};" in ts_src
    assert r"\d" not in ts_src

    expected_messages = (
        "กรุณากรอกจำนวนเงิน",
        "กรุณาระบุทศนิยมไม่เกิน 2 ตำแหน่ง",
        "คั่นหลักพันด้วยลูกน้ำไม่ถูกต้อง เช่น 1,200.50",
        "รูปแบบจำนวนเงินไม่ถูกต้อง เช่น 120 หรือ 1,200.50",
        "จำนวนเงินมากเกินไป (ไม่เกิน 999,999,999.99 บาท)",
        "จำนวนเงินต้องมากกว่า 0 บาท",
    )
    for msg in expected_messages:
        assert msg in ts_src


def test_miniapp_add_then_chat_partial_edit_and_web_delete_receipt_undo_flow(web, monkeypatch):
    """Add in Mini App -> partial edit in chat -> delete in Mini App -> chat receipt -> undo."""
    client, engine, state = web
    line = LineRecorder().install(monkeypatch, app_module)
    monkeypatch.setattr(app_module, "_utc_now", lambda: NOW)

    # 1. Create a transaction via Mini App POST /api/me/transactions (verifies token once).
    add_resp = _json_req(
        client,
        "POST",
        "/api/me/transactions",
        {
            "request_id": "1" * 32,
            "transaction_type": "expense",
            "amount_baht": "๑,๒๐๐.๕๐",
            "category": "อาหาร",
            "description": "ชาบูกับเพื่อน",
            "occurred_on": "2026-10-10",
            "occurred_time": None,
        },
    )
    assert add_resp.status_code == 201
    assert_secure(add_resp)
    tx_id = add_resp.json()["id"]
    assert len(state["calls"]) == 1

    # 2. Partial edit in chat updates only the amount on that Mini-App-created row and strikes old value.
    edit_resp = _webhook_post(client, _text_event("ev-cross-edit", "แก้ 950"))
    assert edit_resp.status_code == 200
    edit_card = json.dumps(line.messages[-1][-1], ensure_ascii=False)
    assert "แก้ไขสำเร็จ" in edit_card
    assert "-฿950" in edit_card
    assert "-฿1,200.5" in edit_card  # struck-through previous amount via format_amount
    assert '"decoration": "line-through"' in edit_card

    # 3. Mini App GET sees the updated 950.00 amount using the cached LIFF token verification (0 extra LINE calls).
    item_resp = client.get(f"/api/me/transactions/{tx_id}", headers=headers())
    assert item_resp.status_code == 200
    assert item_resp.json()["amount_baht"] == "950.00"
    assert item_resp.json()["description"] == "ชาบูกับเพื่อน"
    assert len(state["calls"]) == 1

    # 4. Delete from Mini App (also hits auth cache), then send chat delete receipt and undo via postback.
    del_resp = client.delete(f"/api/me/transactions/{tx_id}", headers=headers())
    assert del_resp.status_code == 204
    assert len(state["calls"]) == 1

    receipt_resp = _webhook_post(client, _text_event("ev-cross-del-rcpt", f"ลบรายการ #{tx_id} แล้ว"))
    assert receipt_resp.status_code == 200
    del_card = json.dumps(line.messages[-1][-1], ensure_ascii=False)
    assert "ลบสำเร็จ" in del_card
    match = re.search(r"a=undo&id=([0-9a-f]{32})", del_card)
    assert match is not None

    undo_resp = _webhook_post(client, _postback_event("ev-cross-undo", f"a=undo&id={match.group(1)}"))
    assert undo_resp.status_code == 200
    assert "กู้คืนสำเร็จ" in json.dumps(line.messages[-1][-1], ensure_ascii=False)

    # Restored row is immediately visible in Mini App with its edited 950.00 amount.
    restored = client.get(f"/api/me/transactions/{tx_id}", headers=headers())
    assert restored.status_code == 200
    assert restored.json()["amount_baht"] == "950.00"


def test_chat_batch_entry_crosses_into_miniapp_summary_export_and_two_step_delete_all(
    web, monkeypatch
):
    """Batch save in chat -> Mini App summary & CSV export -> Chat vs Web delete-all OCC interaction."""
    client, engine, state = web
    LineRecorder().install(monkeypatch, app_module)
    monkeypatch.setattr(app_module, "_utc_now", lambda: NOW)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", BASE_URL)
    seed(engine)  # user B also has data that must remain isolated

    # 1. Multi-line batch in chat saves 3 items atomically under date header.
    batch_text = "เมื่อวาน\nกะเพรา 55\nชาไทย 45\nได้ค่าขนม 500"
    w_resp = _webhook_post(client, _text_event("ev-cross-batch", batch_text))
    assert w_resp.status_code == 200

    # 2. Mini App summary and CSV export reflect exact batch totals for user A only.
    summary = client.get("/api/me/summary", headers=headers()).json()
    assert summary["income_baht"] == "600.01"  # 100.01 seeded + 500.00 batch
    assert summary["expense_baht"] == "120.50"  # 20.50 seeded + 55.00 + 45.00 batch

    export_resp = _json_req(client, "POST", "/api/me/export", {})
    assert export_resp.status_code == 200
    csv_path = export_resp.json()["url"].removeprefix(BASE_URL)
    csv_body = client.get(csv_path).text
    assert "กะเพรา" in csv_body and "ชาไทย" in csv_body and "ได้ค่าขนม" in csv_body
    assert "B only" not in csv_body  # B's description never leaked

    # 3. Start two-step delete-all in Mini App, then supersede it from chat (`ลบล่าสุด` -> confirm_delete):
    #    Mini App's stale confirm token must fail closed with 409 CONFLICT without deleting data.
    started = _json_req(client, "POST", "/api/me/delete-all", {}).json()
    assert started["transaction_count"] == 5  # 2 seeded + 3 batch

    assert _webhook_post(client, _text_event("ev-cross-del-latest", "ลบล่าสุด")).status_code == 200
    stale_confirm = _json_req(
        client,
        "POST",
        "/api/me/delete-all/confirm",
        {"action_id": started["action_id"], "version": started["version"]},
    )
    assert stale_confirm.status_code == 409
    assert stale_confirm.json()["code"] == "CONFLICT"

    # 4. Restart delete-all in Mini App and confirm cleanly: wipes A, revokes CSV link, preserves B.
    restarted = _json_req(client, "POST", "/api/me/delete-all", {}).json()
    ok_confirm = _json_req(
        client,
        "POST",
        "/api/me/delete-all/confirm",
        {"action_id": restarted["action_id"], "version": restarted["version"]},
    )
    assert ok_confirm.status_code == 204
    assert client.get(csv_path).status_code == 404
    assert client.get("/api/me/transactions/recent", headers=headers()).json()["items"] == []
    assert len(client.get("/api/me/transactions/recent", headers=headers(TOKEN_B)).json()["items"]) == 1


def test_mixed_chat_and_web_processed_events_under_retention_purge(web, monkeypatch):
    """purge_expired_records clears sent chat caches, keeps web: response_text until TTL, and ages both out."""
    client, engine, _ = web
    LineRecorder().install(monkeypatch, app_module)
    monkeypatch.setattr(app_module, "_utc_now", lambda: NOW)

    # Create one web idempotency row (reply_sent=True, response_text=<tx_id>) and one chat webhook row.
    tx_resp = _json_req(
        client,
        "POST",
        "/api/me/transactions",
        {
            "request_id": "a" * 32,
            "transaction_type": "expense",
            "amount_baht": "40",
            "category": "เดินทาง",
            "description": "วิน",
            "occurred_on": "2026-10-10",
            "occurred_time": None,
        },
    )
    assert tx_resp.status_code == 201
    created_id = tx_resp.json()["id"]

    assert _webhook_post(client, _text_event("ev-purge-chat", "ข้าว 50")).status_code == 200

    with Session(engine) as session:
        # Simulate a leftover response_text on a sent chat row alongside the web: row.
        chat_row = session.get(ProcessedWebhookEvent, "ev-purge-chat")
        assert chat_row is not None and chat_row.reply_sent is True
        chat_row.response_text = "leftover"
        chat_row.processed_at = NOW
        web_rows = [
            row
            for row in session.query(ProcessedWebhookEvent).all()
            if row.webhook_event_id.startswith("web:")
        ]
        assert len(web_rows) == 1
        web_key = web_rows[0].webhook_event_id
        web_rows[0].processed_at = NOW
        session.commit()

    # Before TTL: purge clears leftover chat cache but preserves web: response_text so replay returns 200.
    with Session(engine) as session:
        res_before = purge_expired_records(now=NOW + timedelta(days=1), session=session)
        session.commit()
    assert res_before.webhook_caches_cleared == 1
    assert res_before.webhook_events_deleted == 0

    replay = _json_req(
        client,
        "POST",
        "/api/me/transactions",
        {
            "request_id": "a" * 32,
            "transaction_type": "expense",
            "amount_baht": "40",
            "category": "เดินทาง",
            "description": "วิน",
            "occurred_on": "2026-10-10",
            "occurred_time": None,
        },
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == created_id

    # After 14-day TTL: both sent chat and web: rows age out together.
    with Session(engine) as session:
        res_after = purge_expired_records(now=NOW + timedelta(days=15), session=session)
        session.commit()
        assert res_after.webhook_events_deleted == 2
        assert session.get(ProcessedWebhookEvent, "ev-purge-chat") is None
        assert session.get(ProcessedWebhookEvent, web_key) is None
