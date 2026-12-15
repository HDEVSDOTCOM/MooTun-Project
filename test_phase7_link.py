"""Linking a Google Sheet: the code proves the user can edit it, and nothing of theirs is overwritten."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import app as app_module
import sheet_store
import sheet_sync
import sheets_api
import webapp_routes as routes
import webapp_sheets
from models import PendingAction, SheetLink
from sheets_fakes import CREDENTIALS, EMAIL, OTHER_URL, SHEET, SHEET_URL, FakeGoogle
from test_webapp import A, B, NOW, TOKEN_B, headers, web  # noqa: F401 - pytest fixture
from test_webhook import _post_text, webhook_client  # noqa: F401 - pytest fixture

STATE = "/api/me/sheet"
LINK = "/api/me/sheet/link"
VERIFY = "/api/me/sheet/verify"
RESUME = "/api/me/sheet/resume"
VERIFY_TAB = "MooTun-verify"


@pytest.fixture
def google(monkeypatch):
    return FakeGoogle().install(monkeypatch)


_request = iter(range(1, 10**6))


def rid() -> str:
    return f"{next(_request):032x}"


def start(client, token=None, url=SHEET_URL, request_id=None):
    return client.post(LINK, headers=headers(token) if token else headers(),
                       json={"request_id": request_id or rid(), "sheet_url": url})


def verify(client, token=None, request_id=None):
    return client.post(VERIFY, headers=headers(token) if token else headers(),
                       json={"request_id": request_id or rid()})


def unlink(client, token=None):
    return client.request("DELETE", STATE, headers=headers(token) if token else headers(), json={"confirm": True})


def code_of(response) -> str:
    return response.json()["link"]["challenge"]["code"]


def link_sheet(client, google, token=None, url=SHEET_URL, sheet=SHEET):
    google.type(VERIFY_TAB, "A1", code_of(start(client, token, url)), sheet)
    response = verify(client, token)
    assert response.status_code == 200, response.text
    assert response.json()["link"]["status"] == "active"


def links(engine) -> list[SheetLink]:
    with Session(engine) as session:
        return list(session.scalars(select(SheetLink).order_by(SheetLink.id)))


def test_feature_is_hidden_without_a_service_account(web):
    client, _, _ = web
    assert client.get(STATE, headers=headers()).json() == {"enabled": False}
    for response in (start(client), verify(client), client.post(RESUME, headers=headers(), json={}),
                     client.patch(STATE, headers=headers(), json={"nickname": None}), unlink(client)):
        assert response.status_code == 404


@pytest.mark.parametrize("raw", ["", "{", "[]", '{"client_email": "a@b"}',
                                 '{"client_email": "a@b", "private_key": "top-secret-key"}'])
def test_a_broken_key_keeps_the_feature_off_and_out_of_the_log(monkeypatch, caplog, raw):
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", raw)
    asyncio.run(sheets_api.open_client())
    assert sheets_api.client() is None
    assert "top-secret-key" not in caplog.text


def test_a_usable_key_turns_the_feature_on_at_startup(monkeypatch):
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_JSON", CREDENTIALS)

    async def open_and_close():
        await sheets_api.open_client()
        email = sheets_api.client().email
        await sheets_api.close_client()
        return email

    assert asyncio.run(open_and_close()) == EMAIL
    assert sheets_api.client() is None


def test_the_right_code_links_the_sheet_and_removes_the_verify_tab(web, google):
    client, engine, _ = web
    before = client.get(STATE, headers=headers()).json()
    assert before == {"enabled": True, "service_account_email": EMAIL, "link": None}

    started = start(client)
    assert started.status_code == 200
    challenge = started.json()["link"]["challenge"]
    assert len(challenge["code"]) == 6 and set(challenge["code"]) <= set(sheet_store.CODE_ALPHABET)
    assert challenge["tab"] == VERIFY_TAB and challenge["tries_left"] == 6
    assert google.rows(VERIFY_TAB)[2] == [sheet_sync.VERIFY_HELP]
    assert challenge["code"] not in str(google.books[SHEET].tabs)
    # LINE reloads the page when the user comes back from the Sheets app.
    assert client.get(STATE, headers=headers()).json() == started.json()

    google.type(VERIFY_TAB, "A1", f" {challenge['code'].lower()} ")
    done = verify(client)
    assert done.status_code == 200
    link = done.json()["link"]
    assert link["status"] == "active" and link["challenge"] is None and link["linked_at"].endswith("+07:00")
    assert google.rows() == [list(sheet_sync.LEDGER_HEADER)]
    assert VERIFY_TAB not in google.books[SHEET].tabs
    assert google.rows("Sheet1") == [["ของผู้ใช้"]]
    stored, = links(engine)
    assert stored.verify_code is None and stored.challenge_id is None


def test_knowing_the_link_is_not_enough(web, google):
    """B knows A's link, and the sheet is already shared with the bot, but B cannot type in it."""

    client, engine, _ = web
    link_sheet(client, google)
    assert start(client, TOKEN_B).status_code == 200
    for left in (5, 4, 3, 2, 1):
        response = verify(client, TOKEN_B)
        assert response.status_code == 422 and response.json()["field"] == "code"
        assert f"ตรวจสอบได้อีก {left} ครั้ง" in response.json()["message"]
    over = verify(client, TOKEN_B)
    assert over.status_code == 422 and over.json()["message"] == webapp_sheets.TOO_MANY_WRONG
    assert client.get(STATE, headers=headers(TOKEN_B)).json()["link"] is None
    assert verify(client, TOKEN_B).json()["message"] == webapp_sheets.CODE_EXPIRED
    assert [(row.line_user_id, row.status) for row in links(engine)] == [(A, "active")]


