"""LINE Flex dashboard builders, using the Mini App's light theme colors."""

from __future__ import annotations

from calendar import Calendar
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Mapping, Sequence

from category_style import CHAT_HUE_COLORS, CategoryStyles, resolve_category_style
from flex import MonthTotal, _header, _icon_title
from insights import savings_pace
from messages import _clean, format_amount, format_card_datetime, signed_amount
from repository import AccountBalance, DailyTotal, MonthComparison, RecordingStreak

CARD = "#FFFFFF"
INK = "#2B2226"
INK_2 = "#5F5459"
INSET = "#F8F4F0"
TRACK = "#EFE6E9"
BRAND = "#CC1766"
BRAND_SOFT = "#FDE7F0"
INCOME = "#208961"
INCOME_INK = "#136D46"
INCOME_SOFT = "#E3F6EF"
EXPENSE_INK = "#B72A32"
EXPENSE_SOFT = "#FCEAEA"
HERO = "#AA1457"

# Names, icon keys and colors follow CategoryIcon.tsx and index.css.
CATEGORY_COLORS = {
    "อาหาร": ("food", "#A84A16"),
    "เดินทาง": ("transport", "#245DB8"),
    "ที่พัก": ("housing", "#16716F"),
    "บิลและบริการ": ("bills", "#4B6177"),
    "การศึกษา": ("education", "#5547B7"),
    "สุขภาพ": ("health", "#176C88"),
    "ชอปปิง": ("shopping", "#7E419D"),
    "บันเทิง": ("entertainment", "#8D5B0D"),
    "อื่นๆ": ("other", "#66616C"),
    "เงินเดือน": ("salary", "#216A40"),
    "ขายของ": ("sales", "#21795A"),
    "งานพิเศษ": ("freelance", "#127265"),
    "เงินได้รับ": ("received", "#526D22"),
    "รายรับอื่นๆ": ("other-income", "#366C60"),
}


@dataclass(frozen=True)
class DashboardCategory:
    name: str
    satang: int
    kind: str


@dataclass(frozen=True)
class GoalProgress:
    title: str
    saved_satang: int
    target_satang: int
    deadline: date | None


def _text(text: str, size: str = "sm", color: str = INK, **props) -> dict:
    return {"type": "text", "text": text, "size": size, "color": color, "wrap": True, **props}


def _box(contents: list[dict], layout: str = "vertical", **props) -> dict:
    return {"type": "box", "layout": layout, "contents": contents, **props}


def _amount(satang: int) -> str:
    return f"฿{format_amount(Decimal(satang) / 100)}"


def _bar(percent: int, color: str) -> dict:
    return _box([
        _box([{"type": "filler"}], flex=percent, backgroundColor=color),
        _box([{"type": "filler"}], flex=100 - percent, backgroundColor=TRACK),
    ], "horizontal", height="6px", cornerRadius="3px")


def _bubble(title: str, content: list[dict], liff_id: str | None, *, tab: str,
            label: str, fallback: str, fallback_label: str | None = None, hero: dict | None = None) -> dict:
    action = {"type": "uri", "label": label, "uri": f"https://liff.line.me/{liff_id}/{tab}"} if liff_id else {
        "type": "message", "label": fallback_label or fallback, "text": fallback,
    }
    return {
        "type": "bubble",
        "size": "mega",
        "header": hero or _box([_text(title, "lg", weight="bold")], paddingAll="16px", backgroundColor=CARD),
        "body": _box(content, paddingAll="16px", spacing="md", backgroundColor=CARD),
        "footer": _box([{"type": "button", "style": "primary", "height": "sm", "color": BRAND, "action": action}],
                       paddingAll="16px", paddingTop="0px", backgroundColor=CARD),
    }


