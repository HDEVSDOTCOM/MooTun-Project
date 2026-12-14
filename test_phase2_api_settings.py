"""Phase 2 contracts for Mini App settings writes: feedback, CSV export link, and two-step delete-all."""

from __future__ import annotations

import csv
from datetime import date, datetime, timedelta, timezone
import hashlib
import io
import json

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import app as app_module
import repository
import webapp_routes as routes
from models import (
    ExportToken,
    PendingAction,
    PendingTransaction,
    ProcessedWebhookEvent,
    SavingsGoal,
    Transaction,
    UserFeedback,
)
from repository import WEB_CONFIRM_DELETE_ALL_TTL, purge_expired_records
from test_webapp import A, B, EMPTY, NOW, TOKEN_B, TOKEN_EMPTY, assert_secure, headers, seed, web  # noqa: F401

REQ_1 = "0123456789abcdef0123456789abcdef"
REQ_2 = "fedcba9876543210fedcba9876543210"
BASE_URL = "https://mootoon.example"

BASE_FEEDBACK = {
    "request_id": REQ_1,
    "rating": 5,
    "comment": "  ใช้ง่ายดีครับ  ",
}


def _json_request(client, method: str, path: str, body=None, *, token=None, raw: bytes | None = None):
    content = raw if raw is not None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    auth_headers = headers(token) if token is not None else headers()
    return client.request(
        method,
        path,
        content=content,
        headers={**auth_headers, "content-type": "application/json"},
    )


def _post_feedback(client, body=None, *, token=None, raw: bytes | None = None):
    return _json_request(client, "POST", "/api/me/feedback", body, token=token, raw=raw)


def _post_export(client, body=None, *, token=None, raw: bytes | None = None):
    return _json_request(
        client,
        "POST",
        "/api/me/export",
        {} if body is None and raw is None else body,
        token=token,
        raw=raw,
    )


def _post_delete_all(client, body=None, *, token=None, raw: bytes | None = None):
    return _json_request(
        client,
        "POST",
        "/api/me/delete-all",
        {} if body is None and raw is None else body,
        token=token,
        raw=raw,
    )


def _post_delete_all_confirm(client, body=None, *, token=None, raw: bytes | None = None):
    return _json_request(client, "POST", "/api/me/delete-all/confirm", body, token=token, raw=raw)


def _post_delete_all_cancel(client, body=None, *, token=None, raw: bytes | None = None):
    return _json_request(client, "POST", "/api/me/delete-all/cancel", body, token=token, raw=raw)


def _web_key(owner: str, route: str, request_id: str) -> str:
    digest = hashlib.sha256(f"{owner}|{route}|{request_id}".encode("utf-8")).hexdigest()
    return f"web:{digest}"


def _user_counts(engine, owner: str) -> dict[str, int]:
    with Session(engine) as session:
        return {
            "transactions": int(
                session.scalar(select(func.count(Transaction.id)).where(Transaction.line_user_id == owner)) or 0
            ),
            "savings": int(
                session.scalar(select(func.count(SavingsGoal.id)).where(SavingsGoal.line_user_id == owner)) or 0
            ),
            "drafts": int(
                session.scalar(
                    select(func.count()).select_from(PendingTransaction).where(PendingTransaction.line_user_id == owner)
                )
                or 0
            ),
            "actions": int(
                session.scalar(
                    select(func.count()).select_from(PendingAction).where(PendingAction.line_user_id == owner)
                )
                or 0
            ),
            "exports": int(
                session.scalar(select(func.count(ExportToken.id)).where(ExportToken.line_user_id == owner)) or 0
            ),
            "feedback": int(
                session.scalar(select(func.count(UserFeedback.id)).where(UserFeedback.line_user_id == owner)) or 0
            ),
        }


# ---------------------------------------------------------------------------
# POST /api/me/feedback
# ---------------------------------------------------------------------------


