"""Phase 2 contracts for core Mini App writes: add transaction, savings goal, and savings progress."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import threading

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import repository
import webapp_routes as routes
from models import PendingAction, PendingTransaction, ProcessedWebhookEvent, SavingsGoal, Transaction
from repository import PurgeResult, purge_expired_records
from test_webapp import A, B, EMPTY, NOW, TOKEN_B, TOKEN_EMPTY, assert_secure, headers, seed, web  # noqa: F401

REQ_1 = "0123456789abcdef0123456789abcdef"
REQ_2 = "fedcba9876543210fedcba9876543210"

BASE_TX = {
    "request_id": REQ_1,
    "transaction_type": "expense",
    "amount_baht": "1,250.50",
    "category": "อาหาร",
    "description": "ข้าวมันไก่",
    "occurred_on": "2026-10-10",
    "occurred_time": None,
}

BASE_GOAL = {
    "title": "  กองทุนสำรองฉุกเฉิน  ",
    "target_baht": "๑๐,๐๐๐.๕๐",
    "deadline": "2027-12-31",
}

BASE_PROGRESS = {
    "request_id": REQ_1,
    "amount_baht": "๑,๒๐๐.๒๕",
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


def _post_tx(client, body=None, *, token=None, raw: bytes | None = None):
    return _json_request(client, "POST", "/api/me/transactions", body, token=token, raw=raw)


def _put_goal(client, body=None, *, token=None, raw: bytes | None = None):
    return _json_request(client, "PUT", "/api/me/savings", body, token=token, raw=raw)


def _post_progress(client, body=None, *, token=None, raw: bytes | None = None):
    return _json_request(client, "POST", "/api/me/savings/progress", body, token=token, raw=raw)


def _web_key(owner: str, route: str, request_id: str) -> str:
    digest = hashlib.sha256(f"{owner}|{route}|{request_id}".encode("utf-8")).hexdigest()
    return f"web:{digest}"


def _tx_count(engine, owner: str) -> int:
    with Session(engine) as session:
        return int(
            session.scalar(select(func.count(Transaction.id)).where(Transaction.line_user_id == owner))
            or 0
        )


def test_post_transaction_creates_exact_satang_and_replays_idempotently(web):
    client, engine, _ = web
    response = _post_tx(client, BASE_TX)
    assert response.status_code == 201
    assert_secure(response)
    created = response.json()
    assert created["transaction_type"] == "expense"
    assert created["amount_baht"] == "1250.50"
    assert created["category"] == "อาหาร"
    assert created["description"] == "ข้าวมันไก่"
    assert created["occurred_on"] == "2026-10-10"
    assert created["created_at"].endswith("+07:00")

    expected_key = _web_key(A, "POST /api/me/transactions", REQ_1)
    with Session(engine) as session:
        row = session.get(Transaction, created["id"])
        assert row is not None
        assert row.amount_satang == 125_050
        assert row.line_user_id == A
        claim = session.get(ProcessedWebhookEvent, expected_key)
        assert claim is not None
        assert claim.reply_sent is True
        assert claim.response_text == str(created["id"])
        assert claim.response_messages is None

    # Replay with same request_id returns 200 and same item without inserting a duplicate.
    replay = _post_tx(client, BASE_TX)
    assert replay.status_code == 200
    assert replay.json() == created
    assert _tx_count(engine, A) == 1


def test_post_transaction_replay_survives_purge_and_ages_out_after_ttl(web):
    client, engine, _ = web
    created = _post_tx(client, BASE_TX).json()
    expected_key = _web_key(A, "POST /api/me/transactions", REQ_1)

    with Session(engine) as session:
        # Also plant a legacy sent chat event with leftover response_text to ensure chat caches still clear.
        session.add(
            ProcessedWebhookEvent(
                webhook_event_id="chat-event-1",
                processed_at=NOW,
                reply_sent=True,
                response_text="บันทึกรายจ่าย 50 บาท",
                response_messages='[{"type":"text","text":"x"}]',
            )
        )
        session.commit()

    with Session(engine) as session:
        result = purge_expired_records(session, NOW)
        session.commit()
    assert result == PurgeResult(webhook_events_deleted=0, export_tokens_deleted=0, webhook_caches_cleared=1)

    with Session(engine) as session:
        web_claim = session.get(ProcessedWebhookEvent, expected_key)
        chat_claim = session.get(ProcessedWebhookEvent, "chat-event-1")
        assert web_claim is not None and web_claim.response_text == str(created["id"])
        assert chat_claim is not None and chat_claim.response_text is None and chat_claim.response_messages is None

    # Replay after purge run still returns 200 with the exact created item and no duplicate row!
    replay = _post_tx(client, BASE_TX)
    assert replay.status_code == 200
    assert replay.json() == created
    assert _tx_count(engine, A) == 1

    # After the 14-day TTL, web: rows age out along with other sent dedupe records.
    with Session(engine) as session:
        web_claim = session.get(ProcessedWebhookEvent, expected_key)
        web_claim.processed_at = NOW - timedelta(days=15)
        session.commit()
    with Session(engine) as session:
        aged = purge_expired_records(session, NOW)
        session.commit()
    assert aged.webhook_events_deleted == 1
    with Session(engine) as session:
        assert session.get(ProcessedWebhookEvent, expected_key) is None


def test_post_transaction_replay_after_item_deleted_returns_404_without_recreating(web):
    client, engine, _ = web
    created = _post_tx(client, BASE_TX).json()
    assert client.delete(f"/api/me/transactions/{created['id']}", headers=headers()).status_code == 204
    assert _tx_count(engine, A) == 0

    replay = _post_tx(client, BASE_TX)
    assert replay.status_code == 404
    assert replay.json()["code"] == "NOT_FOUND"
    assert _tx_count(engine, A) == 0


def test_user_isolation_allows_same_request_id_and_route_separation(web):
    client, engine, _ = web
    seed(engine)

    res_a = _post_tx(client, BASE_TX)
    res_b = _post_tx(client, {**BASE_TX, "amount_baht": "99"}, token=TOKEN_B)
    assert res_a.status_code == 201
    assert res_b.status_code == 201
    assert res_a.json()["id"] != res_b.json()["id"]
    assert res_a.json()["amount_baht"] == "1250.50"
    assert res_b.json()["amount_baht"] == "99.00"

    # Same request_id on POST /api/me/savings/progress does not collide with POST /api/me/transactions.
    prog_a = _post_progress(client, BASE_PROGRESS)
    assert prog_a.status_code == 200
    assert prog_a.json()["goal"]["saved_baht"] == "1300.26"

    # User B cannot see User A's created transaction.
    assert client.get(f"/api/me/transactions/{res_a.json()['id']}", headers=headers(TOKEN_B)).status_code == 404


def test_put_savings_creates_and_updates_preserving_progress_and_matches_get_shape(web):
    client, engine, _ = web

    # User EMPTY starts with no goal; PUT creates one.
    created = _put_goal(client, BASE_GOAL, token=TOKEN_EMPTY)
    assert created.status_code == 200
    assert_secure(created)
    body = created.json()
    assert set(body) == {"goal", "as_of"}
    assert body["goal"] == {
        "title": "กองทุนสำรองฉุกเฉิน",
        "target_baht": "10000.50",
        "saved_baht": "0.00",
        "remaining_baht": "10000.50",
        "progress_percent": "0.00",
        "deadline": "2027-12-31",
    }
    got = client.get("/api/me/savings", headers=headers(TOKEN_EMPTY))
    assert got.status_code == 200 and got.json() == body

    # Add progress, then update goal with null deadline and past/today/future deadline checks.
    prog = _post_progress(client, {"request_id": REQ_1, "amount_baht": "2,500.25"}, token=TOKEN_EMPTY)
    assert prog.status_code == 200
    assert prog.json()["goal"]["saved_baht"] == "2500.25"

    updated = _put_goal(
        client,
        {"title": "ทริปญี่ปุ่น", "target_baht": "5000", "deadline": None},
        token=TOKEN_EMPTY,
    )
    assert updated.status_code == 200
    assert updated.json()["goal"] == {
        "title": "ทริปญี่ปุ่น",
        "target_baht": "5000.00",
        "saved_baht": "2500.25",
        "remaining_baht": "2499.75",
        "progress_percent": "50.01",
        "deadline": None,
    }
    # Boundary deadline 2000-01-01 is accepted (>= 2000-01-01).
    earliest = _put_goal(
        client,
        {"title": "ทริปญี่ปุ่น", "target_baht": "5000", "deadline": "2000-01-01"},
        token=TOKEN_EMPTY,
    )
    assert earliest.status_code == 200
    assert earliest.json()["goal"]["deadline"] == "2000-01-01"
    with Session(engine) as session:
        goals = list(session.scalars(select(SavingsGoal).where(SavingsGoal.line_user_id == EMPTY)))
        assert len(goals) == 1
        assert goals[0].target_satang == 500_000
        assert goals[0].saved_satang == 250_025


def test_put_savings_concurrent_first_insert_integrity_error_returns_409(web, monkeypatch):
    client, _, _ = web

    def race_conflict(*args, **kwargs):
        raise IntegrityError("INSERT INTO savings_goals", {}, Exception("UNIQUE constraint failed"))

    monkeypatch.setattr(routes, "set_savings_goal", race_conflict)
    response = _put_goal(client, BASE_GOAL, token=TOKEN_EMPTY)
    assert response.status_code == 409
    assert response.json()["code"] == "CONFLICT"


def test_post_savings_progress_idempotent_replay_and_missing_goal_404(web):
    client, engine, _ = web
    seed(engine)

    # User EMPTY has no goal -> 404, and request_id is NOT permanently burned if rolled back!
    no_goal = _post_progress(client, BASE_PROGRESS, token=TOKEN_EMPTY)
    assert no_goal.status_code == 404
    assert no_goal.json()["code"] == "NOT_FOUND"
    with Session(engine) as session:
        assert session.get(ProcessedWebhookEvent, _web_key(EMPTY, "POST /api/me/savings/progress", REQ_1)) is None

    # After creating a goal, the same request_id succeeds for User EMPTY.
    assert _put_goal(client, BASE_GOAL, token=TOKEN_EMPTY).status_code == 200
    first = _post_progress(client, BASE_PROGRESS, token=TOKEN_EMPTY)
    assert first.status_code == 200
    assert first.json()["goal"]["saved_baht"] == "1200.25"

    # Replay with identical request_id does not add a second time, even after purge_expired_records runs.
    with Session(engine) as session:
        purge_expired_records(session, NOW)
        session.commit()
    second = _post_progress(client, BASE_PROGRESS, token=TOKEN_EMPTY)
    assert second.status_code == 200
    assert second.json()["goal"]["saved_baht"] == "1200.25"

    # A new request_id adds again.
    third = _post_progress(client, {"request_id": REQ_2, "amount_baht": "799.75"}, token=TOKEN_EMPTY)
    assert third.status_code == 200
    assert third.json()["goal"]["saved_baht"] == "2000.00"

    # If the goal is later deleted, replaying an already-claimed request_id returns 404.
    with Session(engine) as session:
        goal = session.scalar(select(SavingsGoal).where(SavingsGoal.line_user_id == EMPTY))
        session.delete(goal)
        session.commit()
    after_delete = _post_progress(client, BASE_PROGRESS, token=TOKEN_EMPTY)
    assert after_delete.status_code == 404


def test_savings_progress_that_replaces_unsettled_tries_counts_once(web):
    client, engine, _ = web
    ids = [character * 32 for character in "abcdef"]

    def add(amount, request_id, *replaces, token=TOKEN_EMPTY):
        body = {"request_id": request_id, "amount_baht": amount}
        response = _post_progress(client, {**body, "replaces": list(replaces)} if replaces else body, token=token)
        assert response.status_code == 200, response.text
        return response.json()["goal"]["saved_baht"]

    assert _put_goal(client, BASE_GOAL, token=TOKEN_EMPTY).status_code == 200
    assert add("500", "9" * 32) == "500.00"

    # The first try counted and only its answer was lost; more, then less than it.
    assert add("100", ids[0]) == "600.00"
    assert add("150.25", ids[1], ids[0]) == "650.25"
    assert add("20", ids[2], ids[1], ids[0]) == "520.00"
    # Sending the last one again, or an overtaken one arriving late, changes nothing.
    assert add("20", ids[2], ids[1], ids[0]) == "520.00"
    assert add("100", ids[0]) == "520.00"

    # The first try never arrived: nothing is taken back, and it counts for nothing if it still comes.
    assert add("50", ids[4], ids[3]) == "570.00"
    assert add("100", ids[3]) == "570.00"

    # Another owner's request_id is not theirs to take back.
    with Session(engine) as session:
        repository.set_savings_goal(A, "ของอีกคน", "10000", session=session)
        session.commit()
    assert add("10", ids[5], ids[4], token=None) == "10.00"
    assert repository.get_savings_goal(EMPTY).saved_satang == 57_000


def test_replaced_savings_progress_belongs_to_its_own_goal(web):
    client, engine, _ = web
    assert _put_goal(client, BASE_GOAL, token=TOKEN_EMPTY).status_code == 200
    _post_progress(client, BASE_PROGRESS, token=TOKEN_EMPTY)
    key = _web_key(EMPTY, "POST /api/me/savings/progress", REQ_1)
    with Session(engine) as session:
        # As if the goal had been deleted and set again since.
        claim = session.get(ProcessedWebhookEvent, key)
        goal = session.scalar(select(SavingsGoal).where(SavingsGoal.line_user_id == EMPTY))
        claim.response_text = f"{goal.id + 1}:120025"
        session.commit()
    again = _post_progress(client, {"request_id": REQ_2, "amount_baht": "1", "replaces": [REQ_1]}, token=TOKEN_EMPTY)
    assert again.json()["goal"]["saved_baht"] == "1201.25"


def test_atomic_savings_progress_has_no_lost_updates_and_guards_bigint_overflow(web):
    _, engine, _ = web
    with Session(engine) as session:
        repository.set_savings_goal(A, "ออมแข่งกัน", "10000", session=session)
        session.commit()

    # Deterministic proof that add_savings_progress uses a SQL-level increment rather than stale ORM state:
    # load a stale SavingsGoal in session_1, commit an increment in session_2, then call add_savings_progress in session_1.
    with Session(engine) as session_1, Session(engine) as session_2:
        stale = repository.get_savings_goal(A, session=session_1)
        assert stale is not None and stale.saved_satang == 0
        repository.add_savings_progress(A, "100.00", now=NOW, session=session_2)
        session_2.commit()

        updated = repository.add_savings_progress(A, "250.50", now=NOW, session=session_1)
        session_1.commit()
        assert updated.saved_satang == 35_050

    # Concurrent worker threads incrementing distinct request_ids via session_scope:
    barrier = threading.Barrier(4)

    def worker():
        barrier.wait()
        with repository.session_scope() as session:
            repository.add_savings_progress(A, "10.00", now=NOW, session=session)

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(worker) for _ in range(4)]
        for future in futures:
            future.result()

    with Session(engine) as session:
        goal = repository.get_savings_goal(A, session=session)
        assert goal is not None
        assert goal.saved_satang == 35_050 + 4_000

    # Guard signed 64-bit BigInteger overflow cleanly before hitting DB overflow errors.
    client, _, _ = web
    with Session(engine) as session:
        goal = session.scalar(select(SavingsGoal).where(SavingsGoal.line_user_id == A))
        goal.saved_satang = repository.MAX_BIGINT - 50
        session.commit()

    overflow = _post_progress(client, {"request_id": REQ_1, "amount_baht": "1.00"})
    assert overflow.status_code == 422
    assert overflow.json()["field"] == "amount_baht"
    with Session(engine) as session:
        goal = session.scalar(select(SavingsGoal).where(SavingsGoal.line_user_id == A))
        assert goal.saved_satang == repository.MAX_BIGINT - 50
        # Failed validation/overflow rolled back the request_id claim too.
        assert session.get(ProcessedWebhookEvent, _web_key(A, "POST /api/me/savings/progress", REQ_1)) is None


def test_pending_state_invalidation_and_occ_conflicts_across_writes(web, monkeypatch):
    client, engine, _ = web
    seed(engine)

    def seed_draft_and_action(action_type: str, target_id: int):
        with Session(engine) as session:
            session.query(PendingTransaction).filter_by(line_user_id=A).delete()
            session.query(PendingAction).filter_by(line_user_id=A).delete()
            repository.create_pending_transaction(
                A,
                transaction_type="expense",
                amount=None,
                category="อาหาร",
                description="ร่างค้างไว้",
                occurred_on=date(2026, 10, 10),
                now=NOW,
                session=session,
            )
            if action_type == "undo_delete":
                tx = session.scalars(select(Transaction).where(Transaction.line_user_id == A)).first()
                repository.delete_transaction_with_undo(A, tx.id, now=NOW, session=session)
            else:
                repository.create_pending_action(
                    A,
                    action_type=action_type,
                    target_transaction_id=target_id,
                    now=NOW,
                    session=session,
                )
            session.commit()

    # 1. POST /api/me/transactions invalidates confirm_delete and confirm_delete_all, leaves draft & undo_delete untouched.
    tx_id = client.get("/api/me/transactions/recent", headers=headers()).json()["items"][0]["id"]
    seed_draft_and_action("confirm_delete", tx_id)
    assert _post_tx(client, {**BASE_TX, "request_id": "a" * 32}).status_code == 201
    with Session(engine) as session:
        assert session.get(PendingAction, A) is None
        assert session.get(PendingTransaction, A) is not None

    seed_draft_and_action("confirm_delete_all", 0)
    assert _post_tx(client, {**BASE_TX, "request_id": "b" * 32}).status_code == 201
    with Session(engine) as session:
        assert session.get(PendingAction, A) is None
        assert session.get(PendingTransaction, A) is not None

    seed_draft_and_action("undo_delete", 0)
    assert _post_tx(client, {**BASE_TX, "request_id": "c" * 32}).status_code == 201
    with Session(engine) as session:
        action = session.get(PendingAction, A)
        assert action is not None and action.action_type == "undo_delete"
        assert session.get(PendingTransaction, A) is not None

    # 2. PUT /api/me/savings and POST /api/me/savings/progress invalidate confirm_delete_all,
    #    but keep confirm_delete, undo_delete, and draft untouched (matching chat).
    tx_id = client.get("/api/me/transactions/recent", headers=headers()).json()["items"][0]["id"]
    seed_draft_and_action("confirm_delete", tx_id)
    assert _put_goal(client, BASE_GOAL).status_code == 200
    assert _post_progress(client, {"request_id": "d" * 32, "amount_baht": "50"}).status_code == 200
    with Session(engine) as session:
        action = session.get(PendingAction, A)
        assert action is not None and action.action_type == "confirm_delete"
        assert session.get(PendingTransaction, A) is not None

    seed_draft_and_action("confirm_delete_all", 0)
    assert _put_goal(client, BASE_GOAL).status_code == 200
    with Session(engine) as session:
        assert session.get(PendingAction, A) is None
        assert session.get(PendingTransaction, A) is not None

    seed_draft_and_action("confirm_delete_all", 0)
    assert _post_progress(client, {"request_id": "e" * 32, "amount_baht": "50"}).status_code == 200
    with Session(engine) as session:
        assert session.get(PendingAction, A) is None
        assert session.get(PendingTransaction, A) is not None

    # 3. OCC conflict when invalidate_pending_action loses a race -> 409 CONFLICT and rolls back claim/write.
    seed_draft_and_action("confirm_delete_all", 0)
    monkeypatch.setattr(routes, "invalidate_pending_action", lambda *a, **kw: False)
    before_count = _tx_count(engine, A)
    conflict_tx = _post_tx(client, {**BASE_TX, "request_id": "f" * 32})
    assert conflict_tx.status_code == 409 and conflict_tx.json()["code"] == "CONFLICT"
    assert _tx_count(engine, A) == before_count
    with Session(engine) as session:
        assert session.get(ProcessedWebhookEvent, _web_key(A, "POST /api/me/transactions", "f" * 32)) is None

    conflict_goal = _put_goal(client, BASE_GOAL)
    assert conflict_goal.status_code == 409 and conflict_goal.json()["code"] == "CONFLICT"

    conflict_prog = _post_progress(client, {"request_id": "9" * 32, "amount_baht": "50"})
    assert conflict_prog.status_code == 409 and conflict_prog.json()["code"] == "CONFLICT"


@pytest.mark.parametrize(
    "change, expected_field",
    [
        ({"request_id": "short"}, "request_id"),
        ({"request_id": "0123456789ABCDEF0123456789abcdef"}, "request_id"),  # uppercase hex rejected
        ({"request_id": "g" * 32}, "request_id"),
        ({"request_id": 123}, "request_id"),
        ({"transaction_type": "move"}, "transaction_type"),
        ({"transaction_type": "transfer"}, "to_account_id"),
        ({"amount_baht": 120}, "amount_baht"),
        ({"amount_baht": 120.5}, "amount_baht"),
        ({"amount_baht": True}, "amount_baht"),
        ({"amount_baht": "0"}, "amount_baht"),
        ({"amount_baht": "-10"}, "amount_baht"),
        ({"amount_baht": "12,34"}, "amount_baht"),
        ({"amount_baht": "1.234"}, "amount_baht"),
        ({"amount_baht": "1000000000"}, "amount_baht"),
        ({"category": "เงินเดือน"}, "category"),  # income category on expense
        ({"category": "อาหาร A"}, "category"),  # non-taxonomy category rejected on new tx
        ({"category": "   "}, "category"),
        ({"description": "ก" * 501}, "description"),
        ({"description": 99}, "description"),
        ({"occurred_on": "2026-10-11"}, "occurred_on"),  # future relative to NOW (2026-10-10 Bangkok)
        ({"occurred_on": "1999-12-31"}, "occurred_on"),
        ({"occurred_on": "2026-02-30"}, "occurred_on"),
        ({"extra": "x"}, "body"),
    ],
)
def test_post_transaction_validation_before_claiming_request_id(web, change, expected_field):
    client, engine, _ = web
    response = _post_tx(client, {**BASE_TX, **change})
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "INVALID_FIELD"
    assert body["field"] == expected_field
    assert body["message"] and body["message"] != "ข้อมูลไม่ถูกต้อง"
    assert _tx_count(engine, A) == 0
    with Session(engine) as session:
        assert list(session.scalars(select(ProcessedWebhookEvent))) == []


@pytest.mark.parametrize(
    "change, expected_field",
    [
        ({"title": ""}, "title"),
        ({"title": "   "}, "title"),
        ({"title": "ก" * 201}, "title"),
        ({"title": 123}, "title"),
        ({"target_baht": 5000}, "target_baht"),
        ({"target_baht": 5000.25}, "target_baht"),
        ({"target_baht": "0"}, "target_baht"),
        ({"target_baht": "1,23"}, "target_baht"),
        ({"deadline": "1999-12-31"}, "deadline"),
        ({"deadline": "2026/12/31"}, "deadline"),
        ({"deadline": "2026-02-29"}, "deadline"),
        ({"deadline": ""}, "deadline"),
        ({"deadline": 20261231}, "deadline"),
        ({"extra": 1}, "body"),
    ],
)
def test_put_savings_validation(web, change, expected_field):
    client, engine, _ = web
    response = _put_goal(client, {**BASE_GOAL, **change}, token=TOKEN_EMPTY)
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "INVALID_FIELD"
    assert body["field"] == expected_field
    assert body["message"] and body["message"] != "ข้อมูลไม่ถูกต้อง"
    with Session(engine) as session:
        assert session.scalar(select(SavingsGoal).where(SavingsGoal.line_user_id == EMPTY)) is None


@pytest.mark.parametrize(
    "change, expected_field",
    [
        ({"request_id": "BAD"}, "request_id"),
        ({"amount_baht": 100}, "amount_baht"),
        ({"amount_baht": 100.5}, "amount_baht"),
        ({"amount_baht": "0"}, "amount_baht"),
        ({"amount_baht": "1,2,3"}, "amount_baht"),
        ({"extra": 1}, "body"),
        ({"replaces": REQ_2}, "replaces"),
        ({"replaces": [REQ_1]}, "replaces"),
        ({"replaces": [REQ_2, REQ_2]}, "replaces"),
        ({"replaces": ["BAD"]}, "replaces"),
        ({"replaces": [f"{number:032x}" for number in range(21)]}, "replaces"),
    ],
)
def test_post_savings_progress_validation_before_claiming_request_id(web, change, expected_field):
    client, engine, _ = web
    seed(engine)
    response = _post_progress(client, {**BASE_PROGRESS, **change})
    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "INVALID_FIELD"
    assert body["field"] == expected_field
    with Session(engine) as session:
        assert list(session.scalars(select(ProcessedWebhookEvent))) == []


@pytest.mark.parametrize(
    "method, path, valid_body",
    [
        ("POST", "/api/me/transactions", BASE_TX),
        ("PUT", "/api/me/savings", BASE_GOAL),
        ("POST", "/api/me/savings/progress", BASE_PROGRESS),
    ],
)
def test_new_write_routes_enforce_auth_no_query_body_cap_and_strict_keys(web, method, path, valid_body):
    client, engine, state = web
    seed(engine)

    # 1. No auth -> 401 before touching DB
    state["sql"].clear()
    unauth = client.request(method, path, json=valid_body)
    assert unauth.status_code == 401
    assert unauth.json()["code"] == "UNAUTHORIZED"
    assert state["sql"] == []
    assert_secure(unauth)

    # 2. Query string -> 400 INVALID_REQUEST (even ?month=2026-10 on POST /api/me/transactions)
    state["sql"].clear()
    with_query = _json_request(client, method, f"{path}?month=2026-10", valid_body)
    assert with_query.status_code == 400
    assert with_query.json()["code"] == "INVALID_REQUEST"
    assert state["sql"] == []
    assert_secure(with_query)

    # 3. Missing key -> 422 field 'body'
    first_key = next(iter(valid_body))
    missing = {k: v for k, v in valid_body.items() if k != first_key}
    missing_res = _json_request(client, method, path, missing)
    assert missing_res.status_code == 422
    assert missing_res.json()["field"] == "body"

    # 4. Malformed JSON & oversized body -> 422 field 'body'
    bad_json = _json_request(client, method, path, raw=b"{bad")
    assert bad_json.status_code == 422 and bad_json.json()["field"] == "body"

    oversized = _json_request(client, method, path, raw=b"{" + b" " * 5000 + b"}")
    assert oversized.status_code == 422 and oversized.json()["field"] == "body"
