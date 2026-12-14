"""Phase 3 authenticated, read-only daily analytics and insight contracts."""

from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session

import webapp_routes as routes
from models import SavingsGoal, Transaction
from test_webapp import (  # noqa: F401 (web is a pytest fixture)
    A, B, NOW, TOKEN_B, TOKEN_EMPTY, assert_secure, headers, seed, web,
)
from test_webapp_reads import add


DAILY = "/api/me/analytics/daily"
INSIGHTS = "/api/me/insights"


def test_daily_totals_and_comparison_are_owner_scoped(web):
    client, engine, _ = web
    seed(engine)
    add(engine,
        (A, "expense", 75, "อาหาร A", date(2026, 10, 2)),
        (A, "expense", 500, "อาหาร A", date(2026, 10, 11)),
        (A, "expense", 1234, "อาหาร A", date(2026, 9, 10)),
        (A, "expense", 50000, "อาหาร A", date(2026, 9, 11)),
        (B, "expense", 999, "อาหาร B", date(2026, 9, 10)),
        (B, "expense", 10000, "อาหาร B", date(2026, 10, 2)))
    response = client.get(DAILY, headers=headers())
    assert response.status_code == 200
    assert_secure(response)
    body = response.json()
    assert {key: value for key, value in body.items() if key not in ("days", "previous_days")} == {
        "currency": "THB", "timezone": "Asia/Bangkok", "month": "2026-10",
        "previous_month": "2026-09", "today": "2026-10-10", "as_of": NOW.isoformat(),
        "comparison": {
            "as_of_day": 10, "current_expense_baht": "21.25", "previous_expense_baht": "12.34",
            "difference_baht": "8.91", "direction": "more",
        },
    }
    assert body["days"][:2] == [
        {"date": "2026-10-01", "income_baht": "100.01", "expense_baht": "0.00",
         "income_satang": 10001, "expense_satang": 0},
        {"date": "2026-10-02", "income_baht": "0.00", "expense_baht": "21.25",
         "income_satang": 0, "expense_satang": 2125},
    ]
    assert body["days"][10]["expense_baht"] == "5.00"
    assert body["previous_days"][9]["expense_satang"] == 1234
    assert body["previous_days"][10]["expense_baht"] == "500.00"
    assert client.get(f"{DAILY}?month=2026-10", headers=headers()).json() == body

    other = client.get(DAILY, headers=headers(TOKEN_B)).json()
    assert other["days"][0]["income_baht"] == "0.00"
    assert other["days"][1]["expense_baht"] == "100.00"
    assert other["days"][2]["expense_baht"] == "90.12"
    assert other["previous_days"][9]["expense_baht"] == "9.99"


def test_daily_past_comparison_caps_shorter_previous_month(web):
    client, engine, _ = web
    add(engine, (A, "expense", 1001, "อาหาร", date(2026, 2, 28)),
        (A, "expense", 101, "อาหาร", date(2026, 3, 31)))
    body = client.get(f"{DAILY}?month=2026-03", headers=headers()).json()
    assert body["comparison"] == {
        "as_of_day": 31, "current_expense_baht": "1.01", "previous_expense_baht": "10.01",
        "difference_baht": "9.00", "direction": "less",
    }


def test_daily_default_uses_bangkok_date_across_year_boundary(web, monkeypatch):
    client, _, _ = web
    now = datetime(2025, 12, 31, 17, tzinfo=timezone.utc)
    monkeypatch.setattr(routes, "utc_now", lambda: now)
    body = client.get(DAILY, headers=headers()).json()
    assert (body["month"], body["previous_month"], body["today"]) == ("2026-01", "2025-12", "2026-01-01")
    assert body["comparison"]["as_of_day"] == 1
    assert body["as_of"] == now.isoformat()
    assert client.get(INSIGHTS, headers=headers()).json()["greeting"] == "สวัสดีตอนค่ำ"


@pytest.mark.parametrize("month,length,previous,previous_length", [
    ("2026-02", 28, "2026-01", 31), ("2024-02", 29, "2024-01", 31),
    ("2026-04", 30, "2026-03", 31), ("2026-05", 31, "2026-04", 30),
])
def test_empty_daily_months_include_every_day(web, month, length, previous, previous_length):
    client, engine, _ = web
    add(engine, (B, "expense", 777, "อาหาร B", date.fromisoformat(f"{month}-01")))
    response = client.get(f"{DAILY}?month={month}", headers=headers(TOKEN_EMPTY))
    assert response.status_code == 200
    body = response.json()
    assert (body["month"], body["previous_month"]) == (month, previous)
    for rows, period, size in ((body["days"], month, length), (body["previous_days"], previous, previous_length)):
        assert rows == [
            {"date": f"{period}-{day:02d}", "income_baht": "0.00", "expense_baht": "0.00",
             "income_satang": 0, "expense_satang": 0}
            for day in range(1, size + 1)
        ]
    assert body["comparison"] == {
        "as_of_day": length, "current_expense_baht": "0.00", "previous_expense_baht": "0.00",
        "difference_baht": "0.00", "direction": "same",
    }


def checklist(first=False, goal=False, streak=False):
    count = sum((first, goal, streak))
    return {
        "items": [
            {"key": "first_transaction", "done": first},
            {"key": "savings_goal", "done": goal},
            {"key": "three_day_streak", "done": streak},
        ],
        "done_count": count, "total": 3, "complete": count == 3,
    }


