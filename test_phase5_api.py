"""Phase 5 category API contracts against the real routes and a fake LINE verifier."""

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from category_style import DEFAULT_STYLE
from models import Transaction, UserCategory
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
         "hue": DEFAULT_STYLE[name][1], "keywords": [], "is_default": True, "hidden": False}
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
                    "icon": "coffee", "hue": "amber", "keywords": ["ลาเต้"], "is_default": False,
                    "hidden": False}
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


def patch_body(**changes):
    return {"name": "เครื่องดื่ม", "icon": "coffee", "hue": "blue", "keywords": [" มอคค่า "], **changes}


@pytest.mark.parametrize("kind,fallback", [("expense", "อื่นๆ"), ("income", "รายรับอื่นๆ")])
def test_rename_and_delete_preserve_transaction_and_analytics_totals(web, kind, fallback):
    client, engine, _ = web
    auth = headers()
    created = client.post(URL, headers=auth, json=category_body(transaction_type=kind))
    assert created.status_code == 201, created.text
    item = created.json()
    url = f"{URL}/{item['id']}"
    analytics = f"/api/me/analytics/categories?month=2026-10&type={kind}"
    original_categories = client.get(analytics, headers=auth).json()
    transaction = client.post(TX, headers=auth, json={
        "request_id": "a" * 32, "transaction_type": kind, "amount_baht": "45.25",
        "description": "ลาเต้", "category": item["name"], "occurred_on": "2026-10-10", "occurred_time": None,
    })
    assert transaction.status_code == 201, transaction.text
    tx_id = transaction.json()["id"]
    baseline_rows = {row["category"]: row["amount_satang"] for row in original_categories["items"]}

    def assert_category(name):
        with Session(engine) as session:
            tx = session.get(Transaction, tx_id)
            assert tx.category == name
        listed = client.get(TX + "?month=2026-10", headers=auth).json()["items"]
        assert next(row for row in listed if row["id"] == tx_id)["category"] == name
        response = client.get(analytics, headers=auth)
        assert response.status_code == 200, response.text
        totals = response.json()
        assert totals["total_satang"] == original_categories["total_satang"] + 4525
        assert {row["category"]: row["amount_satang"] for row in totals["items"]} == {
            **baseline_rows, name: baseline_rows.get(name, 0) + 4525,
        }

    assert_category(item["name"])
    patched = client.patch(url, headers=auth, json=patch_body())
    assert patched.status_code == 200, patched.text
    assert patched.json() == {**item, "name": "เครื่องดื่ม", "hue": "blue", "keywords": ["มอคค่า"]}
    assert_category("เครื่องดื่ม")

    deleted = client.request("DELETE", url, headers=auth, json={"confirm": True})
    assert deleted.status_code == 200, deleted.text
    assert deleted.json() == {"moved": 1, "moved_to": fallback}
    assert_category(fallback)
    assert client.get(URL, headers=auth).json() == defaults()


@pytest.mark.parametrize("method,body", [("PATCH", patch_body()), ("DELETE", {"confirm": True})])
def test_mutations_hide_foreign_unknown_and_default_ids(web, method, body):
    client, _, _ = web
    created = client.post(URL, headers=headers(), json=category_body()).json()
    missing = client.request(method, f"{URL}/987654", headers=headers(), json=body)
    assert missing.status_code == 404 and missing.json()["code"] == "NOT_FOUND"
    for token, identifier in [(TOKEN_B, created["id"]), (None, "default"), (None, "null"),
                              (None, categories("expense")[0]), (None, 2**63)]:
        auth = headers() if token is None else headers(token)
        response = client.request(method, f"{URL}/{identifier}", headers=auth, json=body)
        assert response.status_code == 404 and response.json() == missing.json()
    assert client.get(URL, headers=headers()).json()["items"][-1] == created


def test_category_mutation_write_guards(web):
    client, _, _ = web
    auth = headers()
    item = client.post(URL, headers=auth, json=category_body()).json()
    url = f"{URL}/{item['id']}"
    for method, body in [("PATCH", patch_body()), ("DELETE", {"confirm": True})]:
        assert client.request(method, url, json=body).status_code == 401
        assert client.request(method, url + "?owner=someone", headers=auth, json=body).status_code == 400
        assert_field(client.request(method, url, headers=auth, content=b" " * 4097), "body")
    assert_field(client.patch(url, headers=auth, json=patch_body(transaction_type="income")), "body")
    assert_field(client.patch(url, headers=auth, json=patch_body(hue="bad")), "hue")
    for raw in (b"", b"{ }", b'{"confirm":false}', b'{"confirm":1}', b'{"confirm":"true"}'):
        assert_field(client.request("DELETE", url, headers=auth, content=raw), "confirm")
    assert_field(client.request("DELETE", url, headers=auth, json={"confirm": True, "extra": 1}), "body")
    assert client.get(URL, headers=auth).json()["items"][-1] == item
