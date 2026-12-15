"""Sending transaction events to linked sheets: complete, once, in order, and never in the way."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

import app as app_module
import database
import repository
import sheet_store
import sheet_sync
import sheets_api
import webapp_routes as routes
from database import session_scope
from models import SheetLink, SheetOutbox, Transaction
from sheets_fakes import OTHER_SHEET, SHEET, FakeGoogle
from test_phase7_link import google, rid  # noqa: F401 - pytest fixture
from test_webapp import A, B, TOKEN_B, headers, web  # noqa: F401 - pytest fixture
from test_webhook import _post_text, _signed_body, webhook_client  # noqa: F401 - pytest fixture

USER = "U-alice"
TX = "/api/me/transactions"
EXPORT = "/api/me/sheet/export"
HEADER = list(sheet_sync.LEDGER_HEADER)
EVENT, NUMBER, DATE, TIME, KIND, CATEGORY, ACCOUNT, TO_ACCOUNT, AMOUNT, NOTE, NICKNAME, SAVED = range(1, 13)
CRON_SECRET = "cron-secret-for-tests"


def link(user=USER, sheet=SHEET, **values) -> int:
    with session_scope() as session:
        row = SheetLink(line_user_id=user, spreadsheet_id=sheet, status="active",
                        linked_at=datetime.now(timezone.utc), **values)
        session.add(row)
        session.flush()
        return row.id


def queue() -> list[SheetOutbox]:
    with session_scope() as session:
        return list(session.scalars(select(SheetOutbox).order_by(SheetOutbox.id)))


def the_link() -> SheetLink:
    with session_scope() as session:
        return session.scalars(select(SheetLink).order_by(SheetLink.id)).first()


def events(google, sheet=SHEET) -> list[str]:
    return [row[EVENT] for row in google.rows(sheet=sheet)[1:]]


def set_rows(**values) -> None:
    with session_scope() as session:
        session.execute(update(SheetOutbox).values(**values))


def let_time_pass() -> None:
    """Every lease and backoff is over."""

    past = datetime.now(timezone.utc) - timedelta(hours=1)
    with session_scope() as session:
        session.execute(update(SheetOutbox).where(SheetOutbox.leased_until.is_not(None)).values(leased_until=past))
        session.execute(update(SheetOutbox).where(SheetOutbox.next_attempt_at.is_not(None))
                        .values(next_attempt_at=past))


_event = iter(range(1, 10**6))


def say(client, text, user=USER):
    response = _post_text(client, f"evt-p7-{next(_event)}", user, text)
    assert response.status_code == 200
    return response


def press(client, data, user=USER):
    number = next(_event)
    body, signed = _signed_body({"events": [{
        "type": "postback", "webhookEventId": f"evt-p7-{number}", "timestamp": 1_793_500_000_000,
        "replyToken": f"rt-{number}", "source": {"type": "user", "userId": user}, "postback": {"data": data}}]})
    assert client.post("/webhook", content=body, headers=signed).status_code == 200


def add(client, token=None, **changes):
    body = {"request_id": rid(), "transaction_type": "expense", "amount_baht": "50", "category": "อาหาร",
            "description": "ข้าว", "occurred_on": "2026-10-09", "occurred_time": None, **changes}
    response = client.post(TX, headers=headers(token) if token else headers(), json=body)
    assert response.status_code == 201, response.text
    return response.json()


# -- every write path ----------------------------------------------------------------------------

def test_a_row_says_everything_about_the_transaction(webhook_client, google):
    client, _, _ = webhook_client
    link(nickname="น้องหมู")
    say(client, "กาแฟ 65.50 14:30")
    top, row = google.rows()
    assert top == HEADER and len(row) == len(HEADER)
    assert len(row[0]) == 32 and row[EVENT] == "บันทึก" and isinstance(row[NUMBER], int)
    assert (row[TIME], row[KIND], row[ACCOUNT], row[TO_ACCOUNT]) == ("14:30", "รายจ่าย", "บัญชีหลัก", "")
    assert row[AMOUNT] == 65.5 and isinstance(row[AMOUNT], float)
    assert row[NOTE] == "กาแฟ" and row[NICKNAME] == "น้องหมู"
    datetime.strptime(row[DATE], "%Y-%m-%d")
    datetime.strptime(row[SAVED], "%Y-%m-%d %H:%M:%S")
    assert USER not in str(google.rows())


def test_every_chat_path_reaches_the_sheet(webhook_client, google):
    client, _, _ = webhook_client
    link()
    say(client, "ข้าว 50")
    say(client, "กาแฟ 40\nชาไทย 20")                      # batch
    say(client, "แก้ 25")                                # part of the latest
    say(client, "แก้ ขนมปัง 30")                             # all of the latest
    say(client, "ลบล่าสุด")
    say(client, "ยืนยัน")
    say(client, "เลิกทำ")
    assert events(google) == ["บันทึก"] * 3 + ["แก้ไข"] * 2 + ["ลบ", "กู้คืน"]
    rows = google.rows()[1:]
    assert [row[AMOUNT] for row in rows] == [50, 40, 20, 25, 30, 30, 30]
    assert len({row[NUMBER] for row in rows[2:]}) == 1
    assert len({row[0] for row in rows}) == len(rows)

    number = rows[0][NUMBER]
    press(client, f"a=del&t={number}")
    with session_scope() as session:
        action = repository.get_pending_action(USER, now=datetime.now(timezone.utc), session=session).action.action_id
    press(client, f"a=undo&id={action}")
    assert events(google)[-2:] == ["ลบ", "กู้คืน"] and google.rows()[-1][NUMBER] == number


def test_a_draft_finished_later_and_a_transfer_reach_the_sheet(webhook_client, google):
    client, _, _ = webhook_client
    link()
    with session_scope() as session:
        repository.save_account(USER, session=session, name="เงินเก็บ", kind="savings", icon="other", hue="violet",
                                opening_balance_satang=0)
    say(client, "50")
    assert len(google.books[SHEET].tabs) == 1, "a draft is not a transaction"
    say(client, "รายจ่าย")
    say(client, "โอน 500 จากบัญชีหลักไปเงินเก็บ")
    assert events(google) == ["บันทึก", "บันทึก"]
    transfer = google.rows()[-1]
    assert (transfer[KIND], transfer[ACCOUNT], transfer[TO_ACCOUNT], transfer[AMOUNT]) == (
        "โอน", "บัญชีหลัก", "เงินเก็บ", 500)


def test_an_accepted_ai_proposal_reaches_the_sheet(webhook_client, google):
    from test_phase4_ai_storage import FakeProposal

    client, _, _ = webhook_client
    link()
    action = repository.create_ai_proposal(USER, FakeProposal(), now=datetime.now(timezone.utc))
    assert queue() == []
    press(client, f"a=ais&id={action.action_id}")
    assert events(google) == ["บันทึก"] and google.rows()[1][AMOUNT] == 85.5


def test_every_mini_app_path_reaches_the_sheet(web, google):
    client, _, _ = web
    link(A)
    item = add(client)
    edit = {key: item[key] for key in ("transaction_type", "amount_baht", "category", "description", "occurred_on",
                                       "occurred_time")}
    for method, amount in (("PUT", "60"), ("PATCH", "70")):
        assert client.request(method, f"{TX}/{item['id']}", headers=headers(),
                              json={**edit, "amount_baht": amount}).status_code == 200
    assert client.delete(f"{TX}/{item['id']}", headers=headers()).status_code == 204
    assert events(google) == ["บันทึก", "แก้ไข", "แก้ไข", "ลบ"]
    assert [row[AMOUNT] for row in google.rows()[1:]] == [50, 60, 70, 70]
    assert {row[NUMBER] for row in google.rows()[1:]} == {item["id"]}


def test_a_replayed_or_refused_write_adds_no_row(web, google):
    client, _, _ = web
    link(A)
    body = {"request_id": rid(), "transaction_type": "expense", "amount_baht": "50", "category": "อาหาร",
            "description": None, "occurred_on": "2026-10-09", "occurred_time": None}
    assert [client.post(TX, headers=headers(), json=body).status_code for _ in range(2)] == [201, 200]
    assert client.post(TX, headers=headers(), json={**body, "amount_baht": "0"}).status_code == 422
    assert client.delete(f"{TX}/999", headers=headers()).status_code == 404
    assert events(google) == ["บันทึก"]


def test_repository_paths_without_a_route_are_covered_too(webhook_client, google):
    link()
    first = repository.add_transaction(USER, "expense", "10", "อาหาร")
    repository.add_transaction(USER, "expense", "20", "อาหาร")
    repository.delete_latest_transaction(USER)
    assert repository.delete_transaction_by_id(USER, first.id)
    assert [row.event for row in queue()] == ["created", "created", "deleted", "deleted"]


def test_the_queue_is_part_of_the_same_transaction(webhook_client, google):
    link()
    with pytest.raises(RuntimeError), session_scope() as session:
        repository.add_transaction(USER, "expense", "10", "อาหาร", session=session)
        raise RuntimeError
    assert queue() == []


def test_delete_all_in_chat_leaves_one_last_row_and_nothing_of_the_user(webhook_client, google):
    client, engine, _ = webhook_client
    link(nickname="หมู")
    say(client, "ข้าว 50")
    google.status = 500
    say(client, "กาแฟ 40")                                # waits in the queue, then goes with Delete All
    google.status = None
    say(client, "ลบข้อมูลทั้งหมด")
    say(client, "ยืนยัน")
    assert events(google) == ["บันทึก", "ลบข้อมูลทั้งหมด"]
    last = google.rows()[-1]
    assert last[NUMBER] == last[AMOUNT] == last[NOTE] == "" and last[NICKNAME] == "หมู"
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(SheetLink)) == 0
        assert session.scalar(select(func.count()).select_from(SheetOutbox)) == 0


def test_delete_all_while_google_is_down_keeps_no_line_id_and_is_sent_later(web, google):
    client, _, _ = web
    link(A)
    add(client)
    google.status = 500
    started = client.post("/api/me/delete-all", headers=headers(), json={}).json()
    confirm = {key: started[key] for key in ("action_id", "version")}
    assert client.post("/api/me/delete-all/confirm", headers=headers(), json=confirm).status_code == 204
    closed = the_link()
    assert (closed.status, closed.line_user_id) == ("closed", None)
    row, = queue()
    assert row.event == "deleted_all" and row.payload == {}
    google.status = None
    let_time_pass()
    asyncio.run(sheet_sync.send_for([B]))                 # anybody's next event carries it
    assert events(google)[-1] == "ลบข้อมูลทั้งหมด"
    assert the_link() is None and queue() == []


def test_a_closed_link_that_never_gets_through_is_purged(webhook_client, google):
    link()
    now = datetime.now(timezone.utc)
    with session_scope() as session:
        sheet_store.close_for_delete_all(USER, now=now, session=session)
    with session_scope() as session:
        repository.purge_expired_records(session, now + timedelta(minutes=59))
    assert the_link() is not None
    with session_scope() as session:
        repository.purge_expired_records(session, now + timedelta(hours=1))
    assert the_link() is None and queue() == []


# -- text stays text, people stay apart ------------------------------------------------------------

@pytest.mark.parametrize("text", ["=SUM(A1)", "+66812345678", "-1", "@import", '=HYPERLINK("http://x","y")'])
def test_formula_like_text_lands_as_text(web, google, text):
    client, _, _ = web
    link(A, nickname=text)
    add(client, description=text)                         # the fake refuses anything but RAW
    assert google.rows()[1][NOTE] == google.rows()[1][NICKNAME] == text


def test_two_people_share_a_sheet_and_a_third_has_their_own(web, google):
    client, _, _ = web
    link(A, nickname="เอ")
    link(B, nickname="บี")
    add(client, description="ของเอ")
    add(client, TOKEN_B, description="ของบี")
    assert [(row[NOTE], row[NICKNAME]) for row in google.rows()[1:]] == [("ของเอ", "เอ"), ("ของบี", "บี")]
    with session_scope() as session:
        session.execute(update(SheetLink).where(SheetLink.line_user_id == B).values(spreadsheet_id=OTHER_SHEET))
    add(client, TOKEN_B, description="ชีตใหม่")
    assert [row[NOTE] for row in google.rows(sheet=OTHER_SHEET)[1:]] == ["ชีตใหม่"]
    assert len(google.rows()) == 3


def test_without_a_link_nothing_is_queued_and_google_is_not_called(webhook_client, google):
    client, _, replies = webhook_client
    say(client, "ข้าว 50")
    assert queue() == [] and google.calls == []
    assert len(replies) == 1


# -- once, in order, after failures ------------------------------------------------------------------

def test_a_lost_answer_does_not_duplicate_the_row(webhook_client, google):
    """The sheet took the rows but the database never heard: the retry looks before it writes."""

    client, _, _ = webhook_client
    link()
    google.lose_append = "after"
    say(client, "ข้าว 50")
    assert events(google) == ["บันทึก"]
    row, = queue()
    assert row.sent_at is None and row.leased_until is not None
    google.lose_append = None

    say(client, "กาแฟ 40")                                # inside the lease: nobody sends
    assert events(google) == ["บันทึก"]
    let_time_pass()
    google.status = 500                                   # the look itself fails: still not settled
    say(client, "สรุป")
    google.status = None
    let_time_pass()
    say(client, "สรุป")
    assert [row[NOTE] for row in google.rows()[1:]] == ["ข้าว", "กาแฟ"]
    assert all(row.sent_at is not None and row.payload is None for row in queue())


def test_a_crash_between_append_and_marking_sent_does_not_duplicate(webhook_client, google, monkeypatch):
    client, _, _ = webhook_client
    link()

    def crash(*_args):
        raise RuntimeError("the process died here")

    with monkeypatch.context() as patch:
        patch.setattr(sheet_sync, "_settle", crash)
        say(client, "ข้าว 50")
    assert events(google) == ["บันทึก"] and queue()[0].sent_at is None
    let_time_pass()
    asyncio.run(sheet_sync.send_for([USER]))
    assert events(google) == ["บันทึก"] and queue()[0].sent_at is not None


def test_an_append_that_never_arrived_is_sent_again(webhook_client, google):
    client, _, _ = webhook_client
    link()
    google.lose_append = "before"
    say(client, "ข้าว 50")
    assert google.rows() == [HEADER]
    google.lose_append = None
    let_time_pass()
    asyncio.run(sheet_sync.send_for([USER]))
    assert events(google) == ["บันทึก"]


def test_the_key_column_is_only_read_when_a_row_may_already_be_there(webhook_client, google):
    client, _, _ = webhook_client
    link()
    reads = []
    original = sheets_api.SheetsClient.read

    async def spy(self, spreadsheet, *ranges):
        reads.append(ranges)
        return await original(self, spreadsheet, *ranges)

    sheets_api.SheetsClient.read = spy
    try:
        say(client, "ข้าว 50")
        say(client, "กาแฟ 40")
        assert all("'MooTun'!A:A" not in ranges for ranges in reads)
    finally:
        sheets_api.SheetsClient.read = original


def test_two_senders_never_hold_the_same_rows(webhook_client, google):
    link_id = link()
    repository.add_transaction(USER, "expense", "10", "อาหาร")
    now = datetime.now(timezone.utc)
    with session_scope() as session:
        batch = sheet_store.claim_batch(link_id, now=now, session=session)
    with session_scope() as session:
        assert sheet_store.claim_batch(link_id, now=now, ignore_backoff=True, session=session) is None
    # The lease ran out and somebody else took over: the late answer changes nothing.
    later = now + sheet_store.LEASE + timedelta(seconds=1)
    with session_scope() as session:
        newer = sheet_store.claim_batch(link_id, now=later, session=session)
    assert newer is not None and newer.maybe_in_sheet
    with session_scope() as session:
        sheet_store.finish_batch(batch, now=later, session=session)
    assert queue()[0].sent_at is None
    with session_scope() as session:
        sheet_store.finish_batch(newer, now=later, session=session)
    assert queue()[0].sent_at is not None


def test_backoff_grows_and_holds_the_order(webhook_client, google):
    client, _, _ = webhook_client
    link()
    google.status = 429
    waits = []
    for _ in range(7):
        before = datetime.now(timezone.utc)
        say(client, "ข้าว 50")
        waits.append(round((sheet_store.utc(queue()[0].next_attempt_at) - before).total_seconds() / 60))
        let_time_pass()
    assert waits == [1, 5, 30, 120, 360, 360, 360]
    say(client, "กาแฟ 1")
    google.status = None
    calls = len(google.calls)
    say(client, "กาแฟ 2")                                  # still waiting: the newest does not jump ahead
    assert len(google.calls) == calls
    let_time_pass()
    say(client, "กาแฟ 3")
    assert [row[AMOUNT] for row in google.rows()[1:]] == [50] * 7 + [1, 2, 3]
    assert the_link().status == "active"


def test_a_long_queue_goes_in_batches(webhook_client, google, monkeypatch):
    monkeypatch.setattr(sheet_store, "BATCH_SIZE", 2)
    link()
    for amount in range(1, 6):
        repository.add_transaction(USER, "expense", amount, "อาหาร")
    asyncio.run(sheet_sync.send_for([USER]))
    assert [row[AMOUNT] for row in google.rows()[1:]] == [1, 2, 3, 4, 5]
    assert sum(call.endswith(":append") for call in google.calls) == 3


# -- Google problems never reach the recording ---------------------------------------------------------

@pytest.mark.parametrize("status", [400, 401, 403, 404, 429, 500])
def test_chat_answers_and_saves_whatever_google_says(webhook_client, google, status):
    client, engine, replies = webhook_client
    link()
    google.status = status
    say(client, "ข้าว 50")
    assert "ข้าว" in replies[0][1]
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(Transaction)) == 1


def test_a_hanging_google_costs_at_most_the_budget_after_the_reply(webhook_client, google, monkeypatch):
    client, _, replies = webhook_client
    link()
    google.hang = True
    started = []
    original = sheet_sync.send_for

    async def timed(users):
        assert len(replies) == 1, "the reply goes out first"
        begin = time.monotonic()
        await original(users)
        started.append(time.monotonic() - begin)

    monkeypatch.setattr(sheet_sync, "send_for", timed)
    say(client, "ข้าว 50")
    assert started and started[0] <= sheet_sync.SEND_BUDGET_SECONDS
    assert queue()[0].sent_at is None and the_link().status == "active"


def test_a_database_problem_while_sending_is_swallowed(webhook_client, google, monkeypatch, caplog):
    client, _, replies = webhook_client
    link()

    def broken(_users):
        raise RuntimeError("postgres://user:secret@host exploded")

    monkeypatch.setattr(sheet_sync, "_links", broken)
    say(client, "ข้าว 50")
    asyncio.run(sheet_sync.send_everything())
    assert len(replies) == 1 and "secret@host" not in caplog.text


def test_our_own_key_problem_never_blames_the_users_sheet(webhook_client, google):
    client, _, _ = webhook_client
    link()
    google.status, google.reason = 403, "SERVICE_DISABLED"
    say(client, "ข้าว 50")
    assert the_link().status == "active"


# -- a sheet that needs its owner ------------------------------------------------------------------------

@pytest.mark.parametrize("access,reason", [("viewer", "denied"), ("none", "denied"), ("gone", "missing")])
def test_lost_access_stops_sending_tells_once_and_resumes_complete(webhook_client, google, access, reason):
    client, _, replies = webhook_client
    cards = []
    original = app_module.reply_messages

    async def keep(reply_token, messages, token):
        cards.append(messages)
        await original(reply_token, messages, token)

    app_module.reply_messages, restore = keep, original
    try:
        link()
        say(client, "ข้าว 1")
        google.books[SHEET].access = access
        say(client, "ข้าว 2")
        assert (the_link().status, the_link().last_error) == ("error", reason)
        assert len(cards[-1]) == 1, "found out only after this reply"
        calls = len(google.calls)
        say(client, "ข้าว 3")
        assert len(cards[-1]) == 2 and "ส่งรายการลงชีตไม่ได้" in str(cards[-1][1])
        assert "quickReply" in cards[-1][1] and "quickReply" not in cards[-1][0]
        say(client, "ข้าว 4")
        assert len(cards[-1]) == 1, "told once"
        assert len(google.calls) == calls, "a stopped link is not tried again"
    finally:
        app_module.reply_messages = restore
    google.books[SHEET].access = "editor"
    with session_scope() as session:
        sheet_store.resume(USER, session=session)
    asyncio.run(sheet_sync.send_for([USER]))
    assert [row[AMOUNT] for row in google.rows()[1:]] == [1, 2, 3, 4]


def test_a_changed_header_stops_sending_without_touching_the_sheet(webhook_client, google):
    client, _, _ = webhook_client
    link()
    say(client, "ข้าว 1")
    google.type("MooTun", "B1", "เปลี่ยนเอง")
    before = [list(row) for row in google.rows()]
    say(client, "ข้าว 2")
    assert (the_link().status, the_link().last_error) == ("error", "header")
    assert google.rows() == before


def test_a_deleted_ledger_tab_is_made_again(webhook_client, google):
    client, _, _ = webhook_client
    link()
    say(client, "ข้าว 1")
    del google.books[SHEET].tabs["MooTun"], google.books[SHEET].ids["MooTun"]
    say(client, "ข้าว 2")
    assert google.rows()[0] == HEADER and [row[AMOUNT] for row in google.rows()[1:]] == [2]


def test_a_sheet_that_keeps_refusing_the_rows_stops_in_the_end(webhook_client, google, monkeypatch):
    client, _, _ = webhook_client
    link()

    async def refuse(*_args):
        raise sheets_api.SheetsError(sheets_api.INVALID)

    monkeypatch.setattr(sheets_api.SheetsClient, "append", refuse)
    say(client, "ข้าว 50")
    for _ in range(sheet_store.MAX_REFUSALS - 2):
        let_time_pass()
        asyncio.run(sheet_sync.send_for([USER]))
    assert the_link().status == "active"
    let_time_pass()
    asyncio.run(sheet_sync.send_for([USER]))
    assert (the_link().status, the_link().last_error) == ("error", "write")


def test_the_mini_app_is_told_once_and_settings_keeps_the_state(web, google):
    client, _, _ = web
    link(A)
    assert "sheet_stopped" not in client.get("/api/me/summary", headers=headers()).json()
    google.books[SHEET].access = "none"
    add(client)
    assert client.get("/api/me/summary", headers=headers()).json()["sheet_stopped"] is True
    assert "sheet_stopped" not in client.get("/api/me/summary", headers=headers(TOKEN_B)).json()
    assert client.post("/api/me/sheet/notice-seen", headers=headers(), json={"x": 1}).status_code == 422
    assert client.post("/api/me/sheet/notice-seen", headers=headers(), json={}).status_code == 204
    assert "sheet_stopped" not in client.get("/api/me/summary", headers=headers()).json()
    state = client.get("/api/me/sheet", headers=headers()).json()["link"]
    assert state["status"] == "error" and state["queued"] == 1
    google.books[SHEET].access = "editor"
    assert client.post("/api/me/sheet/resume", headers=headers(), json={}).json()["link"]["status"] == "active"
    assert events(google) == ["บันทึก"]
    assert client.get("/api/me/sheet", headers=headers()).json()["link"]["queued"] == 0


def test_unlinking_drops_the_queue_and_keeps_the_rows(web, google):
    client, _, _ = web
    link(A)
    add(client)
    google.status = 500
    add(client)
    google.status = None
    assert client.request("DELETE", "/api/me/sheet", headers=headers(), json={"confirm": True}).status_code == 204
    assert queue() == [] and the_link() is None
    add(client)
    assert events(google) == ["บันทึก"]


# -- cron and retention ------------------------------------------------------------------------------------

def test_the_cron_sends_what_is_left_for_everybody(webhook_client, google, monkeypatch):
    client, _, _ = webhook_client
    monkeypatch.setenv("CRON_SECRET", CRON_SECRET)
    link()
    link("U-bob", OTHER_SHEET)
    google.status = 500
    say(client, "ข้าว 50")
    say(client, "กาแฟ 40", "U-bob")
    google.status = None
    assert len(queue()) == 2
    for wrong in ({}, {"Authorization": "Bearer nope"}, {"Authorization": CRON_SECRET}):
        calls = len(google.calls)
        assert client.get("/internal/purge", headers=wrong).status_code == 401
        assert len(google.calls) == calls
    # The rows are still in their backoff; once a day is too rare to respect it.
    assert client.get("/internal/purge", headers={"Authorization": f"Bearer {CRON_SECRET}"}).status_code == 204
    assert events(google) == ["บันทึก"] and events(google, OTHER_SHEET) == ["บันทึก"]


def test_one_broken_sheet_does_not_hold_up_the_others(webhook_client, google):
    link()
    link("U-bob", OTHER_SHEET)
    repository.add_transaction(USER, "expense", 1, "อาหาร")
    repository.add_transaction("U-bob", "expense", 2, "อาหาร")
    google.books[SHEET].access = "gone"
    asyncio.run(sheet_sync.send_everything())
    assert [row[AMOUNT] for row in google.rows(sheet=OTHER_SHEET)[1:]] == [2]


@pytest.mark.parametrize("status,reason", [(429, None), (401, None)])
def test_a_shared_limit_stops_the_whole_run(webhook_client, google, status, reason):
    link()
    link("U-bob", OTHER_SHEET)
    repository.add_transaction(USER, "expense", 1, "อาหาร")
    repository.add_transaction("U-bob", "expense", 2, "อาหาร")
    google.status, google.reason = status, reason
    asyncio.run(sheet_sync.send_everything())
    assert len(google.calls) == 1


def test_the_cron_still_purges_when_google_hangs(webhook_client, google, monkeypatch):
    client, _, _ = webhook_client
    monkeypatch.setenv("CRON_SECRET", CRON_SECRET)
    monkeypatch.setattr(sheet_sync, "CRON_LINK_SECONDS", 0.05)
    link()
    repository.add_transaction(USER, "expense", 1, "อาหาร")
    google.hang = True
    purged = []
    monkeypatch.setattr(app_module, "_purge_now", lambda: purged.append(True))
    assert client.get("/internal/purge", headers={"Authorization": f"Bearer {CRON_SECRET}"}).status_code == 204
    assert purged == [True]


def test_retention_of_the_queue(webhook_client, google):
    client, _, _ = webhook_client
    link()
    say(client, "ข้าว 1")
    now = datetime.now(timezone.utc)
    google.books[SHEET].access = "none"
    say(client, "ข้าว 2")
    for days, left in ((13, 2), (15, 1), (29, 1), (31, 0)):
        with session_scope() as session:
            repository.purge_expired_records(session, now + timedelta(days=days))
        assert len(queue()) == left, days
    assert the_link() is not None


def test_nothing_about_the_rows_is_logged(webhook_client, google, caplog):
    client, _, _ = webhook_client
    caplog.set_level(logging.DEBUG)
    link()
    say(client, "จ่าย 4321 ความลับ")
    google.status = 500
    say(client, "จ่าย 4321 ความลับ")
    own = [record.getMessage() for record in caplog.records if record.name in ("mootoon", "httpx")]
    assert any("sending failed" in line for line in own)
    for line in own:
        assert SHEET not in line and "ความลับ" not in line and USER not in line and "4321" not in line


# -- export ------------------------------------------------------------------------------------------------

def export(client, request_id=None):
    return client.post(EXPORT, headers=headers(), json={"request_id": request_id or rid()})


def test_export_matches_the_csv(web, google, monkeypatch):
    import csv
    import io

    client, _, _ = web
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://mootun.example")
    monkeypatch.setattr(app_module, "_utc_now", lambda: routes.utc_now())
    add(client, description="=SUM(A1)", amount_baht="1234.50", occurred_time="08:05")
    add(client, transaction_type="income", category="เงินเดือน", description=None, occurred_on="2026-10-01")
    add(client, TOKEN_B, description="ของคนอื่น")
    link(A)
    done = export(client)
    assert done.status_code == 200 and done.json() == {"tab": "MooTun export 2026-10-10", "rows": 2}
    sheet = google.rows("MooTun export 2026-10-10")
    url = client.post("/api/me/export", headers=headers(), json={}).json()["url"]
    file = client.get(url.removeprefix("https://mootun.example"))
    parsed = list(csv.reader(io.StringIO(file.content.decode("utf-8-sig"))))
    shown = [[f"{cell:.2f}" if isinstance(cell, float) else cell for cell in row] for row in sheet]
    assert [[cell.removeprefix("'") for cell in row] for row in parsed] == shown
    assert shown[2][3] == "=SUM(A1)" and "ของคนอื่น" not in str(sheet)
    assert "MooTun" not in google.books[SHEET].tabs, "the ledger is not part of an export"


def test_each_export_gets_its_own_tab_and_a_repeat_does_not(web, google):
    client, _, _ = web
    add(client)
    link(A)
    request_id = rid()
    first = export(client, request_id).json()
    assert export(client, request_id).json() == first
    assert export(client).json()["tab"] == "MooTun export 2026-10-10 (2)"
    assert sum("export" in title for title in google.books[SHEET].tabs) == 2


def test_export_needs_a_link_and_rows(web, google):
    client, _, _ = web
    assert export(client).json()["message"] == "ยังไม่ได้เชื่อมชีต"
    link(A)
    response = export(client)
    assert response.status_code == 404 and response.json()["message"] == "ยังไม่มีรายการสำหรับส่งออก"
    assert google.calls == []


def test_a_failed_export_leaves_no_half_tab_and_may_run_again(web, google, monkeypatch):
    client, _, _ = web
    monkeypatch.setattr(sheet_sync, "EXPORT_CHUNK", 1)
    add(client)
    add(client)
    link(A)
    original = sheets_api.SheetsClient.write
    calls = []

    async def second_fails(self, *args):
        calls.append(args)
        if len(calls) == 2:
            raise sheets_api.SheetsError(sheets_api.UNAVAILABLE)
        await original(self, *args)

    monkeypatch.setattr(sheets_api.SheetsClient, "write", second_fails)
    request_id = rid()
    assert export(client, request_id).status_code == 503
    assert not any("export" in title for title in google.books[SHEET].tabs)
    assert export(client, request_id).json()["rows"] == 2
    assert len(google.rows("MooTun export 2026-10-10")) == 3


def test_export_to_a_sheet_without_access_says_what_to_do(web, google):
    client, _, _ = web
    add(client)
    link(A)
    google.books[SHEET].access = "viewer"
    response = export(client)
    assert response.status_code == 422 and "Editor" in response.json()["message"]


def test_the_engine_is_the_tests_own(webhook_client):
    assert "webhook-test.db" in str(database.engine.url)