def test_post_feedback_creates_row_and_replays_idempotently(web):
    client, engine, _ = web
    response = _post_feedback(client, BASE_FEEDBACK)
    assert response.status_code == 204
    assert response.content == b""
    assert_secure(response)

    expected_key = _web_key(A, "POST /api/me/feedback", REQ_1)
    with Session(engine) as session:
        rows = list(session.scalars(select(UserFeedback).where(UserFeedback.line_user_id == A)))
        assert len(rows) == 1
        assert rows[0].rating == 5
        assert rows[0].comment == "ใช้ง่ายดีครับ"
        claim = session.get(ProcessedWebhookEvent, expected_key)
        assert claim is not None
        assert claim.reply_sent is True
        assert claim.response_text == str(rows[0].id)
        assert claim.response_messages is None

    # Replay with same request_id returns 204 without inserting a duplicate or invalidating a fresh delete-all!
    started = _post_delete_all(client)
    assert started.status_code == 200
    action_id = started.json()["action_id"]

    replay = _post_feedback(client, BASE_FEEDBACK)
    assert replay.status_code == 204
    with Session(engine) as session:
        assert session.scalar(select(func.count(UserFeedback.id)).where(UserFeedback.line_user_id == A)) == 1
        active = session.get(PendingAction, A)
        assert active is not None and active.action_id == action_id

    # Blank/whitespace comment normalizes to None; null comment accepted.
    second = _post_feedback(client, {"request_id": REQ_2, "rating": 1, "comment": "   "})
    assert second.status_code == 204
    with Session(engine) as session:
        latest = session.scalars(
            select(UserFeedback).where(UserFeedback.line_user_id == A).order_by(UserFeedback.id.desc())
        ).first()
        assert latest is not None and latest.rating == 1 and latest.comment is None
        # New feedback invalidated the active confirm_delete_all!
        assert session.get(PendingAction, A) is None


def test_post_feedback_invalidates_only_confirm_delete_all_and_handles_occ_conflict(web, monkeypatch):
    client, engine, _ = web
    seed(engine)

    # confirm_delete and draft stay untouched
    tx_id = client.get("/api/me/transactions/recent", headers=headers()).json()["items"][0]["id"]
    with Session(engine) as session:
        repository.create_pending_transaction(
            A,
            transaction_type="expense",
            amount=None,
            category="อาหาร",
            description="ร่าง",
            occurred_on=date(2026, 10, 10),
            now=NOW,
            session=session,
        )
        repository.create_pending_action(
            A, action_type="confirm_delete", target_transaction_id=tx_id, now=NOW, session=session
        )
        session.commit()

    assert _post_feedback(client, {"request_id": "a" * 32, "rating": 4, "comment": None}).status_code == 204
    with Session(engine) as session:
        action = session.get(PendingAction, A)
        assert action is not None and action.action_type == "confirm_delete"
        assert session.get(PendingTransaction, A) is not None

    # undo_delete stays untouched
    with Session(engine) as session:
        session.query(PendingAction).filter_by(line_user_id=A).delete()
        repository.delete_transaction_with_undo(A, tx_id, now=NOW, session=session)
        session.commit()
    assert _post_feedback(client, {"request_id": "b" * 32, "rating": 3, "comment": "ดี"}).status_code == 204
    with Session(engine) as session:
        action = session.get(PendingAction, A)
        assert action is not None and action.action_type == "undo_delete"

    # OCC loser during confirm_delete_all invalidation -> 409 CONFLICT, nothing inserted, request_id unclaimed
    started = _post_delete_all(client)
    assert started.status_code == 200
    real_add = routes.add_user_feedback

    def _lose_occ(*args, **kwargs):
        raise repository.PendingActionConflictError("lost race")

    monkeypatch.setattr(routes, "add_user_feedback", _lose_occ)
    before_fb = _user_counts(engine, A)["feedback"]
    conflict = _post_feedback(client, {"request_id": "c" * 32, "rating": 5, "comment": "แข่งกัน"})
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "CONFLICT"
    assert _user_counts(engine, A)["feedback"] == before_fb
    with Session(engine) as session:
        assert session.get(ProcessedWebhookEvent, _web_key(A, "POST /api/me/feedback", "c" * 32)) is None
    monkeypatch.setattr(routes, "add_user_feedback", real_add)


