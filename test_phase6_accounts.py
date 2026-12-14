import csv
from datetime import date
from io import StringIO

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

import repository as repo
import app as app_module
from database import create_db_engine, init_db
from models import Account, PendingAction, Transaction
from test_webapp import A, NOW, TOKEN_B, headers, web  # noqa: F401

ACCOUNTS = "/api/me/accounts"
TX = "/api/me/transactions"


def account_body(name, kind="savings", opening="0"):
    return {"name": name, "kind": kind, "opening_balance_baht": opening, "icon": "other", "hue": "violet"}


def create(client, n, name, kind="savings", opening="0"):
    response = client.post(ACCOUNTS, headers=headers(), json={
        **account_body(name, kind, opening), "request_id": f"{n:032x}",
    })
    assert response.status_code == 201, response.text
    return response.json()["id"]


def balances(client):
    response = client.get(ACCOUNTS, headers=headers())
    assert response.status_code == 200, response.text
    return {item["name"]: item["balance_baht"] for item in response.json()["items"]}


def transaction(kind, amount, **sides):
    return {"transaction_type": kind, "amount_baht": amount,
            "category": {"income": "เงินเดือน", "expense": "อาหาร", "transfer": "โอน"}[kind],
            "description": None, "occurred_on": "2026-10-08", "occurred_time": None, **sides}


def record(client, n, *args, **kwargs):
    body = {**transaction(*args, **kwargs), "request_id": f"{n:032x}"}
    response = client.post(TX, headers=headers(), json=body)
    assert response.status_code == 201, response.text
    assert client.post(TX, headers=headers(), json=body).json() == response.json()
    return response.json()["id"]


def test_balances_transfer_edit_delete_undo_and_analytics(web):
    client, engine, _ = web
    with Session(engine) as session:
        session.add(Transaction(line_user_id=A, transaction_type="income", amount_satang=100_000,
                                occurred_on=date(2026, 10, 8), created_at=NOW, category="เงินเดือน"))
        session.commit()
    assert balances(client) == {"บัญชีหลัก": "1000.00"}
    with Session(engine) as session:
        assert session.scalar(select(func.count(Account.id))) == 0
    savings = create(client, 1, "เงินเก็บ", opening="๑๐๐.๕๐")
    debt = create(client, 2, "บัตรเครดิต", "debt", "-300")
    record(client, 1, "income", "50", account_id=savings)
    record(client, 2, "expense", "25", account_id=debt)
    assert balances(client) == {"บัญชีหลัก": "1000.00", "เงินเก็บ": "150.50", "บัตรเครดิต": "-325.00"}

    paths = ["/api/me/summary", "/api/me/analytics/monthly", "/api/me/insights",
             "/api/me/analytics/daily?month=2026-10", "/api/me/analytics/categories?month=2026-10"]
    stats = [client.get(path, headers=headers()).json() for path in paths]
    transfer = record(client, 3, "transfer", "200", to_account_id=savings)
    pay = record(client, 4, "transfer", "75", account_id=savings, to_account_id=debt)
    assert balances(client) == {"บัญชีหลัก": "800.00", "เงินเก็บ": "275.50", "บัตรเครดิต": "-250.00"}
    assert [client.get(path, headers=headers()).json() for path in paths] == stats
    filtered = client.get(TX + "?month=2026-10&type=transfer", headers=headers())
    assert {item["id"] for item in filtered.json()["items"]} == {transfer, pay}

    response = client.patch(f"{TX}/{pay}", headers=headers(), json=transaction(
        "transfer", "100", account_id=debt, to_account_id=None,
    ))
    assert response.status_code == 200, response.text
    assert balances(client) == {"บัญชีหลัก": "900.00", "เงินเก็บ": "350.50", "บัตรเครดิต": "-425.00"}
    assert client.delete(f"{TX}/{pay}", headers=headers()).status_code == 204
    assert balances(client) == {"บัญชีหลัก": "800.00", "เงินเก็บ": "350.50", "บัตรเครดิต": "-325.00"}
    with Session(engine) as session:
        action = session.get(PendingAction, A)
        assert (action.snapshot_account_id, action.snapshot_to_account_id) == (debt, response.json()["to_account_id"])
        assert repo.restore_deleted_transaction(A, action.version, expected_action_id=action.action_id,
                                                now=NOW, session=session).outcome is repo.RestoreOutcome.RESTORED
        session.commit()
    assert balances(client) == {"บัญชีหลัก": "900.00", "เงินเก็บ": "350.50", "บัตรเครดิต": "-425.00"}
    assert [client.get(path, headers=headers()).json() for path in paths] == stats