def test_a_wrong_code_then_the_right_one(web, google):
    client, _, _ = web
    code = code_of(start(client))
    google.type(VERIFY_TAB, "A1", "WRONGG")
    assert "ไม่ตรง" in verify(client).json()["message"]
    assert client.get(STATE, headers=headers()).json()["link"]["challenge"]["tries_left"] == 5
    google.type(VERIFY_TAB, "A1", code)
    assert verify(client).status_code == 200


def test_a_new_start_makes_the_old_code_useless(web, google):
    client, _, _ = web
    old, new = code_of(start(client)), code_of(start(client))
    assert old != new
    google.type(VERIFY_TAB, "A1", old)
    assert verify(client).status_code == 422


def test_the_code_expires_after_fifteen_minutes(web, google, monkeypatch):
    client, engine, _ = web
    google.type(VERIFY_TAB, "A1", code_of(start(client)))
    monkeypatch.setattr(routes, "utc_now", lambda: NOW + timedelta(minutes=15))
    assert client.get(STATE, headers=headers()).json()["link"] is None
    calls = len(google.calls)
    response = verify(client)
    assert response.status_code == 422 and response.json()["message"] == webapp_sheets.CODE_EXPIRED
    assert len(google.calls) == calls
    assert links(engine) == []


@pytest.mark.parametrize("access,words", [("viewer", "ผู้แก้ไข"), ("none", "ผู้แก้ไข"), ("gone", "ไม่พบชีตนี้")])
@pytest.mark.parametrize("leftover_tab", [False, True])
def test_a_sheet_the_bot_cannot_edit_gets_no_code(web, google, access, words, leftover_tab):
    client, engine, _ = web
    if leftover_tab:
        google.add_user_tab(VERIFY_TAB, [[], [], [sheet_sync.VERIFY_HELP]])
    google.books[SHEET].access = access
    request_id = rid()
    response = start(client, request_id=request_id)
    assert response.status_code == 422 and response.json()["field"] == "sheet_url"
    assert words in response.json()["message"]
    assert links(engine) == []
    # Fixed and pressed again with the same request: it runs, it is not a stale replay.
    google.books[SHEET].access = "editor"
    assert start(client, request_id=request_id).json()["link"]["status"] == "pending"