def _monthly_card(month: str, income: int, expense: int, comparison: MonthComparison,
                  salutation: str, liff_id: str | None) -> dict:
    delta = comparison.current.expense_satang - comparison.previous.expense_satang
    period = "เทียบกับวันเดียวกันของเดือนก่อน"
    if not comparison.previous.income_satang and not comparison.previous.expense_satang:
        change = _text("ไม่มีข้อมูลช่วงเดียวกันของเดือนก่อน", "xs", INK_2)
    elif delta == 0:
        change = _text(f"รายจ่ายเท่าเดิม · {period}", "xs", INK_2)
    else:
        arrow, direction, color = ("↗", "เพิ่ม", EXPENSE_INK) if delta > 0 else ("↘", "ลด", INCOME_INK)
        change = _text(f"{arrow} รายจ่าย{direction} {_amount(abs(delta))}\n{period}", "xs", color)

    balance = income - expense
    hero = _box([
        _text(salutation, "sm", CARD),
        _text(f"สรุป{month}", "lg", CARD, weight="bold"),
        _text("คงเหลือ", "xs", CARD, margin="lg"),
        _balance(balance),
    ], paddingAll="16px", spacing="xs", backgroundColor=HERO)

    money_rows = _box([
        _money_row("รายรับ", "+" + _amount(income), INCOME_INK),
        _money_row("รายจ่าย", "−" + _amount(expense), EXPENSE_INK),
    ], backgroundColor=INSET, cornerRadius="12px", spacing="sm", paddingAll="12px")
    return _bubble("สรุป", [money_rows, change], liff_id, tab="summary", label="เปิดหน้าสรุป",
                   fallback="ล่าสุด", fallback_label="ดูรายการล่าสุด", hero=hero)


def _balance(satang: int) -> dict:
    """Green or red by sign, on a soft pill because the hero behind it is a deep pink."""

    amount = ("−" if satang < 0 else "") + _amount(abs(satang))
    if not satang:
        return _text(amount, "xxl", CARD, weight="bold")
    ink, soft = (INCOME_INK, INCOME_SOFT) if satang > 0 else (EXPENSE_INK, EXPENSE_SOFT)
    return _box([_text(amount, "xxl", ink, weight="bold")], backgroundColor=soft, cornerRadius="12px",
                paddingAll="8px", paddingStart="12px")


def _money_row(label: str, amount: str, color: str) -> dict:
    return _box([_text(label, "xs", flex=1), _text(amount, "sm", color, flex=0, weight="bold")],
                "horizontal", spacing="sm", alignItems="center")


def _category_card(categories: Sequence[DashboardCategory], liff_id: str | None,
                   icons: Mapping[str, str], styles: CategoryStyles | None) -> dict:
    ranked = sorted((row for row in categories if row.satang > 0), key=lambda row: (-row.satang, row.name, row.kind))
    total = sum(row.satang for row in ranked)
    rows = []
    for row in ranked[:5]:
        if row.name in CATEGORY_COLORS:
            key, color = CATEGORY_COLORS[row.name]  # Preserve the original default palette.
        else:
            key, hue = resolve_category_style(row.name, row.kind, styles)
            color = CHAT_HUE_COLORS[hue]
        image = icons.get(f"category-{key}")
        income = row.kind == "income"
        sign = "+" if income else "−"
        title = _box([
            *([{"type": "image", "url": image, "size": "18px", "aspectMode": "fit", "flex": 0}] if image else []),
            _text(_clean(row.name, "ไม่ระบุหมวด"), "xs", flex=1, maxLines=2),
            _text(sign + _amount(row.satang), "xs", INCOME_INK if income else EXPENSE_INK, flex=0, weight="bold"),
        ], "horizontal", spacing="sm", alignItems="center")
        share = min(99, max(1, MonthTotal(row.satang, total).percent)) if row.satang < total else 100
        rows.append(_box([title, _bar(share, color)], spacing="xs"))
    return _bubble("ยอดตามหมวด", rows or [_text("ไม่มีรายการในเดือนนี้", "sm", INK_2)], liff_id,
                   tab="analysis?section=categories", label="ดูหมวดทั้งหมด", fallback="ช่วยเหลือ", fallback_label="ดูวิธีใช้งาน")


def _insight_card(streak: RecordingStreak, advice: Sequence[str], liff_id: str | None) -> dict:
    run = f"บันทึกต่อเนื่อง {streak.days:,} วัน" if streak.days else "ยังไม่มีการบันทึกต่อเนื่อง"
    chip = _box([_text(run, "sm", HERO, weight="bold")], backgroundColor=BRAND_SOFT,
                cornerRadius="12px", paddingAll="12px")
    return _bubble("คำแนะนำ", [chip, *[_text(line, maxLines=4) for line in advice]], liff_id,
                   tab="summary", label="เปิดหน้าสรุป", fallback="ล่าสุด", fallback_label="ดูรายการล่าสุด")