@pytest.mark.parametrize(
    "change, expected_field",
    [
        ({"rating": True}, "rating"),
        ({"rating": False}, "rating"),
        ({"rating": 0}, "rating"),
        ({"rating": 6}, "rating"),
        ({"rating": -1}, "rating"),
        ({"rating": "5"}, "rating"),
        ({"rating": 4.5}, "rating"),
        ({"rating": None}, "rating"),
        ({"comment": "ก" * 1001}, "comment"),
        ({"comment": 123}, "comment"),
        ({"comment": True}, "comment"),
        ({"request_id": "short"}, "request_id"),
        ({"request_id": "0123456789ABCDEF0123456789abcdef"}, "request_id"),
        ({"extra": "x"}, "body"),
    ],
)
def test_post_feedback_validation_rejects_bad_rating_and_fields_without_claiming(web, change, expected_field):
    client, engine, _ = web
    response = _post_feedback(client, {**BASE_FEEDBACK, **change})
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "INVALID_FIELD"
    assert body["field"] == expected_field
    assert body["message"] and body["message"] != "ข้อมูลไม่ถูกต้อง"
    assert _user_counts(engine, A)["feedback"] == 0
    with Session(engine) as session:
        assert list(session.scalars(select(ProcessedWebhookEvent))) == []


# ---------------------------------------------------------------------------
# POST /api/me/export
# ---------------------------------------------------------------------------


def test_post_export_mints_capability_url_and_downloads_csv_for_owner_only(web, monkeypatch):
    client, engine, _ = web
    seed(engine)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", BASE_URL + "///")
    monkeypatch.setattr(app_module, "_utc_now", lambda: NOW)
    assert app_module._export_base_url() == BASE_URL

    response = _post_export(client)
    assert response.status_code == 200
    assert_secure(response)
    payload = response.json()
    assert set(payload) == {"url"}
    url = payload["url"]
    assert url.startswith(BASE_URL + "/export/")
    token = url.rsplit("/", 1)[-1]
    assert len(token) == 43
    assert A not in url

    # Downloading via /export/{token} returns UTF-8-SIG CSV containing only user A's transactions.
    dl = client.get(f"/export/{token}")
    assert dl.status_code == 200
    assert dl.headers["content-type"] == "text/csv; charset=utf-8"
    assert dl.headers["content-disposition"] == 'attachment; filename="mootoon_export.csv"'
    assert dl.content.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(dl.content.decode("utf-8-sig"), newline="")))
    assert rows[0] == ["วันที่", "ประเภท", "หมวดหมู่", "รายการ", "จำนวนเงิน", "บันทึกเมื่อ", "เวลาเกิดรายการ",
                       "บัญชี", "บัญชีปลายทาง"]
    assert len(rows) == 3  # header + 2 seeded transactions for A
    csv_text = dl.content.decode("utf-8-sig")
    assert "อาหาร A" in csv_text
    assert "รายรับ A" in csv_text
    assert "ความลับ B" not in csv_text
    assert A not in csv_text and B not in csv_text


@pytest.mark.parametrize(
    "env_value",
    [
        None,
        "",
        "http://mootoon.example",
        "https://user:pass@mootoon.example",
        "https://mootoon.example?x=1",
        "https://mootoon.example#frag",
        "https://mootoon.example\\path",
    ],
)
def test_post_export_returns_503_when_render_external_url_missing_or_invalid(web, monkeypatch, env_value):
    client, engine, _ = web
    seed(engine)
    if env_value is None:
        monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    else:
        monkeypatch.setenv("RENDER_EXTERNAL_URL", env_value)

    response = _post_export(client)
    assert response.status_code == 503
    assert response.json()["code"] == "DATA_UNAVAILABLE"
    assert _user_counts(engine, A)["exports"] == 0