def test_isolation_archive_delete_and_channel_bound_wipe(web, monkeypatch):
    client, engine, _ = web
    savings = create(client, 1, "Cafe House")
    duplicate = client.post(ACCOUNTS, headers=headers(), json={
        **account_body("cafehouse"), "request_id": "2" * 32,
    })
    assert duplicate.status_code == 422 and duplicate.json()["field"] == "name"
    assert client.get(ACCOUNTS, headers=headers(TOKEN_B)).json()["items"][0]["id"] is None
    foreign = client.post(TX, headers=headers(TOKEN_B), json={
        **transaction("transfer", "25", to_account_id=savings), "request_id": "1" * 32,
    })
    assert foreign.status_code == 404
    assert client.request("DELETE", f"{ACCOUNTS}/{savings}", headers=headers(TOKEN_B), json={"confirm": True}).status_code == 404
    unused = create(client, 3, "เงินสด", "cash")
    assert client.request("DELETE", f"{ACCOUNTS}/{unused}", headers=headers(), json={"confirm": True}).json() == {"archived": False}
    tx = record(client, 4, "transfer", "40", to_account_id=savings)
    with Session(engine) as session:
        raw = repo.create_export_token(A, now=NOW, session=session)
        session.commit()
    monkeypatch.setattr(app_module, "_utc_now", lambda: NOW)
    rows = list(csv.reader(StringIO(app_module.download_export(raw).body.decode("utf-8-sig"))))
    assert rows[0][-2:] == ["บัญชี", "บัญชีปลายทาง"]
    assert rows[1][1] == "โอน" and rows[1][4] == "40.00" and rows[1][-2:] == ["บัญชีหลัก", "Cafe House"]
    assert client.delete(f"{TX}/{tx}", headers=headers()).status_code == 204
    result = client.request("DELETE", f"{ACCOUNTS}/{savings}", headers=headers(), json={"confirm": True})
    assert result.json() == {"archived": True}
    rejected = client.post(TX, headers=headers(), json={
        **transaction("transfer", "7", to_account_id=savings), "request_id": "8" * 32,
    })
    assert rejected.status_code == 422 and rejected.json()["field"] == "to_account_id"

    start = client.post("/api/me/delete-all", headers=headers(), json={}).json()
    with Session(engine) as session:
        with pytest.raises(repo.PendingActionConflictError):
            repo.execute_delete_all(A, start["version"], expected_action_id=start["action_id"], now=NOW, session=session)
    confirm = client.post("/api/me/delete-all/confirm", headers=headers(), json={
        "version": start["version"], "action_id": start["action_id"],
    })
    assert confirm.status_code == 204
    assert balances(client) == {"บัญชีหลัก": "0.00"}


def test_upgrade_keeps_legacy_rows_and_sequence(tmp_path):
    engine = create_db_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    with engine.begin() as connection:
        connection.exec_driver_sql("""
            CREATE TABLE transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT, line_user_id TEXT NOT NULL,
                transaction_type TEXT NOT NULL CHECK (transaction_type IN ('income', 'expense')),
                amount_satang BIGINT NOT NULL, category TEXT NOT NULL, description TEXT,
                occurred_on DATE NOT NULL, created_at DATETIME NOT NULL
            )
        """)
        for identifier in (4, 20):
            connection.exec_driver_sql(
                "INSERT INTO transactions VALUES (?, ?, 'income', 235, 'salary', NULL, '2026-10-08', '2026-10-08 00:00:00')",
                (identifier, A),
            )
        connection.exec_driver_sql("DELETE FROM transactions WHERE id = 20")
    init_db(engine)
    init_db(engine)
    with Session(engine) as session:
        old = session.get(Transaction, 4)
        assert (old.amount_satang, old.account_id, old.to_account_id) == (235, None, None)
        wallet = repo.save_account(A, session=session, name="Food", kind="cash",
                                   icon="food", hue="orange", opening_balance_satang=0)
        new = repo.add_transaction(A, "transfer", "1", "", to_account_id=wallet.id, session=session)
        assert new.id == 21
        assert [row.balance_satang for row in repo.account_balances(A, session=session)] == [135, 100]


def test_opening_balance_validation_main_edit_and_reopen(web):
    client, engine, _ = web
    for kind, opening in (("debt", "1"), ("cash", "-1"), ("savings", 2)):
        response = client.post(ACCOUNTS, headers=headers(), json={
            **account_body("invalid balance", kind, opening), "request_id": "a" * 32,
        })
        assert response.status_code == 422 and response.json()["field"] == "opening_balance_baht"
    with Session(engine) as session:
        assert session.scalar(select(func.count(Account.id))) == 0

    response = client.patch(f"{ACCOUNTS}/main", headers=headers(),
                            json=account_body("บัญชีหลัก", "cash", "800"))
    assert response.status_code == 200 and response.json()["is_main"]
    assert balances(client) == {"บัญชีหลัก": "800.00"}
    wallet = create(client, 1, "ค่ากิน", "cash")
    for archived in (True, False):
        response = client.patch(f"{ACCOUNTS}/{wallet}", headers=headers(), json={
            **account_body("ค่ากิน", "cash", "25.50"), "archived": archived,
        })
        assert response.status_code == 200
        assert (response.json()["archived"], response.json()["balance_baht"]) == (archived, "25.50")
