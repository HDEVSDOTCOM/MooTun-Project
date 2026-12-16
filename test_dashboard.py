import json
import re
from datetime import date
from pathlib import Path

import pytest

from dashboard import CATEGORY_COLORS, DashboardCategory, GoalProgress, dashboard_carousel
from media import icon_urls
from parser import SimpleCommand, parse_command
from repository import DailyTotal, MonthComparison, PeriodTotals, RecordingStreak
from taxonomy import categories

DAY = date(2026, 8, 31)  # Monday-first calendar spans six weeks.
LIFF = "123-TestLiff"
ICONS = icon_urls("https://example.com")
LARGE = 99_999_999_999


def dashboard(**overrides):
    state = {
        "month": "เดือนสิงหาคม 2569", "income": LARGE, "expense": LARGE - 101,
        "comparison": MonthComparison(PeriodTotals(LARGE, LARGE - 101), PeriodTotals(0, 1)),
        "categories": [DashboardCategory(category, LARGE - index, "expense") for index, category in enumerate([
            "อาหาร", "เดินทาง", "บิลและบริการ", "สุขภาพ", "หมวดรายจ่ายที่ชื่อยาวมาก" * 4, "การศึกษา",
        ])],
        "streak": RecordingStreak(30, DAY), "salutation": "สวัสดีตอนเย็น",
        "advice": ("บันทึกต่อเนื่องครบ 30 วันแล้ว", "ลองทบทวนค่าเดินทางเดือนนี้ครับ"),
        "goal": GoalProgress("ทริปหลังเรียนจบ", LARGE - 301, LARGE, date(2027, 1, 1)),
        "daily": tuple(DailyTotal(DAY.replace(day=day), expense_satang=day * 100 if day % 2 else 0)
                       for day in range(1, 32)),
        "today": DAY, "liff_id": LIFF, "icons": ICONS,
    }
    return dashboard_carousel(**(state | overrides))


def walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, (list, tuple)):
        for value in node:
            yield from walk(value)


def texts(node):
    return [child["text"] for child in walk(node) if child.get("type") == "text"]


def test_dashboard_structure_actions_and_exact_money():
    deck = dashboard()
    assert deck["type"] == "carousel"
    hero, ranked, pig, goal, calendar = deck["contents"]
    assert all(card["type"] == "bubble" and card["size"] == "mega" for card in deck["contents"])
    # The month's net, never called a balance: "คงเหลือ" reads as money in an account.
    assert texts(hero)[2:4] == ["สุทธิ", "฿1.01"]
    assert not any("คงเหลือ" in text for text in texts(deck))
    assert "+฿999,999,999.99" in texts(hero)
    assert "−฿999,999,998.98" in texts(hero)
    assert "↗ รายจ่ายเพิ่ม ฿999,999,998.97\nเทียบกับวันเดียวกันของเดือนก่อน" in texts(hero)
    assert "สวัสดีตอนเย็น" in texts(hero)
    assert "การศึกษา" not in texts(ranked)
    assert len([node for node in walk(ranked) if node.get("type") == "image"]) == 5
    assert "บันทึกต่อเนื่อง 30 วัน" in texts(pig)
    assert "ควรออมเดือนละ 0.61 บาท เพื่อให้ถึงเป้าหมายทันกำหนด" in texts(goal)
    assert "99% ของเป้า ฿999,999,999.99" in texts(goal)
    assert "ปฏิทินรายจ่าย" in texts(calendar)
    actions = [card["footer"]["contents"][0]["action"] for card in deck["contents"]]
    assert [action["uri"] for action in actions] == [
        f"https://liff.line.me/{LIFF}/{suffix}"
        for suffix in ("summary", "analysis?section=categories", "summary", "savings", "transactions")
    ]


def test_no_transactions_has_useful_empty_states_and_no_savings_card():
    deck = dashboard(income=0, expense=0, comparison=MonthComparison(PeriodTotals(0, 0), PeriodTotals(0, 0)),
                     categories=(), streak=RecordingStreak(0, None), advice=(), daily=(), goal=None, liff_id=None)
    hero, ranked, pig, calendar = deck["contents"]
    assert "ไม่มีข้อมูลช่วงเดียวกันของเดือนก่อน" in texts(hero)
    assert "ไม่มีรายการในเดือนนี้" in texts(ranked)
    assert "ยังไม่มีการบันทึกต่อเนื่อง" in texts(pig)
    assert "ไม่มีรายจ่ายในเดือนนี้" in texts(calendar)
    for card in deck["contents"]:
        action = card["footer"]["contents"][0]["action"]
        assert action["type"] == "message"
        assert isinstance(parse_command(action["text"]), SimpleCommand)