def test_post_export_returns_404_when_user_has_no_transactions_even_with_goal_or_feedback(web, monkeypatch):
    client, engine, _ = web
    monkeypatch.setenv("RENDER_EXTERNAL_URL", BASE_URL)

    # Completely empty user
    res_empty = _post_export(client, token=TOKEN_EMPTY)
    assert res_empty.status_code == 404
    assert res_empty.json()["code"] == "NOT_FOUND"

    # User with savings goal + feedback + draft, still 0 transactions -> 404 and no ExportToken minted
    with Session(engine) as session:
        repository.set_savings_goal(EMPTY, "ออม", "1000", session=session)
        repository.add_user_feedback(EMPTY, 5, comment="ดี", now=NOW, session=session)
        repository.create_pending_transaction(
            EMPTY,
            transaction_type="expense",
            amount=None,
            category="อาหาร",
            description="ร่าง",
            occurred_on=date(2026, 10, 10),
            now=NOW,
            session=session,
        )
        session.commit()

    res_non_tx = _post_export(client, token=TOKEN_EMPTY)
    assert res_non_tx.status_code == 404
    assert _user_counts(engine, EMPTY)["exports"] == 0


# ---------------------------------------------------------------------------
# POST /api/me/delete-all, /confirm, /cancel
# ---------------------------------------------------------------------------


def test_delete_all_start_returns_404_when_no_data_and_2min_ttl_when_data_exists(web):
    client, engine, _ = web
    seed(engine)

    # Empty user -> 404 NOT_FOUND and no PendingAction created
    empty_res = _post_delete_all(client, token=TOKEN_EMPTY)
    assert empty_res.status_code == 404
    assert empty_res.json()["code"] == "NOT_FOUND"
    assert _user_counts(engine, EMPTY)["actions"] == 0

    # User with only feedback (0 transactions) still has data -> 200 with transaction_count == 0
    assert _post_feedback(client, {"request_id": REQ_1, "rating": 5, "comment": None}, token=TOKEN_EMPTY).status_code == 204
    fb_only = _post_delete_all(client, token=TOKEN_EMPTY)
    assert fb_only.status_code == 200
    fb_data = fb_only.json()
    assert fb_data["transaction_count"] == 0
    assert fb_data["version"] == 1
    assert len(fb_data["action_id"]) == 32
    assert datetime.fromisoformat(fb_data["expires_at"]) == NOW + WEB_CONFIRM_DELETE_ALL_TTL
    assert WEB_CONFIRM_DELETE_ALL_TTL == timedelta(minutes=2)

    # User A with 2 transactions; starting while another action exists replaces it and increments version
    with Session(engine) as session:
        tx_id = session.scalars(select(Transaction.id).where(Transaction.line_user_id == A)).first()
        repository.create_pending_action(
            A, action_type="confirm_delete", target_transaction_id=tx_id, now=NOW, session=session
        )
        session.commit()

    first = _post_delete_all(client)
    assert first.status_code == 200
    first_body = first.json()
    assert set(first_body) == {"action_id", "version", "transaction_count", "expires_at"}
    assert first_body["version"] == 2
    assert first_body["transaction_count"] == 2
    assert datetime.fromisoformat(first_body["expires_at"]) == NOW + timedelta(minutes=2)

    # Restarting delete-all replaces action_id and bumps version again
    second = _post_delete_all(client)
    assert second.status_code == 200
    second_body = second.json()
    assert second_body["version"] == 3
    assert second_body["action_id"] != first_body["action_id"]