def test_insights_checklist_streak_and_advice_are_owner_scoped(web):
    client, engine, _ = web
    with Session(engine) as session:
        session.add_all([
            Transaction(line_user_id=A, transaction_type="expense", amount_satang=1001,
                        category="อาหาร", occurred_on=date(2026, 10, 10), created_at=NOW - timedelta(days=offset))
            for offset in (0, 1, 2)
        ])
        session.add_all([
            Transaction(line_user_id=A, transaction_type="expense", amount_satang=1020,
                        category="อาหาร", occurred_on=date(2026, 9, 10), created_at=NOW - timedelta(days=30)),
            SavingsGoal(line_user_id=A, title="หนังสือ A", saved_satang=0, target_satang=10000,
                        deadline=date(2026, 12, 31)),
            Transaction(line_user_id=B, transaction_type="income", amount_satang=777,
                        category="รายรับ B", occurred_on=date(2026, 10, 7), created_at=NOW - timedelta(days=1)),
        ])
        session.commit()
    response = client.get(INSIGHTS, headers=headers())
    assert response.status_code == 200
    assert_secure(response)
    assert response.json() == {
        "greeting": "สวัสดีตอนเย็น",
        "advice": ["บันทึกต่อเนื่องครบ 3 วันแล้ว", "ค่าอาหาร เพิ่มขึ้น 19.83 บาท เมื่อเทียบกับช่วงเดียวกันของเดือนก่อน"],
        "streak": {"days": 3, "last_recorded_on": "2026-10-10"},
        "checklist": checklist(first=True, goal=True, streak=True),
        "as_of": NOW.isoformat(),
    }
    other = client.get(INSIGHTS, headers=headers(TOKEN_B)).json()
    assert other["streak"] == {"days": 1, "last_recorded_on": "2026-10-09"}
    assert other["checklist"] == checklist(first=True)
    assert other["advice"] == []
    empty = client.get(INSIGHTS, headers=headers(TOKEN_EMPTY)).json()
    assert empty["streak"] == {"days": 0, "last_recorded_on": None}
    assert empty["checklist"] == checklist()
    assert empty["advice"] == []


def test_empty_current_month_hides_advice_but_preserves_historical_checklist(web):
    client, engine, _ = web
    with Session(engine) as session:
        session.add_all([
            Transaction(line_user_id=A, transaction_type="expense", amount_satang=1000,
                        category="อาหาร", occurred_on=date(2026, 9, 30), created_at=NOW - timedelta(days=10)),
            SavingsGoal(line_user_id=A, title="หนังสือ", target_satang=15000, saved_satang=0,
                        deadline=date(2026, 12, 31)),
        ])
        session.commit()
    body = client.get(INSIGHTS, headers=headers()).json()
    assert body["advice"] == []
    assert body["streak"] == {"days": 0, "last_recorded_on": "2026-09-30"}
    assert body["checklist"] == checklist(first=True, goal=True)


@pytest.mark.parametrize("value", ["2026-13", "abc", "", "2026-1", "２０２６-10", "1899-12"])
def test_malformed_daily_month_gets_thai_422_before_session(web, monkeypatch, value):
    client, _, state = web
    monkeypatch.setattr(routes, "_read_session", lambda: pytest.fail("opened a session for malformed month"))
    response = client.get(DAILY, params={"month": value}, headers=headers())
    assert response.status_code == 422
    assert response.json() == {
        "code": "INVALID_FIELD", "field": "month", "message": "กรุณาระบุเดือนในรูปแบบ YYYY-MM ให้ถูกต้อง",
    }
    assert len(state["calls"]) == 1 and not state["sql"]
    assert_secure(response)


@pytest.mark.parametrize("path", [
    f"{DAILY}?month=2026-10&type=expense", f"{DAILY}?line_user_id={B}",
    f"{DAILY}?month=2026-10&month=2026-10", f"{INSIGHTS}?month=2026-10", f"{INSIGHTS}?x=",
])
def test_unknown_or_duplicate_query_is_rejected_before_sql(web, path):
    client, _, state = web
    response = client.get(path, headers=headers())
    assert response.status_code == 400
    assert response.json()["code"] == "INVALID_REQUEST"
    assert len(state["calls"]) == 1 and not state["sql"]
    assert_secure(response)


@pytest.mark.parametrize("path", [DAILY, INSIGHTS, f"{DAILY}?month=abc", f"{INSIGHTS}?x=1"])
def test_authentication_precedes_query_validation(web, path):
    client, _, state = web
    response = client.get(path)
    assert response.status_code == 401
    assert response.json()["code"] == "UNAUTHORIZED"
    assert not state["calls"] and not state["sql"]
    assert_secure(response)


@pytest.mark.parametrize("path", [DAILY, INSIGHTS])
def test_reads_open_one_session_after_verification_and_execute_only_selects(web, monkeypatch, path):
    client, engine, state = web
    seed(engine)
    state["sql"].clear()
    opened = []
    original = routes._read_session

    def tracked():
        opened.append(len(state["calls"]))
        for session in original():
            assert isinstance(session, routes.ReadOnlySession)
            yield session

    monkeypatch.setattr(routes, "_read_session", tracked)
    assert client.get(path, headers=headers()).status_code == 200
    assert len(state["calls"]) == 1 and opened == [1]
    assert state["sql"] and all(statement.lstrip().upper().startswith("SELECT ") for statement in state["sql"])