def test_a_tab_of_the_same_name_that_is_not_ours_is_left_alone(web, google):
    client, _, _ = web
    google.add_user_tab(VERIFY_TAB, [["บันทึกสำคัญ"]])
    response = start(client)
    assert response.status_code == 422 and VERIFY_TAB in response.json()["message"]
    assert google.rows(VERIFY_TAB) == [["บันทึกสำคัญ"]]


def test_a_verify_tab_with_the_users_notes_is_not_deleted(web, google):
    client, _, _ = web
    google.type(VERIFY_TAB, "A1", code_of(start(client)))
    google.type(VERIFY_TAB, "B5", "โน้ตของฉัน")
    assert verify(client).status_code == 200
    assert google.rows(VERIFY_TAB)[4][1] == "โน้ตของฉัน"


def test_a_deleted_verify_tab_comes_back_without_costing_a_try(web, google):
    client, _, _ = web
    code = code_of(start(client))
    del google.books[SHEET].tabs[VERIFY_TAB], google.books[SHEET].ids[VERIFY_TAB]
    assert verify(client).json()["message"] == webapp_sheets.VERIFY_TAB_RESTORED
    assert client.get(STATE, headers=headers()).json()["link"]["challenge"]["tries_left"] == 6
    google.type(VERIFY_TAB, "A1", code)
    assert verify(client).status_code == 200


def test_a_google_outage_costs_no_try_and_says_so(web, google, caplog):
    client, _, _ = web
    start(client)
    google.status = 500
    response = verify(client)
    assert response.status_code == 503 and response.json()["message"] == webapp_sheets.GOOGLE_DOWN
    google.status = None
    assert client.get(STATE, headers=headers()).json()["link"]["challenge"]["tries_left"] == 6
    assert SHEET not in caplog.text


def test_a_slow_google_is_cut_off(web, google, monkeypatch):
    client, _, _ = web
    monkeypatch.setattr(webapp_sheets, "GOOGLE_WAIT_SECONDS", 0.05)
    google.hang = True
    assert start(client).status_code == 503


@pytest.mark.parametrize("top", [["วันที่", "รายการ"], list(sheet_sync.LEDGER_HEADER[:-1]), ["", "", "x"]])
def test_another_header_is_never_overwritten(web, google, top):
    client, engine, _ = web
    theirs = [list(top), ["1", "2"]]
    google.add_user_tab("MooTun", [list(row) for row in theirs])
    google.type(VERIFY_TAB, "A1", code_of(start(client)))
    response = verify(client)
    assert response.status_code == 422 and "หัวตาราง" in response.json()["message"]
    assert google.rows() == theirs
    assert links(engine)[0].status == "pending"
    # Renaming the tab fixes it, with the same code and no lost try.
    google.rename("MooTun", "เดิม")
    assert verify(client).status_code == 200
    assert google.rows("เดิม") == theirs


def test_content_under_an_empty_first_row_is_not_ours_either(web, google):
    client, _, _ = web
    google.add_user_tab("MooTun", [[], [], ["ยอดยกมา"]])
    google.type(VERIFY_TAB, "A1", code_of(start(client)))
    assert verify(client).status_code == 422
    assert google.rows() == [[], [], ["ยอดยกมา"]]


@pytest.mark.parametrize("rows", [[], [list(sheet_sync.LEDGER_HEADER), ["old-key", "บันทึก"]],
                                  [[*sheet_sync.LEDGER_HEADER, "คอลัมน์ของฉัน"]]])
def test_an_empty_tab_or_our_own_header_is_reused(web, google, rows):
    client, _, _ = web
    google.add_user_tab("MooTun", [list(row) for row in rows])
    link_sheet(client, google)
    assert google.rows() == (rows or [list(sheet_sync.LEDGER_HEADER)])