def test_delete_all_confirm_guards_wrong_user_without_start_stale_expired_and_repeated(web, monkeypatch):
    client, engine, _ = web
    seed(engine)

    # 1. Confirm without start -> 409 CONFLICT, nothing deleted
    no_start = _post_delete_all_confirm(client, {"action_id": "a" * 32, "version": 1})
    assert no_start.status_code == 409
    assert no_start.json()["code"] == "CONFLICT"
    assert _user_counts(engine, A)["transactions"] == 2

    # Start delete-all for user A
    started = _post_delete_all(client)
    assert started.status_code == 200
    info = started.json()
    action_id = info["action_id"]
    version = info["version"]

    # 2. Wrong user (B trying to confirm A's action_id+version) -> 409 CONFLICT, neither A nor B wiped
    wrong_user = _post_delete_all_confirm(client, {"action_id": action_id, "version": version}, token=TOKEN_B)
    assert wrong_user.status_code == 409
    assert wrong_user.json()["code"] == "CONFLICT"
    assert _user_counts(engine, A)["transactions"] == 2
    assert _user_counts(engine, B)["transactions"] >= 1

    # 3. Stale version (after restarting delete-all) -> 409 CONFLICT, nothing deleted
    restarted = _post_delete_all(client).json()
    stale_ver = _post_delete_all_confirm(client, {"action_id": action_id, "version": version})
    assert stale_ver.status_code == 409
    assert stale_ver.json()["code"] == "CONFLICT"
    mismatch_ver = _post_delete_all_confirm(
        client, {"action_id": restarted["action_id"], "version": restarted["version"] + 1}
    )
    assert mismatch_ver.status_code == 409
    assert _user_counts(engine, A)["transactions"] == 2

    # 4. Expired at exact 2-minute boundary -> 409 CONFLICT, nothing deleted
    monkeypatch.setattr(routes, "utc_now", lambda: NOW + timedelta(minutes=2))
    expired = _post_delete_all_confirm(
        client, {"action_id": restarted["action_id"], "version": restarted["version"]}
    )
    assert expired.status_code == 409
    assert expired.json()["code"] == "CONFLICT"
    assert _user_counts(engine, A)["transactions"] == 2

    # Fresh start at T+2m, confirm succeeds -> 204, then repeated confirm -> 409
    fresh = _post_delete_all(client).json()
    ok = _post_delete_all_confirm(client, {"action_id": fresh["action_id"], "version": fresh["version"]})
    assert ok.status_code == 204
    assert ok.content == b""
    assert _user_counts(engine, A)["transactions"] == 0

    repeated = _post_delete_all_confirm(client, {"action_id": fresh["action_id"], "version": fresh["version"]})
    assert repeated.status_code == 409
    assert repeated.json()["code"] == "CONFLICT"


def test_delete_all_confirm_wipes_only_owner_revokes_export_and_keeps_processed_events(web, monkeypatch):
    client, engine, _ = web
    seed(engine)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", BASE_URL)
    monkeypatch.setattr(app_module, "_utc_now", lambda: NOW)

    # Give both A and B every kind of user-scoped data plus processed webhook/web events
    export_a = _post_export(client).json()["url"].rsplit("/", 1)[-1]
    export_b = _post_export(client, token=TOKEN_B).json()["url"].rsplit("/", 1)[-1]
    assert _post_feedback(client, {"request_id": REQ_1, "rating": 5, "comment": "ของ A"}).status_code == 204
    assert _post_feedback(client, {"request_id": REQ_2, "rating": 4, "comment": "ของ B"}, token=TOKEN_B).status_code == 204

    with Session(engine) as session:
        repository.create_pending_transaction(
            A,
            transaction_type="expense",
            amount=None,
            category="อาหาร",
            description="ร่าง A",
            occurred_on=date(2026, 10, 10),
            now=NOW,
            session=session,
        )
        repository.create_pending_transaction(
            B,
            transaction_type="expense",
            amount=None,
            category="อาหาร",
            description="ร่าง B",
            occurred_on=date(2026, 10, 10),
            now=NOW,
            session=session,
        )
        repository.set_savings_goal(B, "เป้า B", "5000", session=session)
        session.add(
            ProcessedWebhookEvent(
                webhook_event_id="chat-evt-keep",
                processed_at=NOW,
                reply_sent=True,
                response_text=None,
                response_messages=None,
            )
        )
        session.commit()

    counts_b_before = _user_counts(engine, B)
    with Session(engine) as session:
        event_ids_before = set(session.scalars(select(ProcessedWebhookEvent.webhook_event_id)))
    assert len(event_ids_before) >= 3

    started = _post_delete_all(client).json()
    confirmed = _post_delete_all_confirm(client, {"action_id": started["action_id"], "version": started["version"]})
    assert confirmed.status_code == 204
    assert_secure(confirmed)

    # All of A's user tables are empty
    assert _user_counts(engine, A) == {
        "transactions": 0,
        "savings": 0,
        "drafts": 0,
        "actions": 0,
        "exports": 0,
        "feedback": 0,
    }
    # A's export capability is immediately revoked; B's still works!
    assert client.get(f"/export/{export_a}").status_code == 404
    assert client.get(f"/export/{export_b}").status_code == 200

    # B's data is completely untouched
    assert _user_counts(engine, B) == counts_b_before

    # ProcessedWebhookEvent rows (both chat and web:) are preserved
    with Session(engine) as session:
        event_ids_after = set(session.scalars(select(ProcessedWebhookEvent.webhook_event_id)))
    assert event_ids_after == event_ids_before


