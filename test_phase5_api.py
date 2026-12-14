"""Phase 5 category API contracts against the real routes and a fake LINE verifier."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from category_style import DEFAULT_STYLE
from models import UserCategory
from taxonomy import categories
from test_webapp import TOKEN_B, headers, web


URL = "/api/me/categories"
TX = "/api/me/transactions"


def category_body(n=1, **changes):
    return {
        "request_id": f"{n:032x}", "transaction_type": "expense", "name": "ร้านกาแฟ",
        "icon": "coffee", "hue": "amber", "keywords": [" ลาเต้ "], **changes,
    }


def defaults():
    names = {kind: list(categories(kind)) for kind in ("expense", "income")}
    return {**names, "items": [
        {"id": None, "name": name, "transaction_type": kind, "icon": DEFAULT_STYLE[name][0],
         "hue": DEFAULT_STYLE[name][1], "keywords": [], "is_default": True}
        for kind, values in names.items() for name in values
    ]}


def assert_field(response, field):
    assert response.status_code == 422, response.text
    body = response.json()
    assert set(body) == {"code", "field", "message"}
    assert (body["code"], body["field"]) == ("INVALID_FIELD", field)
    assert any("ก" <= c <= "๙" for c in body["message"])


def test_category_list_create_replay_and_owner_isolation(web):
    client, engine, state = web
    baseline = defaults()
    state["sql"].clear()
    assert client.get(URL, headers=headers()).json() == baseline
    assert state["sql"] and all(stmt.lstrip().upper().startswith("SELECT") for stmt in state["sql"])

    body = category_body()
    created = client.post(URL, headers=headers(), json=body)
    assert created.status_code == 201, created.text
    item = created.json()
    assert type(item["id"]) is int and item["id"] > 0
    assert item == {"id": item["id"], "name": "ร้านกาแฟ", "transaction_type": "expense",
                    "icon": "coffee", "hue": "amber", "keywords": ["ลาเต้"], "is_default": False}
    replay = client.post(URL, headers=headers(), json=body)
    assert replay.status_code == 200 and replay.json() == item
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(UserCategory)) == 1

    assert client.get(URL, headers=headers()).json() == {
        **baseline, "expense": [*baseline["expense"], "ร้านกาแฟ"],
        "items": [*baseline["items"], item],
    }
    assert client.get(URL, headers=headers(TOKEN_B)).json() == baseline
    assert client.post(URL, headers=headers(TOKEN_B), json=body).status_code == 201


@pytest.mark.parametrize("changes,field", [
    ({"name": " ร้านกาแฟ "}, "name"),
    ({"name": categories("income")[0]}, "name"),
    ({"extra": True}, "body"),
    ({"request_id": "bad"}, "request_id"),
    ({"icon": ["coffee"]}, "icon"),
    ({"keywords": ["จ่าย"]}, "keywords"),
])
def test_create_category_rejects_invalid_fields(web, changes, field):
    client, _, _ = web
    assert client.post(URL, headers=headers(), json=category_body()).status_code == 201
    assert_field(client.post(URL, headers=headers(), json=category_body(2, **changes)), field)


def test_category_limit_is_total_for_both_types(web):
    client, _, _ = web
    for n in range(1, 31):
        kind = "expense" if n % 2 else "income"
        response = client.post(URL, headers=headers(), json=category_body(
            n, name=f"หมวด {n}", transaction_type=kind, keywords=[],
        ))
        assert response.status_code == 201, response.text
    assert_field(client.post(URL, headers=headers(), json=category_body(31)), "name")


def test_category_create_guards_and_validation_rollback(web):
    client, _, _ = web
    assert client.post(URL, json=category_body()).status_code == 401
    assert client.get(URL + "?owner=someone", headers=headers()).status_code == 400
    assert client.post(URL + "?owner=someone", headers=headers(), json=category_body()).status_code == 400
    assert_field(client.post(URL, headers=headers(), content=b" " * 4097), "body")
    assert_field(client.post(URL, headers=headers(), json=category_body(name="")), "name")
    assert client.post(URL, headers=headers(), json=category_body()).status_code == 201


def test_transaction_add_and_edit_accept_owner_category_for_right_type(web):
    client, _, _ = web
    assert client.post(URL, headers=headers(), json=category_body()).status_code == 201
    edit = {"transaction_type": "expense", "category": "ร้านกาแฟ", "amount_baht": "45.25",
            "description": "ลาเต้", "occurred_on": "2026-10-10", "occurred_time": None}
    body = {**edit, "request_id": "1" * 32}
    assert_field(client.post(TX, headers=headers(TOKEN_B), json=body), "category")
    assert_field(client.post(TX, headers=headers(), json={**body, "transaction_type": "income"}), "category")
    saved = client.post(TX, headers=headers(), json=body)
    assert saved.status_code == 201 and saved.json()["category"] == "ร้านกาแฟ"

    other = client.post(TX, headers=headers(), json={
        **body, "category": categories("expense")[0], "request_id": "2" * 32,
    })
    assert other.status_code == 201
    updated = client.patch(f"{TX}/{other.json()['id']}", headers=headers(), json=edit)
    assert updated.status_code == 200 and updated.json()["category"] == "ร้านกาแฟ"