def test_two_users_share_one_sheet_and_cannot_touch_each_others_link(web, google):
    client, engine, _ = web
    link_sheet(client, google)
    link_sheet(client, google, TOKEN_B)
    assert [(row.line_user_id, row.spreadsheet_id) for row in links(engine)] == [(A, SHEET), (B, SHEET)]
    assert unlink(client, TOKEN_B).status_code == 204
    assert [row.line_user_id for row in links(engine)] == [A]
    assert unlink(client, TOKEN_B).status_code == 404
    assert client.get(STATE, headers=headers()).json()["link"]["status"] == "active"
    # Unlinking leaves the sheet as it is.
    assert google.rows() == [list(sheet_sync.LEDGER_HEADER)]


def test_the_verify_tab_stays_while_somebody_else_needs_it(web, google):
    client, _, _ = web
    code_a, code_b = code_of(start(client)), code_of(start(client, TOKEN_B))
    google.type(VERIFY_TAB, "A1", code_a)
    assert verify(client).status_code == 200
    google.type(VERIFY_TAB, "A1", code_b)
    assert verify(client, TOKEN_B).status_code == 200
    assert VERIFY_TAB not in google.books[SHEET].tabs


def test_one_sheet_per_user_until_unlinked(web, google):
    client, engine, _ = web
    link_sheet(client, google)
    response = start(client, url=OTHER_URL)
    assert response.status_code == 409 and "ยกเลิก" in response.json()["message"]
    assert links(engine)[0].spreadsheet_id == SHEET
    unlink(client)
    assert start(client, url=OTHER_URL).status_code == 200


def test_repeated_requests_do_not_repeat_the_work(web, google):
    client, engine, _ = web
    request_id = rid()
    first = start(client, request_id=request_id).json()
    assert start(client, request_id=request_id).json() == first
    google.type(VERIFY_TAB, "A1", "WRONGG")
    check = rid()
    assert verify(client, request_id=check).status_code == 422
    replay = verify(client, request_id=check)
    assert replay.status_code == 200 and replay.json()["link"]["challenge"]["tries_left"] == 5
    assert links(engine)[0].code_attempts == 1


def test_cancelling_the_challenge_cleans_up(web, google):
    client, engine, _ = web
    start(client)
    assert unlink(client).status_code == 204
    assert links(engine) == [] and VERIFY_TAB not in google.books[SHEET].tabs


def test_unlinking_while_google_is_down_still_works(web, google):
    client, engine, _ = web
    start(client)
    google.status = 500
    assert unlink(client).status_code == 204
    assert links(engine) == []


@pytest.mark.parametrize("url", [
    "", "hello", SHEET, f"http://docs.google.com/spreadsheets/d/{SHEET}", f"https://evil.example/spreadsheets/d/{SHEET}",
    f"https://docs.google.com.evil.example/spreadsheets/d/{SHEET}", f"https://docs.google.com/document/d/{SHEET}",
    "https://docs.google.com/spreadsheets/d/e/2PACX-1vFakePublishedLinkThatIsLong/pubhtml",
    f"https://docs.google.com/spreadsheets/d/{SHEET}/{'y' * 500}", None, 5,
])
def test_only_a_google_sheets_link_is_accepted(web, google, url):
    client, _, _ = web
    response = client.post(LINK, headers=headers(), json={"request_id": rid(), "sheet_url": url})
    assert response.status_code == 422 and response.json()["field"] == "sheet_url"
    assert google.calls == []


@pytest.mark.parametrize("url", [
    f"https://docs.google.com/spreadsheets/d/{SHEET}", f"https://docs.google.com/spreadsheets/u/1/d/{SHEET}/edit#gid=0",
    f"  https://docs.google.com/spreadsheets/d/{SHEET}/edit?usp=sharing  ",
])
def test_link_spellings(url):
    assert sheets_api.spreadsheet_id(url) == SHEET