def test_delete_all_cancel_only_cancels_matching_active_confirm_delete_all(web, monkeypatch):
    client, engine, _ = web
    seed(engine)

    # Cancel when absent -> 409
    assert _post_delete_all_cancel(client, {"action_id": "a" * 32, "version": 1}).status_code == 409

    # Cancel must NOT delete a single-row confirm_delete or undo_delete even with exact action_id + version!
    with Session(engine) as session:
        tx_id = session.scalars(select(Transaction.id).where(Transaction.line_user_id == A)).first()
        repository.create_pending_action(
            A, action_type="confirm_delete", target_transaction_id=tx_id, now=NOW, session=session
        )
        single = session.get(PendingAction, A)
        single_id, single_ver = single.action_id, single.version
        session.commit()

    wrong_type = _post_delete_all_cancel(client, {"action_id": single_id, "version": single_ver})
    assert wrong_type.status_code == 409
    assert wrong_type.json()["code"] == "CONFLICT"
    with Session(engine) as session:
        still_there = session.get(PendingAction, A)
        assert still_there is not None and still_there.action_id == single_id

    # Start real confirm_delete_all
    started = _post_delete_all(client).json()
    # Wrong user cannot cancel A's confirmation
    assert (
        _post_delete_all_cancel(
            client, {"action_id": started["action_id"], "version": started["version"]}, token=TOKEN_B
        ).status_code
        == 409
    )
    # Wrong version cannot cancel
    assert (
        _post_delete_all_cancel(
            client, {"action_id": started["action_id"], "version": started["version"] + 1}
        ).status_code
        == 409
    )

    # Exact owner + action_id + version cancels -> 204, data intact, subsequent confirm or cancel -> 409
    cancelled = _post_delete_all_cancel(client, {"action_id": started["action_id"], "version": started["version"]})
    assert cancelled.status_code == 204
    assert cancelled.content == b""
    assert _user_counts(engine, A)["transactions"] == 2
    assert _user_counts(engine, A)["actions"] == 0

    assert (
        _post_delete_all_cancel(
            client, {"action_id": started["action_id"], "version": started["version"]}
        ).status_code
        == 409
    )
    assert (
        _post_delete_all_confirm(
            client, {"action_id": started["action_id"], "version": started["version"]}
        ).status_code
        == 409
    )

    # Expired confirm_delete_all cannot be cancelled (returns 409)
    restarted = _post_delete_all(client).json()
    monkeypatch.setattr(routes, "utc_now", lambda: NOW + timedelta(minutes=2))
    assert (
        _post_delete_all_cancel(
            client, {"action_id": restarted["action_id"], "version": restarted["version"]}
        ).status_code
        == 409
    )


