"""The start page (/app/start): its APIs, Delete All, and the card that answers in the chat."""

import json

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import webapp_routes as routes
from app import START_RECEIPT
from flex import notice_button
from models import HiddenDefaultCategory, OnboardingProfile, PendingAction, PendingTransaction, Transaction
from parser import TransactionCommand, parse_command
from postback import COMPOSE_KEYBOARD_DATA, parse_postback
from replies import start_ready_reply
from repository import (
    DELETE_ALL_TARGET_SENTINEL, create_pending_action, get_user_data_summary, hideable_categories,
    set_hidden_default_categories,
)
from taxonomy import categories
from test_chat_cards_webhook import _last, _only_tx, _post, bot, text  # noqa: F401
from test_phase5_api import assert_field, category_body
from test_webapp import A, B, NOW, TOKEN_B, assert_secure, headers, web  # noqa: F401
from webapp_edit import ONBOARDING_SOURCES

ONBOARDING = "/api/me/onboarding"
COMPLETE = "/api/me/onboarding/complete"
VISIBILITY = "/api/me/category-visibility"
CATEGORIES = "/api/me/categories"
TX = "/api/me/transactions"
EMPTY_STATE = {"completed": False, "source": None, "ai_available": False}


def hidden_names(client, token=None):
    items = client.get(CATEGORIES, headers=headers(token) if token else headers()).json()["items"]
    return [item["name"] for item in items if item["hidden"]]


def rows(engine, model):
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(model))


# --- shell ---

def test_start_serves_the_shell_but_is_not_a_tab(web):
    client, _, _ = web
    response = client.get("/app/start")
    assert response.status_code == 200 and "text/html" in response.headers["Content-Type"]
    assert_secure(response, api=False)
    assert "start" not in routes.SPA_TABS and len(routes.SPA_TABS) == 5
    assert client.get("/app/starts").status_code == 404
    assert client.get("/app/start/x").status_code == 404


# --- onboarding state ---

def test_onboarding_read_is_select_only_and_reports_ai(web, monkeypatch):
    client, _, state = web
    state["sql"].clear()
    assert client.get(ONBOARDING, headers=headers()).json() == EMPTY_STATE
    assert state["sql"] and all(stmt.lstrip().upper().startswith("SELECT") for stmt in state["sql"])
    monkeypatch.setenv("AI_PARSER_ENABLED", "on")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-test-key")
    assert client.get(ONBOARDING, headers=headers()).json() == {**EMPTY_STATE, "ai_available": True}


def test_complete_replay_repeat_and_owner_isolation(web, monkeypatch):
    client, engine, _ = web
    body = {"request_id": "1" * 32, "source": "tiktok"}
    done = {**EMPTY_STATE, "completed": True, "source": "tiktok"}
    for _ in range(2):
        response = client.post(COMPLETE, headers=headers(), json=body)
        assert response.status_code == 200 and response.json() == done
    assert client.get(ONBOARDING, headers=headers()).json() == done
    assert client.get(ONBOARDING, headers=headers(TOKEN_B)).json() == EMPTY_STATE
    # The same request id belongs to each owner separately.
    assert client.post(COMPLETE, headers=headers(TOKEN_B), json=body).json() == done

    later = routes.utc_now().replace(year=NOW.year + 1)
    with Session(engine) as session:
        first = session.get(OnboardingProfile, A).completed_at
    monkeypatch.setattr(routes, "utc_now", lambda: later)
    again = client.post(COMPLETE, headers=headers(), json={"request_id": "2" * 32, "source": None})
    assert again.json() == {**done, "source": None}
    with Session(engine) as session:
        assert session.get(OnboardingProfile, A).completed_at == first
    # A replay of the first request changes nothing.
    assert client.post(COMPLETE, headers=headers(), json=body).json()["source"] is None


@pytest.mark.parametrize("source", [*ONBOARDING_SOURCES, None])
def test_every_source_is_accepted(web, source):
    client, _, _ = web
    response = client.post(COMPLETE, headers=headers(), json={"request_id": "3" * 32, "source": source})
    assert response.status_code == 200 and response.json()["source"] == source


@pytest.mark.parametrize("body,field", [
    ({}, "body"),
    ({"request_id": "1" * 32}, "body"),
    ({"request_id": "1" * 32, "source": "friend", "line_user_id": B}, "body"),
    ({"request_id": "BAD", "source": "friend"}, "request_id"),
    ({"request_id": "1" * 32, "source": "billboard"}, "source"),
    ({"request_id": "1" * 32, "source": ""}, "source"),
    ({"request_id": "1" * 32, "source": ["friend"]}, "source"),
])
def test_complete_rejects_invalid_bodies(web, body, field):
    client, engine, _ = web
    assert_field(client.post(COMPLETE, headers=headers(), json=body), field)
    assert rows(engine, OnboardingProfile) == 0