def _savings_card(goal: GoalProgress, today: date, liff_id: str | None) -> dict:
    percent = min(100, goal.saved_satang * 100 // goal.target_satang)
    content = [
        _text(_clean(goal.title, "เป้าหมายการออม"), weight="bold", maxLines=2),
        _text(f"ออมแล้ว {_amount(goal.saved_satang)}", "lg", weight="bold"),
        _text(f"{percent}% ของเป้า {_amount(goal.target_satang)}", "xs", INK_2),
        _bar(percent, INCOME),
    ]
    if percent == 100:
        content.append(_text("ออมถึงเป้าหมายแล้ว", "sm", INCOME_INK))
    elif pace := savings_pace(goal.target_satang - goal.saved_satang, goal.deadline, today):
        content.append(_text(pace))
    else:
        content.append(_text("กำหนดวันครบกำหนดเพื่อดูยอดที่ต้องออมต่อเดือน", "xs", INK_2))
    return _bubble("เป้าหมายการออม", content, liff_id, tab="savings", label="ดูเป้าหมาย", fallback="เป้าหมาย")


def _calendar_card(daily: Sequence[DailyTotal], today: date, liff_id: str | None) -> dict:
    amounts = {day.day.day: day.expense_satang for day in daily}
    peak = max(amounts.values(), default=0)

    def cell(day: int) -> dict:
        spending = amounts.get(day, 0)
        strong = spending > 0 and spending * 2 >= peak
        fill = EXPENSE_INK if strong else EXPENSE_SOFT if spending else INSET
        text = _text(str(day), "13px", CARD if strong else INK, align="center", weight="bold")
        return _box([text] if day else [{"type": "filler"}], flex=1, height="27px", justifyContent="center",
                    backgroundColor=fill if day else CARD, cornerRadius="6px")

    weekdays = _box([_text(label, "12px", INK_2, align="center", flex=1) for label in
                     ("จ.", "อ.", "พ.", "พฤ.", "ศ.", "ส.", "อา.")], "horizontal", spacing="xs")
    weeks = [_box([cell(day) for day in week], "horizontal", spacing="xs")
             for week in Calendar().monthdayscalendar(today.year, today.month)]
    grid = _box([weekdays, *weeks], spacing="xs")
    caption = "สีเข้มขึ้นตามยอดรายจ่าย" if peak else "ไม่มีรายจ่ายในเดือนนี้"
    return _bubble("ปฏิทินรายจ่าย", [grid, _text(caption, "xs", INK_2)], liff_id, tab="transactions",
                   label="ดูรายการรายวัน", fallback="ล่าสุด", fallback_label="ดูรายการล่าสุด")


def account_card(accounts: Sequence[AccountBalance], liff_id: str | None) -> dict:
    active = [account for account in accounts if not account.archived]
    rows = [
        _money_row(
            f"{_clean(account.name, 'บัญชี')}{' · หนี้' if account.kind == 'debt' else ''}",
            _amount(account.balance_satang),
            EXPENSE_INK if account.kind == "debt" else INK,
        )
        for account in active[:10]
    ]
    if len(active) > 10:
        rows.append(_text(f"และอีก {len(active) - 10} บัญชี", "xs", INK_2))
    card = _bubble("บัญชี", rows, liff_id, tab="summary", label="ดูบัญชี", fallback="ยอดบัญชี")
    if not liff_id:
        card.pop("footer")
    return card


def dashboard_carousel(
    *, month: str, income: int, expense: int, comparison: MonthComparison, categories: Sequence[DashboardCategory],
    streak: RecordingStreak, salutation: str, advice: Sequence[str], goal: GoalProgress | None,
    daily: Sequence[DailyTotal], today: date, liff_id: str | None, icons: Mapping[str, str],
    styles: CategoryStyles | None = None,
    accounts: Sequence[AccountBalance] = (),
) -> dict:
    cards = [
        _monthly_card(month, income, expense, comparison, salutation, liff_id),
        _category_card(categories, liff_id, icons, styles),
        _insight_card(streak, advice, liff_id),
    ]
    if goal is not None:
        cards.append(_savings_card(goal, today, liff_id))
    cards.append(_calendar_card(daily, today, liff_id))
    if accounts:
        cards.insert(1, account_card(accounts, liff_id))
    return {"type": "carousel", "contents": cards}


ROW_LIMIT = 10


def _category_image(name: str, kind: str, icons: Mapping[str, str], styles: CategoryStyles | None) -> str | None:
    if kind == "transfer":
        return None
    key = CATEGORY_COLORS[name][0] if name in CATEGORY_COLORS else resolve_category_style(name, kind, styles)[0]
    return icons.get(f"category-{key}")


def _transaction_row(item: Mapping[str, object], icons: Mapping[str, str], styles: CategoryStyles | None) -> dict:
    """One line of a list card: category icon, item over date, and the amount colored by type."""

    kind = str(item.get("type"))
    category = _clean(item.get("category"), "ไม่ระบุหมวด")
    note = _clean(item.get("note"), "")
    label = note if note and note != "ไม่ระบุรายการ" else category
    when = format_card_datetime(item.get("date"), item.get("occurred_time"))
    detail = " · ".join(part for part in (category if label != category else "", when,
                                           str(item.get("account_route") or "")) if part)
    color = INCOME_INK if kind == "income" else INK_2 if kind == "transfer" else EXPENSE_INK
    image = _category_image(category, kind, icons, styles)
    return _box([
        *([{"type": "image", "url": image, "size": "24px", "aspectMode": "fit", "flex": 0}] if image else []),
        _box([_text(label, "sm", weight="bold", maxLines=1), _text(detail, "xxs", INK_2, maxLines=2)],
             flex=1, spacing="xs"),
        _text(signed_amount(item), "sm", color, flex=0, weight="bold"),
    ], "horizontal", spacing="md", alignItems="center")


def _rows(items: Sequence[Mapping[str, object]], icons: Mapping[str, str], styles: CategoryStyles | None) -> list[dict]:
    rows: list[dict] = []
    for item in items[:ROW_LIMIT]:
        if rows:
            rows.append({"type": "separator", "color": TRACK})
        rows.append(_transaction_row(item, icons, styles))
    return rows


def recent_card(items: Sequence[Mapping[str, object]], liff_id: str | None, icons: Mapping[str, str],
                styles: CategoryStyles | None = None) -> dict:
    """The latest transactions, newest first, at most ``ROW_LIMIT`` rows and no pig."""

    return _bubble("รายการล่าสุด", _rows(items, icons, styles), liff_id, tab="transactions",
                   label="ดูรายการทั้งหมด", fallback="สรุป", fallback_label="ดูสรุปเดือนนี้")


def batch_card(items: Sequence[Mapping[str, object]], liff_id: str | None, icons: Mapping[str, str],
               styles: CategoryStyles | None = None) -> dict:
    """The answer to a saved multi-line batch: the rows, then the income and expense totals."""

    income = sum((abs(Decimal(str(item.get("amount", 0)))) for item in items if item.get("type") == "income"),
                 Decimal(0))
    expense = sum((abs(Decimal(str(item.get("amount", 0)))) for item in items if item.get("type") == "expense"),
                  Decimal(0))
    content = _rows(items, icons, styles)
    if len(items) > ROW_LIMIT:
        content.append(_text(f"และอีก {len(items) - ROW_LIMIT:,} รายการ", "xs", INK_2))
    totals = []
    if income:
        totals.append(_money_row("รวมรายรับ", "+" + _amount(int(income * 100)), INCOME_INK))
    if expense:
        totals.append(_money_row("รวมรายจ่าย", "−" + _amount(int(expense * 100)), EXPENSE_INK))
    if totals:
        content.append(_box(totals, backgroundColor=INSET, cornerRadius="12px", spacing="sm", paddingAll="12px"))
    header = _header([_icon_title(f"บันทึกครบ {len(items):,} รายการแล้ว", icons.get("done"))], None)
    return _bubble("", content, liff_id, tab="transactions", label="ดูรายการทั้งหมด", fallback="ล่าสุด",
                   fallback_label="ดูรายการล่าสุด", hero=header)