@pytest.mark.parametrize(
    "endpoint",
    ["/api/me/delete-all/confirm", "/api/me/delete-all/cancel"],
)
@pytest.mark.parametrize(
    "body, expected_field",
    [
        ({"action_id": "short", "version": 1}, "action_id"),
        ({"action_id": "A" * 32, "version": 1}, "action_id"),
        ({"action_id": "g" * 32, "version": 1}, "action_id"),
        ({"action_id": 123, "version": 1}, "action_id"),
        ({"action_id": "a" * 32, "version": True}, "version"),
        ({"action_id": "a" * 32, "version": False}, "version"),
        ({"action_id": "a" * 32, "version": 0}, "version"),
        ({"action_id": "a" * 32, "version": -1}, "version"),
        ({"action_id": "a" * 32, "version": "1"}, "version"),
        ({"action_id": "a" * 32, "version": 1.0}, "version"),
        ({"action_id": "a" * 32, "version": 2_147_483_648}, "version"),
        ({"action_id": "a" * 32}, "body"),
        ({"action_id": "a" * 32, "version": 1, "extra": 1}, "body"),
    ],
)
def test_delete_all_action_endpoints_validate_hex32_and_json_int_version(web, endpoint, body, expected_field):
    client, engine, _ = web
    seed(engine)
    started = _post_delete_all(client).json()

    res = _json_request(client, "POST", endpoint, body)
    assert res.status_code == 422
    err = res.json()
    assert err["code"] == "INVALID_FIELD"
    assert err["field"] == expected_field
    assert err["message"] and err["message"] != "ข้อมูลไม่ถูกต้อง"

    # Active pending action and transactions remain untouched
    with Session(engine) as session:
        active = session.get(PendingAction, A)
        assert active is not None and active.action_id == started["action_id"]
    assert _user_counts(engine, A)["transactions"] == 2


@pytest.mark.parametrize(
    "path, valid_body",
    [
        ("/api/me/feedback", BASE_FEEDBACK),
        ("/api/me/export", {}),
        ("/api/me/delete-all", {}),
        ("/api/me/delete-all/confirm", {"action_id": "a" * 32, "version": 1}),
        ("/api/me/delete-all/cancel", {"action_id": "a" * 32, "version": 1}),
    ],
)
def test_settings_write_routes_enforce_auth_no_query_body_cap_and_strict_keys(web, monkeypatch, path, valid_body):
    client, engine, state = web
    seed(engine)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", BASE_URL)

    # 1. Unauthenticated -> 401 before touching DB
    state["sql"].clear()
    unauth = client.post(path, json=valid_body)
    assert unauth.status_code == 401
    assert unauth.json()["code"] == "UNAUTHORIZED"
    assert state["sql"] == []
    assert_secure(unauth)

    # 2. Query string -> 400 INVALID_REQUEST before touching DB
    state["sql"].clear()
    with_query = _json_request(client, "POST", f"{path}?foo=bar", valid_body)
    assert with_query.status_code == 400
    assert with_query.json()["code"] == "INVALID_REQUEST"
    assert state["sql"] == []
    assert_secure(with_query)

    # 3. Extra unknown key -> 422 field 'body'
    extra_res = _json_request(client, "POST", path, {**valid_body, "unexpected": 1})
    assert extra_res.status_code == 422
    assert extra_res.json()["field"] == "body"

    # 4. Non-object JSON, empty raw bytes, malformed JSON, and oversized body -> 422 field 'body'
    for bad_raw in (b"", b"[]", b"null", b"{bad", b"{" + b" " * 5000 + b"}"):
        bad = _json_request(client, "POST", path, raw=bad_raw)
        assert bad.status_code == 422 and bad.json()["field"] == "body"