@pytest.mark.parametrize("method,path,body", [
    ("GET", ONBOARDING, None),
    ("POST", COMPLETE, {"request_id": "1" * 32, "source": None}),
    ("PUT", VISIBILITY, {"expense_hidden": [], "income_hidden": []}),
])
def test_start_routes_need_an_owner_and_take_no_query(web, method, path, body):
    client, _, _ = web
    assert client.request(method, path, json=body).status_code == 401
    assert client.request(method, path + "?owner=x", headers=headers(), json=body).status_code == 400
    if method != "GET":
        assert_field(client.request(method, path, headers=headers(), content=b" " * 4097), "body")


# --- category visibility ---

def test_hide_and_unhide_default_categories(web):
    client, engine, _ = web
    before = client.get(CATEGORIES, headers=headers()).json()
    assert hidden_names(client) == []
    response = client.put(VISIBILITY, headers=headers(), json={
        "expense_hidden": ["บันเทิง", "ที่พัก"], "income_hidden": ["ขายของ"]})
    assert response.status_code == 200
    assert response.json() == {"expense_hidden": ["ที่พัก", "บันเทิง"], "income_hidden": ["ขายของ"]}
    assert hidden_names(client) == ["ที่พัก", "บันเทิง", "ขายของ"]
    after = client.get(CATEGORIES, headers=headers()).json()
    assert (after["expense"], after["income"]) == (before["expense"], before["income"])
    assert hidden_names(client, TOKEN_B) == []

    # Each call replaces the whole set.
    assert client.put(VISIBILITY, headers=headers(), json={
        "expense_hidden": ["ที่พัก"], "income_hidden": []}).status_code == 200
    assert hidden_names(client) == ["ที่พัก"]
    assert client.put(VISIBILITY, headers=headers(), json={
        "expense_hidden": [], "income_hidden": []}).status_code == 200
    assert client.get(CATEGORIES, headers=headers()).json() == before
    assert rows(engine, HiddenDefaultCategory) == 0


def test_everything_but_the_fallbacks_can_be_hidden(web):
    client, _, _ = web
    body = {f"{kind}_hidden": list(hideable_categories(kind)) for kind in ("expense", "income")}
    assert client.put(VISIBILITY, headers=headers(), json=body).json() == body
    items = client.get(CATEGORIES, headers=headers()).json()["items"]
    assert [item["name"] for item in items if not item["hidden"]] == ["อื่นๆ", "รายรับอื่นๆ"]


@pytest.mark.parametrize("changes,field", [
    ({"expense_hidden": ["อื่นๆ"]}, "expense_hidden"),
    ({"income_hidden": ["รายรับอื่นๆ"]}, "income_hidden"),
    ({"expense_hidden": ["เงินเดือน"]}, "expense_hidden"),
    ({"income_hidden": ["อาหาร"]}, "income_hidden"),
    ({"expense_hidden": ["ร้านกาแฟ"]}, "expense_hidden"),
    ({"expense_hidden": ["อาหาร", "อาหาร"]}, "expense_hidden"),
    ({"expense_hidden": "อาหาร"}, "expense_hidden"),
    ({"expense_hidden": None}, "expense_hidden"),
    ({"income_hidden": [["เงินเดือน"]]}, "income_hidden"),
    ({"hidden": []}, "body"),
])
def test_visibility_rejects_anything_but_hideable_defaults(web, changes, field):
    client, engine, _ = web
    # The owner's own category cannot be hidden here, even though it exists.
    assert client.post(CATEGORIES, headers=headers(), json=category_body()).status_code == 201
    body = {"expense_hidden": [], "income_hidden": [], **changes}
    assert_field(client.put(VISIBILITY, headers=headers(), json=body), field)
    assert_field(client.put(VISIBILITY, headers=headers(), json={"expense_hidden": []}), "body")
    assert rows(engine, HiddenDefaultCategory) == 0


def test_hiding_changes_neither_saved_rows_nor_what_can_be_saved(web):
    client, _, _ = web
    body = {"request_id": "4" * 32, "transaction_type": "expense", "category": "อาหาร", "amount_baht": "45.25",
            "description": "ข้าว", "occurred_on": "2026-10-10", "occurred_time": None}
    saved = client.post(TX, headers=headers(), json=body).json()
    client.put(VISIBILITY, headers=headers(), json={"expense_hidden": ["อาหาร"], "income_hidden": []})
    assert client.get(f"{TX}/{saved['id']}", headers=headers()).json() == saved
    edit = {key: value for key, value in body.items() if key != "request_id"} | {"amount_baht": "50"}
    edited = client.patch(f"{TX}/{saved['id']}", headers=headers(), json=edit)
    assert edited.status_code == 200 and edited.json()["category"] == "อาหาร"
    assert client.post(TX, headers=headers(), json={**body, "request_id": "5" * 32}).status_code == 201


def test_repository_refuses_names_the_route_would_refuse(web):
    for hidden in ({"expense": ["อื่นๆ"], "income": []}, {"expense": [], "income": ["อาหาร"]}):
        with pytest.raises(ValueError):
            set_hidden_default_categories(A, hidden)