@pytest.mark.parametrize("method,path,body,field", [
    ("POST", LINK, {"sheet_url": SHEET_URL}, "body"),
    ("POST", LINK, {"sheet_url": SHEET_URL, "request_id": "x"}, "request_id"),
    ("POST", LINK, {"sheet_url": SHEET_URL, "request_id": "0" * 32, "line_user_id": B}, "body"),
    ("POST", VERIFY, {}, "body"),
    ("POST", VERIFY, {"request_id": "0" * 32, "code": "ABCDEF"}, "body"),
    ("POST", RESUME, {"x": 1}, "body"),
    ("PATCH", STATE, {}, "body"),
    ("PATCH", STATE, {"nickname": ""}, "nickname"),
    ("PATCH", STATE, {"nickname": "ก" * 41}, "nickname"),
    ("PATCH", STATE, {"nickname": 5}, "nickname"),
    ("PATCH", STATE, {"nickname": "a\x00b"}, "nickname"),
    ("DELETE", STATE, {}, "confirm"),
    ("DELETE", STATE, {"confirm": "true"}, "confirm"),
])
def test_bodies_are_exact_and_errors_are_thai(web, google, method, path, body, field):
    client, _, _ = web
    response = client.request(method, path, headers=headers(), json=body)
    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_FIELD" and response.json()["field"] == field
    assert any("฀" <= char <= "๿" for char in response.json()["message"])


def test_auth_query_and_body_size(web, google):
    client, _, _ = web
    assert client.get(STATE).status_code == 401
    assert client.get(f"{STATE}?user={B}", headers=headers()).status_code == 400
    for method, path in (("POST", LINK), ("POST", VERIFY), ("POST", RESUME), ("PATCH", STATE), ("DELETE", STATE)):
        assert client.request(method, path, json={}).status_code == 401
        assert client.request(method, f"{path}?a=1", headers=headers(), json={}).status_code == 400
        big = client.request(method, path, headers=headers(), content=b" " * (routes.MAX_BODY_BYTES + 1))
        assert big.status_code == 422 and big.json()["field"] == "body"


def test_the_nickname_is_off_until_the_user_turns_it_on(web, google):
    client, _, _ = web
    assert client.patch(STATE, headers=headers(), json={"nickname": "หมู"}).status_code == 404
    link_sheet(client, google)
    assert client.get(STATE, headers=headers()).json()["link"]["nickname"] is None
    saved = client.patch(STATE, headers=headers(), json={"nickname": "  น้อง  หมู "})
    assert saved.json()["link"]["nickname"] == "น้อง หมู"
    assert client.patch(STATE, headers=headers(), json={"nickname": None}).json()["link"]["nickname"] is None


@pytest.mark.parametrize("access", ["viewer", "none", "gone"])
def test_a_broken_link_explains_itself_and_resumes_without_a_new_code(web, google, access):
    client, engine, _ = web
    link_sheet(client, google)
    with Session(engine) as session:
        link = session.scalar(select(SheetLink))
        link.status, link.last_error, link.chat_told, link.web_told = "error", "denied", True, True
        session.commit()
    google.books[SHEET].access = access
    state = client.get(STATE, headers=headers()).json()["link"]
    assert state["status"] == "error" and "Editor" in state["error"]
    assert client.post(RESUME, headers=headers(), json={}).status_code == 422
    assert links(engine)[0].status == "error"
    google.books[SHEET].access = "editor"
    assert client.post(RESUME, headers=headers(), json={}).json()["link"]["status"] == "active"
    link = links(engine)[0]
    assert link.last_error is None and not link.chat_told and not link.web_told


def test_delete_all_removes_the_link_and_warns_first(web, google):
    client, engine, _ = web
    link_sheet(client, google)
    started = client.post("/api/me/delete-all", headers=headers(), json={})
    assert started.status_code == 200 and started.json()["sheet_linked"] is True
    body = {key: started.json()[key] for key in ("action_id", "version")}
    assert client.post("/api/me/delete-all/confirm", headers=headers(), json=body).status_code == 204
    assert [row for row in links(engine) if row.line_user_id is not None] == []
    assert google.rows()[0] == list(sheet_sync.LEDGER_HEADER)


def test_a_sheet_write_discards_a_waiting_delete_all(web, google):
    client, engine, _ = web
    link_sheet(client, google)
    client.post("/api/me/delete-all", headers=headers(), json={})
    client.patch(STATE, headers=headers(), json={"nickname": "หมู"})
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(PendingAction)) == 0