def test_feedback_web_idempotency_key_survives_purge_until_ttl(web):
    client, engine, _ = web
    assert _post_feedback(client, BASE_FEEDBACK).status_code == 204
    key = _web_key(A, "POST /api/me/feedback", REQ_1)

    with Session(engine) as session:
        purge_expired_records(session, NOW)
        session.commit()

    # Replay after purge still deduplicates!
    assert _post_feedback(client, BASE_FEEDBACK).status_code == 204
    assert _user_counts(engine, A)["feedback"] == 1
    with Session(engine) as session:
        claim = session.get(ProcessedWebhookEvent, key)
        assert claim is not None and claim.response_text is not None


def test_post_export_does_not_disturb_active_or_expired_draft_and_pending_action(web, monkeypatch):
    client, engine, _ = web
    seed(engine)
    monkeypatch.setenv("RENDER_EXTERNAL_URL", BASE_URL)

    with Session(engine) as session:
        tx_id = session.scalars(select(Transaction.id).where(Transaction.line_user_id == A)).first()
        repository.create_pending_transaction(
            A,
            transaction_type="expense",
            amount=None,
            category="อาหาร",
            description="ร่างค้าง",
            occurred_on=date(2026, 10, 10),
            now=NOW,
            session=session,
        )
        repository.create_pending_action(
            A, action_type="confirm_delete", target_transaction_id=tx_id, now=NOW, session=session
        )
        draft = session.get(PendingTransaction, A)
        action = session.get(PendingAction, A)
        # Even expired draft/action rows are left alone by export (read/token mint only)
        draft.expires_at = NOW - timedelta(seconds=1)
        action.expires_at = NOW - timedelta(seconds=1)
        session.commit()
        action_id = action.action_id
        draft_id = draft.draft_id

    res = _post_export(client)
    assert res.status_code == 200
    with Session(engine) as session:
        draft_after = session.get(PendingTransaction, A)
        action_after = session.get(PendingAction, A)
        assert draft_after is not None and draft_after.draft_id == draft_id
        assert action_after is not None and action_after.action_id == action_id


def test_delete_all_start_replaces_undo_delete_snapshot_and_only_expired_action_gives_404(web, monkeypatch):
    client, engine, _ = web

    # 1. User EMPTY has ONLY an expired PendingAction -> get_pending_action cleans it, summary has no data -> 404
    with Session(engine) as session:
        repository.create_pending_action(
            EMPTY, action_type="confirm_delete_all", target_transaction_id=0, now=NOW - timedelta(hours=1), session=session
        )
        session.commit()

    res_expired_only = _post_delete_all(client, token=TOKEN_EMPTY)
    assert res_expired_only.status_code == 404
    assert _user_counts(engine, EMPTY)["actions"] == 0

    # 2. User EMPTY has ONLY an active undo_delete snapshot (0 live transactions) -> has_any_data is True,
    #    delete-all replaces undo_delete with web_delete_all and clears snapshot columns!
    with Session(engine) as session:
        tx = repository.add_transaction(EMPTY, "expense", "80", "อาหาร", session=session)
        repository.delete_transaction_with_undo(EMPTY, tx.id, now=NOW, session=session)
        session.commit()

    res_undo = _post_delete_all(client, token=TOKEN_EMPTY)
    assert res_undo.status_code == 200
    body = res_undo.json()
    assert body["transaction_count"] == 0
    assert body["version"] == 2
    with Session(engine) as session:
        row = session.get(PendingAction, EMPTY)
        assert row is not None
        assert row.action_type == "web_delete_all"
        assert row.snapshot_transaction_id is None
        assert row.snapshot_amount_satang is None

    # 3. OCC race on start when create_pending_action / replace_pending_action_with_delete_all loses -> 409 CONFLICT
    monkeypatch.setattr(routes, "replace_pending_action_with_delete_all", lambda *a, **kw: False)
    race = _post_delete_all(client, token=TOKEN_EMPTY)
    assert race.status_code == 409
    assert race.json()["code"] == "CONFLICT"