# --- pending delete-all and Delete All ---

@pytest.mark.parametrize("method,path,body", [
    ("POST", COMPLETE, {"request_id": "6" * 32, "source": "friend"}),
    ("PUT", VISIBILITY, {"expense_hidden": ["อาหาร"], "income_hidden": []}),
])
@pytest.mark.parametrize("action_type", ["confirm_delete_all", "web_delete_all"])
def test_start_writes_discard_a_pending_delete_all(web, method, path, body, action_type):
    client, engine, _ = web
    with Session(engine) as session:
        session.query(PendingAction).filter_by(line_user_id=A).delete()
        assert create_pending_action(A, action_type=action_type, target_transaction_id=DELETE_ALL_TARGET_SENTINEL,
                                     now=NOW, session=session)
        session.commit()
    assert client.request(method, path, headers=headers(), json=body).status_code == 200
    with Session(engine) as session:
        assert session.get(PendingAction, A) is None


@pytest.mark.parametrize("which", ["profile", "hidden"])
def test_delete_all_counts_and_removes_the_start_answers(web, which):
    client, engine, _ = web
    for token in (headers(TOKEN_B), headers()):
        if which == "profile":
            assert client.post(COMPLETE, headers=token, json={"request_id": "7" * 32, "source": None}).status_code == 200
        else:
            assert client.put(VISIBILITY, headers=token, json={
                "expense_hidden": ["อาหาร"], "income_hidden": []}).status_code == 200
    assert get_user_data_summary(A, now=NOW).has_onboarding
    action = client.post("/api/me/delete-all", headers=headers(), json={}).json()
    confirmed = client.post("/api/me/delete-all/confirm", headers=headers(),
                            json={"action_id": action["action_id"], "version": action["version"]})
    assert confirmed.status_code == 204, confirmed.text
    assert not get_user_data_summary(A, now=NOW).has_any_data
    assert client.get(ONBOARDING, headers=headers()).json() == EMPTY_STATE
    assert hidden_names(client) == []
    assert rows(engine, OnboardingProfile if which == "profile" else HiddenDefaultCategory) == 1  # TOKEN_B keeps theirs
    if which == "profile":
        replay = client.post(COMPLETE, headers=headers(), json={"request_id": "7" * 32, "source": None})
        assert replay.status_code == 404


# --- the chat's answer ---

def buttons(message):
    return [button["action"] for button in message["contents"]["footer"]["contents"]]


def test_start_receipt_gets_the_ready_card(bot):
    client, engine, line = bot
    assert _post(client, text("e1", f" {START_RECEIPT} ")).status_code == 200
    message = _last(line)
    assert message["type"] == "flex"
    assert message["altText"] == 'พร้อมใช้งานแล้ว\nกรุณาพิมพ์ "ข้าว 50" เพื่อเริ่มบันทึก'
    assert buttons(message) == [{"type": "postback", "label": "เริ่มบันทึก", "data": COMPOSE_KEYBOARD_DATA,
                                 "inputOption": "openKeyboard", "fillInText": "ข้าว 50"}]
    # The button only types for the user: its postback is claimed without a reply.
    assert parse_postback(COMPOSE_KEYBOARD_DATA) is None
    assert isinstance(parse_command("ข้าว 50"), TransactionCommand)
    assert _only_tx(engine) == []


def test_ready_card_uses_the_ready_pig(bot):
    card = json.dumps(start_ready_reply(base_url="https://host.example").flex)
    assert "/media/pig-ready." in card
    assert "/media/" not in json.dumps(start_ready_reply(base_url=None).flex)


def test_start_receipt_leaves_the_pending_draft_alone(bot):
    client, engine, line = bot
    _post(client, text("e1", "กาแฟ"))
    with Session(engine) as session:
        before = session.get(PendingTransaction, "U-a")
        state = (before.draft_id, before.version, before.expires_at)
    _post(client, text("e2", START_RECEIPT))
    with Session(engine) as session:
        after = session.get(PendingTransaction, "U-a")
        assert (after.draft_id, after.version, after.expires_at) == state
    assert rows(engine, Transaction) == 0


@pytest.mark.parametrize("message", ["ตั้งค่าหมูตุ๋น", f"{START_RECEIPT} 50", f"{START_RECEIPT}\nข้าว 50"])
def test_lookalikes_are_not_the_start_receipt(bot, message):
    client, _, line = bot
    _post(client, text("e1", message))
    assert "พร้อมใช้งานแล้ว" not in json.dumps(_last(line), ensure_ascii=False)


def test_notice_button_fill_in_is_opt_in():
    assert "inputOption" not in notice_button("x", data="a=compose")["action"]


def test_hiding_does_not_change_what_the_chat_records(bot):
    client, engine, _ = bot
    set_hidden_default_categories("U-a", {"expense": ["อาหาร"], "income": []})
    _post(client, text("e1", "ข้าว 50"))
    assert [row.category for row in _only_tx(engine)] == ["อาหาร"]
    assert "อาหาร" in categories("expense")