def test_goal_and_single_category_endpoints_and_missing_icons():
    deck = dashboard(categories=[DashboardCategory("อาหาร", 100, "expense"), DashboardCategory("เงินเดือน", 0, "income")],
                     goal=GoalProgress("สำเร็จ", 100, 100, None), icons={}, liff_id=None)
    _, ranked, _, goal, _ = deck["contents"]
    row = ranked["body"]["contents"][0]
    assert texts(ranked) == ["ยอดตามหมวด", "อาหาร", "−฿1"]
    assert not any(node.get("type") == "image" for node in walk(ranked))
    assert [part["flex"] for part in row["contents"][1]["contents"]] == [100, 0]
    assert "ออมถึงเป้าหมายแล้ว" in texts(goal)
    assert goal["footer"]["contents"][0]["action"]["text"] == "เป้าหมาย"


@pytest.mark.parametrize(("previous", "label"), [
    (2, "↘ รายจ่ายลด ฿0.01\nเทียบกับวันเดียวกันของเดือนก่อน"),
    (1, "รายจ่ายเท่าเดิม · เทียบกับวันเดียวกันของเดือนก่อน"),
])
def test_comparison_reports_lower_and_unchanged_spending(previous, label):
    deck = dashboard(comparison=MonthComparison(PeriodTotals(0, 1), PeriodTotals(0, previous)))
    assert label in texts(deck["contents"][0])


def test_largest_carousel_fits_line_payload_limits_and_calendar_has_six_weeks():
    positive = [DashboardCategory(f"รายจ่าย{index}" + "ข" * 93, LARGE - index, "expense") for index in range(5)]
    deck = dashboard(categories=positive, goal=GoalProgress("อ" * 200, LARGE, LARGE * 2, date(2027, 1, 1)))

    def byte_count(value):
        return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())

    assert byte_count(deck) < 50_000
    assert all(byte_count(card) < 30_000 for card in deck["contents"])
    calendar = deck["contents"][-1]
    weekdays, *weeks = calendar["body"]["contents"][0]["contents"]
    assert len(weeks) == 6
    assert all(len(row["contents"]) == 7 for row in (weekdays, *weeks))
    assert [int(day) for week in weeks for day in texts(week)] == list(range(1, 32))
    colors = {texts(cell)[0]: cell["backgroundColor"] for week in weeks for cell in week["contents"] if texts(cell)}
    assert len({colors["1"], colors["2"], colors["31"]}) == 3


def test_light_theme_palette_and_all_fourteen_category_assets():
    css = (Path(__file__).parent / "frontend" / "src" / "index.css").read_text(encoding="utf-8")
    tokens = dict(re.findall(r"--color-([\w-]+):\s*(#[0-9a-f]{6})", css.split('[data-theme="dark"]')[0]))
    assert set(CATEGORY_COLORS) == set(categories("expense")) | set(categories("income"))
    for name, (icon, color) in CATEGORY_COLORS.items():
        deck = dashboard(categories=[DashboardCategory(name, 1, "expense")])
        card = deck["contents"][1]
        assert tokens[icon] == color.lower()
        assert any(node.get("backgroundColor") == color for node in walk(card))
        image, = [node for node in walk(card) if node.get("type") == "image"]
        assert image["url"] == ICONS[f"category-{icon}"]
        assert not any(str(node.get("width", "")).endswith("%") for node in walk(card))

    deck = dashboard()
    assert deck["contents"][0]["header"]["backgroundColor"].lower() == tokens["hero-summary"]
    for amount, token in [("+฿999,999,999.99", "income-ink"), ("−฿999,999,998.98", "expense-ink")]:
        item = next(node for node in walk(deck) if node.get("text") == amount)
        assert item["color"].lower() == tokens[token]


@pytest.mark.parametrize(("income", "expense", "shown", "ink", "soft"), [
    (5000, 1000, "฿40", "income-ink", "income-soft"),
    (1000, 5000, "−฿40", "expense-ink", "expense-soft"),
    (1000, 1000, "฿0", None, None),
])
def test_balance_is_coloured_by_its_sign(income, expense, shown, ink, soft):
    css = (Path(__file__).parent / "frontend" / "src" / "index.css").read_text(encoding="utf-8")
    tokens = dict(re.findall(r"--color-([\w-]+):\s*(#[0-9a-f]{6})", css.split('[data-theme="dark"]')[0]))
    header = dashboard(income=income, expense=expense)["contents"][0]["header"]
    amount, = [node for node in walk(header) if node.get("text") == shown]
    pills = [node["backgroundColor"].lower() for node in walk(header)
             if node.get("type") == "box" and node is not header and "backgroundColor" in node]
    assert amount["color"].lower() == (tokens[ink] if ink else "#ffffff")
    assert pills == ([tokens[soft]] if soft else [])