def test_purge_drops_abandoned_challenges_only(web, google):
    from repository import purge_expired_records

    client, engine, _ = web
    link_sheet(client, google, TOKEN_B)
    start(client)
    with Session(engine) as session:
        purge_expired_records(session, NOW + timedelta(minutes=16))
        session.commit()
    assert [row.line_user_id for row in links(engine)] == [B]


def test_nothing_secret_is_logged(web, google, caplog):
    client, _, _ = web
    caplog.set_level(logging.DEBUG)
    link_sheet(client, google)
    for word in (SHEET, "fake-access-token", "PRIVATE KEY"):
        assert word not in caplog.text


@pytest.mark.parametrize("status,reason,kind", [
    (403, None, sheets_api.DENIED), (403, "SERVICE_DISABLED", sheets_api.SERVER),
    (403, "rateLimitExceeded", sheets_api.RATE), (429, None, sheets_api.RATE), (401, None, sheets_api.SERVER),
    (400, None, sheets_api.INVALID), (404, None, sheets_api.MISSING), (503, None, sheets_api.UNAVAILABLE),
])
def test_google_errors_are_told_apart(status, reason, kind):
    google = FakeGoogle()
    google.status, google.reason = status, reason
    with pytest.raises(sheets_api.SheetsError) as caught:
        asyncio.run(google.client().tabs(SHEET))
    assert caught.value.kind == kind and SHEET not in str(caught.value)


def test_the_token_is_reused_and_renewed_after_a_401():
    google = FakeGoogle()
    client = google.client()

    async def run():
        await client.tabs(SHEET)
        await client.tabs(SHEET)
        assert google.token_requests == 1
        google.status = 401
        with pytest.raises(sheets_api.SheetsError):
            await client.tabs(SHEET)
        google.status = None
        await client.tabs(SHEET)

    asyncio.run(run())
    assert google.token_requests == 2


def test_a_refused_key_is_our_problem_not_the_sheets():
    account = sheets_api._parse_account(CREDENTIALS)
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(400, json={})))
    with pytest.raises(sheets_api.SheetsError) as caught:
        asyncio.run(sheets_api.SheetsClient(http, account).tabs(SHEET))
    assert caught.value.kind == sheets_api.SERVER


@pytest.mark.parametrize("text", ["เชื่อมชีต", " เชื่อมชีท "])
def test_chat_command_answers_with_a_button_to_settings(webhook_client, google, monkeypatch, text):
    client, _, replies = webhook_client
    monkeypatch.setenv("MINIAPP_DEVELOPING_LIFF_ID", "123-abc")
    cards = []
    original = app_module.reply_messages

    async def keep(reply_token, messages, token):
        cards.append(messages)
        await original(reply_token, messages, token)

    monkeypatch.setattr(app_module, "reply_messages", keep)
    assert _post_text(client, "evt-sheet", "U-alice", text).status_code == 200
    assert "https://liff.line.me/123-abc/settings?section=sheets" in str(cards[0])
    assert replies[0][1].startswith("เชื่อม Google Sheets")


def test_chat_command_is_unknown_text_while_the_feature_is_off(webhook_client):
    client, _, replies = webhook_client
    _post_text(client, "evt-sheet", "U-alice", "เชื่อมชีต")
    assert "เชื่อม Google Sheets" not in replies[0][1]


def test_chat_delete_all_says_the_rows_in_the_sheet_stay(webhook_client, google):
    client, engine, replies = webhook_client
    _post_text(client, "evt-1", "U-alice", "ข้าว 50")
    _post_text(client, "evt-2", "U-alice", "ลบข้อมูลทั้งหมด")
    assert "Google Sheets" not in replies[-1][1]
    with Session(engine) as session:
        session.add(SheetLink(line_user_id="U-alice", spreadsheet_id=SHEET, status="active"))
        session.commit()
    _post_text(client, "evt-3", "U-alice", "ลบข้อมูลทั้งหมด")
    assert "Google Sheets จะไม่ถูกลบ" in replies[-1][1]
