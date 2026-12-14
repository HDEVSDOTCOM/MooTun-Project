"""Thai text-message formatting for MooToon.

The formatters accept ``TypedDict``-shaped mappings, but at runtime ordinary
dictionaries are enough.  This keeps database and webhook integration simple.

Copy style: lead with the result, one idea per line, plain spoken Thai, a blank
line between blocks, and commands the user can type in straight double quotes.
"""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Final, Iterable, Mapping, NamedTuple, NotRequired, TypedDict
from zoneinfo import ZoneInfo


SAFE_LINE_TEXT_LIMIT: Final = 4_900
BANGKOK: Final = ZoneInfo("Asia/Bangkok")

THAI_MONTHS: Final = (
    "มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน",
    "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม",
)
THAI_MONTHS_SHORT: Final = (
    "ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.",
    "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค.",
)

UNKNOWN_HEADING: Final = "หมูตุ๋นยังไม่เข้าใจข้อความนี้ 🐷"
HELP_HINT: Final = 'พิมพ์ "ช่วยเหลือ" ดูวิธีใช้'

class Notice(NamedTuple):
    """The words of one short event card; ``text`` is its altText."""

    kind: str
    title: str
    lines: tuple[str, ...]

    @property
    def text(self) -> str:
        return "\n".join((self.title, *self.lines))


# The Mini App's consent prompts show this while the provider is on a free tier that may train on
# and read what is sent; the chat card says the same in fewer words.
AI_FREE_TIER_NOTICE: Final = (
    "ตอนนี้เป็นบริการแบบฟรี ผู้ให้บริการอาจนำสิ่งที่ส่งไปพัฒนาบริการและให้คนเปิดอ่านได้ อย่าส่งข้อมูลส่วนตัวหรือข้อมูลลับ (สำหรับอายุ 18 ปีขึ้นไป)"
)
AI_FREE_TIER_FOOTNOTE: Final = (
    "บริการฟรี ผู้ให้บริการอาจเก็บไปพัฒนาและมีคนอ่าน อย่าส่งข้อมูลส่วนตัวหรือข้อมูลลับ สำหรับอายุ 18 ปีขึ้นไป"
)
AI_CONSENT: Final = Notice("ask", "ให้ AI ช่วยอ่านไหม?", (
    "ส่งแค่ข้อความที่อ่านไม่ออก วันที่ และชื่อหมวด/บัญชี ให้บริการ AI ภายนอก",
    "ไม่ส่ง LINE ID และไม่บันทึกจนกว่าคุณจะกดยืนยัน",
))
AI_CONSENT_GRANTED: Final = Notice(
    "success", "เปิดระบบ AI ของหมูตุ๋น พร้อมให้บริการแล้วครับ", ("ส่งข้อความเมื่อกี้มาอีกครั้งได้เลย",))
AI_CONSENT_DECLINED: Final = Notice("info", "ไม่ใช้ AI ช่วยอ่าน", ("จดได้ตามปกติ เปลี่ยนใจได้ในตั้งค่า",))
AI_PROPOSAL_TITLE: Final = "หมูตุ๋นเข้าใจว่า… ใช่ไหม"
AI_CANCELLED: Final = Notice("info", "ยกเลิกข้อเสนอแล้ว", ("ยังไม่ได้บันทึกรายการนี้",))
AI_EXPIRED: Final = Notice("oops", "ข้อเสนอนี้ใช้ไม่ได้แล้ว", ("หมดอายุหรือใช้ไปแล้ว ลองส่งรายการใหม่ได้เลย",))
AI_LIMIT_NOTICE: Final = Notice("warn", "AI ช่วยอ่านถึงขีดจำกัดแล้ว", ("ยังจดด้วยคำสั่งเดิมได้ เช่น ข้าว 50",))

# Parser reasons stay stable (code compares them); users see these instead.
FRIENDLY_REASONS: Final[dict[str, str]] = {
    "ไม่รู้จักคำสั่ง": UNKNOWN_HEADING,
    "คำสั่งสรุปมีคำต่อท้าย": 'พิมพ์ "สรุป" เพื่อดูยอดเดือนนี้ครับ',
    "ไม่มีข้อความให้ประมวลผล": "ยังไม่ได้พิมพ์อะไรเลยครับ",
    "กรุณาระบุว่าเป็นรายรับหรือรายจ่าย": 'บอกหน่อยว่าเป็นรายรับหรือรายจ่ายครับ เช่น "จ่าย ของขวัญ 300" หรือ "รับ ค่าขนม 500"',
    "กรุณาระบุจำนวนเงินของเป้าหมาย": 'เป้านี้กี่บาทครับ? เช่น "ตั้งเป้า 1500 ซื้อหนังสือ"',
    "กรุณาระบุจำนวนเงินที่ออม": 'ออมกี่บาทครับ? เช่น "ออม 100"',
    "คำสั่งเพิ่มเงินออมมีข้อมูลที่ไม่รู้จัก": 'คำสั่งออมใส่แค่จำนวนเงินพอครับ เช่น "ออม 100"',
    "จำนวนเงินต้องมากกว่า 0": "จำนวนเงินต้องมากกว่า 0 บาทครับ",
    "จำนวนเงินมีทศนิยมได้ไม่เกิน 2 ตำแหน่ง": "จำนวนเงินใส่ทศนิยมได้ไม่เกิน 2 หลักครับ เช่น 45.50",
    "รูปแบบจำนวนเงินไม่ถูกต้อง": "อ่านจำนวนเงินไม่ออกครับ ลองพิมพ์เป็นตัวเลข เช่น 50 หรือ 1,250",
    "พบจำนวนเงินมากกว่าหนึ่งค่า": "เจอตัวเลขเงินมากกว่าหนึ่งจำนวน ส่งทีละรายการนะครับ",
    "พบทั้งรายรับและรายจ่ายในข้อความเดียวกัน": "ข้อความนี้มีทั้งรายรับและรายจ่าย แยกส่งทีละรายการนะครับ",
    "พบวันที่มากกว่าหนึ่งค่า": "เจอวันที่มากกว่าหนึ่งวัน ใส่วันเดียวพอครับ",
    "กรุณาระบุเวลาและรายการในบรรทัดเดียวกัน": "กรุณาระบุเวลาและรายการในบรรทัดเดียวกัน",
    "ข้อความนี้ไม่ชัดเจนว่าเป็นรายการที่เกิดขึ้นแล้ว": "ข้อความนี้ไม่ชัดเจนว่าเป็นรายการที่เกิดขึ้นแล้ว",
    "รูปแบบเวลาไม่ถูกต้อง": "รูปแบบเวลาไม่ถูกต้อง",
    "วันที่ไม่ถูกต้อง": 'วันที่ดูไม่ถูกต้องครับ ลองใหม่ เช่น "ข้าว 50 เมื่อวาน"',
    "ข้อความนี้เป็นการปฏิเสธ จึงยังไม่บันทึก": "ข้อความนี้เป็นประโยคปฏิเสธ เลยยังไม่จดให้ครับ",
    "ข้อความนี้ดูเป็นรายการที่ยังไม่เกิดขึ้น จึงยังไม่บันทึก": "ดูเหมือนเป็นเรื่องที่ยังไม่เกิดขึ้น เลยยังไม่จดให้ครับ",
    "ชื่อรายการยาวเกิน 500 ตัวอักษร": "ชื่อรายการยาวไปหน่อย ได้ไม่เกิน 500 ตัวอักษรครับ",
    "ชื่อหมวดยาวเกิน 100 ตัวอักษร": "ชื่อหมวดยาวไปหน่อย ได้ไม่เกิน 100 ตัวอักษรครับ",
    "ชื่อเป้าหมายยาวเกิน 200 ตัวอักษร": "ชื่อเป้าหมายยาวไปหน่อย ได้ไม่เกิน 200 ตัวอักษรครับ",
    "ยังไม่มีข้อมูลธุรกรรมที่ใช้เติมรายการ": "ยังจดไม่ได้ ขาดข้อมูลอีกนิดครับ ตอบเฉพาะที่ถามได้เลย",
    "ยังไม่มีข้อมูลใหม่ที่ใช้เติมรายการ": "ข้อความนี้ยังไม่มีข้อมูลที่ขาดอยู่ครับ ตอบเฉพาะที่ถามได้เลย",
    'ข้อมูลนี้ขัดกับรายการที่ค้างไว้ครับ กรุณาส่งข้อมูลที่ขาด หรือพิมพ์ "ยกเลิก"':
        'ข้อความนี้ไม่ตรงกับรายการที่ถามค้างไว้ครับ ตอบเฉพาะที่ขาด หรือพิมพ์ "ยกเลิก"',
    'กรุณาระบุข้อมูลใหม่หลังคำว่า "แก้ไข" ครับ': 'พิมพ์ข้อมูลใหม่ต่อจากคำว่า "แก้ไข" ครับ เช่น "แก้ไข ข้าว 60"',
    "คำสั่งแก้ไขต้องระบุรายการและจำนวนเงินให้ครบในข้อความเดียวครับ":
        'แก้ไขต้องใส่ทั้งชื่อรายการและจำนวนเงินครับ เช่น "แก้ไข ข้าว 60"',
}


class Transaction(TypedDict):
    amount: int | float | Decimal | str
    type: str
    category: NotRequired[str]
    date: NotRequired[date | datetime | str]
    occurred_time: NotRequired[time | None]
    note: NotRequired[str]


class CategoryTotal(TypedDict):
    category: str
    amount: int | float | Decimal | str


class MonthlySummary(TypedDict):
    income: int | float | Decimal | str
    expense: int | float | Decimal | str
    month: NotRequired[str]
    balance: NotRequired[int | float | Decimal | str]
    transaction_count: NotRequired[int]
    top_categories: NotRequired[list[CategoryTotal]]


class SavingsGoal(TypedDict):
    name: str
    target: int | float | Decimal | str
    saved: int | float | Decimal | str
    due_date: NotRequired[date | datetime | str]


def format_amount(value: object) -> str:
    """Format a baht amount with separators and only meaningful decimals."""

    amount = _decimal(value)
    if amount == amount.to_integral_value():
        return f"{amount:,.0f}"
    rendered = f"{amount:,.2f}".rstrip("0").rstrip(".")
    return rendered


def buddhist_year(year: int) -> int:
    return year + 543


def format_buddhist_date(value: date | datetime) -> str:
    """Short Thai date for chat, e.g. ``1 พ.ย. 69``."""

    return f"{value.day} {THAI_MONTHS_SHORT[value.month - 1]} {buddhist_year(value.year) % 100:02d}"


def format_card_datetime(day: object, occurred_time: object = None) -> str:
    """Show the full B.E. date and only an explicitly recorded local time."""

    if isinstance(day, date):
        text = f"{day.day} {THAI_MONTHS_SHORT[day.month - 1]} {buddhist_year(day.year)}"
    else:
        text = _clean(day, "ไม่ระบุวันที่")
    return _with_time(text, occurred_time)


def _with_time(text: str, occurred_time: object) -> str:
    if isinstance(occurred_time, time):
        return f"{text} {occurred_time:%H:%M}".strip()
    return text


def format_buddhist_month(value: date | datetime) -> str:
    return f"เดือน{THAI_MONTHS[value.month - 1]} {buddhist_year(value.year)}"


def format_transaction_confirmation(transaction: Mapping[str, object]) -> str:
    """Confirm one saved income or expense transaction in Thai."""

    kind = _kind(transaction.get("type"))
    amount = abs(_decimal(transaction.get("amount", 0)))
    return limit_line_text(
        f"✅ จดแล้ว! {kind} {format_amount(amount)} บาท\n"
        f"{_details(transaction)}\n\n"
        'จดผิด? พิมพ์ "ลบล่าสุด" ได้เลย'
    )


def format_edit_confirmation(
    transaction: Mapping[str, object], *, before: Mapping[str, object] | None = None
) -> str:
    """Confirm that a transaction was replaced in Thai, naming what the edit replaced."""

    kind = _kind(transaction.get("type"))
    amount = abs(_decimal(transaction.get("amount", 0)))
    changes = edit_changes(before, transaction)
    replaced = f"\nเดิม: {' · '.join(changes)}" if changes else ""
    return limit_line_text(
        f"✏️ แก้แล้ว! ตอนนี้เป็น{kind} {format_amount(amount)} บาท\n"
        f"{_details(transaction)}{replaced}"
    )


def format_batch_confirmation(transactions: Iterable[Mapping[str, object]]) -> str:
    """Confirm an atomically saved multi-line batch of transactions in Thai."""

    items = list(transactions)
    income_total = Decimal("0")
    expense_total = Decimal("0")
    item_lines: list[str] = []

    for item in items:
        kind = _kind(item.get("type"))
        amount = abs(_decimal(item.get("amount", 0)))
        if kind == "รายรับ":
            income_total += amount
            sign = "+"
            icon = "🟢"
        elif kind == "โอน":
            sign = ""
            icon = "↔"
        else:
            expense_total += amount
            sign = "−"
            icon = "🔴"
        note = _note(item)
        category = _clean(item.get("category"), "ไม่ระบุหมวด")
        label = f"{note} · {category}" if note else category
        if item.get("account_route"):
            label = f"{label} · {item['account_route']}"
        happened_on = _with_time(_format_date(item.get("date")), item.get("occurred_time"))
        date_suffix = f" · {happened_on}" if happened_on else ""
        item_lines.append(f"{icon} {label} · {sign}{format_amount(amount)} บาท{date_suffix}")

    summary_lines: list[str] = []
    if income_total > 0:
        summary_lines.append(f"รวมรายรับ {format_amount(income_total)} บาท")
    if expense_total > 0:
        summary_lines.append(f"รวมรายจ่าย {format_amount(expense_total)} บาท")

    heading = f"✅ จดครบ {len(items):,} รายการแล้ว!"
    summary_block = "\n".join(summary_lines)
    full = f"{heading}\n\n" + "\n".join(item_lines)
    if summary_block:
        full += f"\n\n{summary_block}"
    if len(full) <= SAFE_LINE_TEXT_LIMIT:
        return full

    suffix = f"\n\n{summary_block}" if summary_block else ""
    shown: list[str] = []
    for idx, line in enumerate(item_lines):
        remaining = len(item_lines) - idx - 1
        more = f"\n…และอีก {remaining:,} รายการ" if remaining > 0 else ""
        candidate = f"{heading}\n\n" + "\n".join([*shown, line]) + more + suffix
        if len(candidate) <= SAFE_LINE_TEXT_LIMIT:
            shown.append(line)
        else:
            break

    omitted = len(item_lines) - len(shown)
    body = "\n".join(shown)
    if omitted > 0:
        more_line = f"…และอีก {omitted:,} รายการ"
        body = f"{body}\n{more_line}" if body else more_line
    return limit_line_text(f"{heading}\n\n{body}{suffix}")


def format_batch_error(line_number: int, line_text: str, reason: str | None) -> str:
    """Explain why a multi-line batch was rejected atomically without saving anything."""

    snippet = _clean(line_text, "")
    if len(snippet) > 120:
        snippet = f"{snippet[:119].rstrip()}…"
    cause = friendly_reason(reason)
    return limit_line_text(
        f'ยังไม่ได้จดรายการไหนเลยครับ เพราะบรรทัดที่ {line_number} ("{snippet}") ยังไม่ชัดเจน\n'
        f"{cause}\n\n"
        "แก้บรรทัดนี้แล้วส่งใหม่อีกครั้งได้เลยครับ"
    )


def signed_amount(transaction: Mapping[str, object]) -> str:
    """Card-style amount: -฿50 for an expense, +฿20,000 for income."""

    kind = _kind(transaction.get("type"))
    sign = {"รายรับ": "+", "รายจ่าย": "-", "โอน": ""}[kind]
    return f"{sign}฿{format_amount(abs(_decimal(transaction.get('amount', 0))))}"


def edit_changes(before: Mapping[str, object] | None, after: Mapping[str, object]) -> list[str]:
    """The old values an edit replaced, in card order: amount, category, note, date."""

    if before is None:
        return []
    changes = []
    if signed_amount(before) != signed_amount(after):
        changes.append(signed_amount(before))
    if _clean(before.get("category"), "") != _clean(after.get("category"), ""):
        changes.append(_clean(before.get("category"), "ไม่ระบุหมวด"))
    if _note(before) != _note(after):
        changes.append(_note(before) or "ไม่มีรายการ")
    if _format_date(before.get("date")) != _format_date(after.get("date")):
        changes.append(_format_date(before.get("date")) or "ไม่ระบุวันที่")
    if before.get("occurred_time") != after.get("occurred_time"):
        changes.append(_with_time("", before.get("occurred_time")) or "ไม่ระบุเวลา")
    if before.get("account_route") != after.get("account_route"):
        changes.append(str(before.get("account_route") or "บัญชีหลัก"))
    return changes


def _note(transaction: Mapping[str, object]) -> str:
    note = _clean(transaction.get("note"), "")
    return "" if note == "ไม่ระบุรายการ" else note


def format_delete_confirmation_prompt(transaction: Mapping[str, object]) -> str:
    """Identify the exact transaction awaiting deletion confirmation."""

    kind = _kind(transaction.get("type"))
    amount = abs(_decimal(transaction.get("amount", 0)))
    return limit_line_text(
        "ลบรายการนี้ไหมครับ?\n"
        f"{kind} {format_amount(amount)} บาท\n"
        f"{_details(transaction, missing_date='ไม่ระบุวันที่')}\n\n"
        'พิมพ์ "ยืนยัน" เพื่อลบ หรือ "ยกเลิก" ถ้าไม่ลบ'
    )


def format_delete_success(transaction: Mapping[str, object]) -> str:
    """Confirm a completed deletion and advertise the 10-minute undo window."""

    return limit_line_text(
        "🗑️ ลบแล้ว\n"
        f"{_short_line(transaction)}\n\n"
        'เผลอลบ? พิมพ์ "เลิกทำ" ภายใน 10 นาทีเพื่อเอาคืน'
    )


def format_delete_all_confirmation_prompt(transaction_count: int) -> str:
    """Warn before irreversibly erasing every piece of the user's data."""

    return limit_line_text(
        "⚠️ จะลบข้อมูลทั้งหมดจริงไหมครับ?\n"
        f"รายการ {transaction_count:,} รายการ เป้าหมายการออม ข้อเสนอแนะ รายงานปัญหา "
        "และสิ่งที่ค้างไว้จะหายหมด "
        "และเอาคืนไม่ได้\n"
        "(ระบบยังเก็บบันทึกการทำงานบางส่วนไว้ เพื่อป้องกันข้อผิดพลาด)\n\n"
        'พิมพ์ "ยืนยัน" เพื่อลบทั้งหมด หรือ "ยกเลิก" ถ้าไม่ลบ'
    )


def format_delete_all_success() -> str:
    """Confirm a completed total wipe without advertising an undo window."""

    return limit_line_text(
        "🗑️ ลบข้อมูลทั้งหมดแล้ว\n"
        "ลบรายการ เป้าหมายการออม ข้อเสนอแนะ รายงานปัญหา และสิ่งที่ค้างไว้ให้หมดแล้วครับ"
    )


def format_delete_all_cancelled() -> str:
    return "โอเค ไม่ลบแล้ว ข้อมูลยังอยู่ครบครับ"


def format_delete_all_no_data() -> str:
    return "ยังไม่มีข้อมูลให้ลบครับ"


def format_delete_all_expired() -> str:
    return 'คำสั่งลบทั้งหมดหมดเวลาแล้ว ถ้ายังอยากลบ พิมพ์ "ลบข้อมูลทั้งหมด" อีกครั้งครับ'


def format_undo_restored(transaction: Mapping[str, object]) -> str:
    """Confirm that a deleted transaction was restored from its snapshot."""

    return limit_line_text(f"↩️ เอาคืนมาแล้ว\n{_short_line(transaction)}")


def format_undo_expired() -> str:
    return "เลย 10 นาทีแล้ว เลยเอารายการที่ลบคืนมาไม่ได้ครับ"


def format_undo_unavailable() -> str:
    return "ไม่มีรายการที่เพิ่งลบให้เอาคืนครับ"


def format_delete_not_confirmed_yet() -> str:
    return 'ยังไม่ได้ลบอะไรเลยครับ พิมพ์ "ยืนยัน" เพื่อลบ หรือ "ยกเลิก" ถ้าไม่ลบ'


def format_undo_id_collision() -> str:
    return "เอารายการคืนไม่ได้ เพราะมีข้อมูลอื่นซ้ำกันอยู่ครับ"


def format_recent_transactions(
    transactions: Iterable[Mapping[str, object]],
    *,
    limit: int = 10,
) -> str:
    """Render recent transactions as a compact list, newest first."""

    if limit <= 0:
        return "ยังไม่มีรายการให้ดูครับ"

    items = list(transactions)[:limit]
    if not items:
        return 'ยังไม่มีรายการเลย ลองพิมพ์ "ข้าว 50" ดูครับ'

    lines = ["🧾 รายการล่าสุด", ""]
    for item in items:
        kind = _kind(item.get("type"))
        sign = {"รายรับ": "+", "รายจ่าย": "−", "โอน": ""}[kind]
        icon = {"รายรับ": "🟢", "รายจ่าย": "🔴", "โอน": "↔"}[kind]
        amount = format_amount(abs(_decimal(item.get("amount", 0))))
        category = _clean(item.get("category"), "ไม่ระบุหมวด")
        if item.get("account_route"):
            category = f"{category} · {item['account_route']}"
        happened_on = _with_time(_format_date(item.get("date")), item.get("occurred_time")) or "ไม่ระบุวันที่"
        lines.append(f"{icon} {happened_on} · {category} · {sign}{amount} บาท")

    return limit_line_text("\n".join(lines))


def format_monthly_summary(summary: Mapping[str, object]) -> str:
    """Render totals and optional leading expense categories for a month."""

    income = _decimal(summary.get("income", 0))
    expense = abs(_decimal(summary.get("expense", 0)))
    balance_value = summary.get("balance")
    balance = (
        _decimal(balance_value) if balance_value is not None else income - expense
    )
    month = _clean(summary.get("month"), "เดือนนี้")

    lines = [
        f"📊 สรุป{month}",
        "",
        f"รายรับ {format_amount(income)} บาท",
        f"รายจ่าย {format_amount(expense)} บาท",
        f"เหลือ {format_amount(balance)} บาท"
        if balance >= 0
        else f"ใช้เกินไป {format_amount(-balance)} บาท",
    ]
    count = summary.get("transaction_count")
    if isinstance(count, int) and count >= 0:
        lines.append(f"จดไปแล้ว {count:,} รายการ")

    categories = summary.get("top_categories")
    if isinstance(categories, list) and categories:
        lines.extend(["", "ใช้เงินกับอะไรมากสุด"])
        for item in categories[:3]:
            if not isinstance(item, Mapping):
                continue
            category = _clean(item.get("category"), "ไม่ระบุหมวด")
            amount = format_amount(abs(_decimal(item.get("amount", 0))))
            lines.append(f"• {category} {amount} บาท")

    return limit_line_text("\n".join(lines))


def format_savings_goal(goal: Mapping[str, object]) -> str:
    """Render one savings goal with bounded progress and remaining amount."""

    name = _clean(goal.get("name"), "เป้าหมายการออม")
    target = max(_decimal(goal.get("target", 0)), Decimal("0"))
    saved = max(_decimal(goal.get("saved", 0)), Decimal("0"))
    remaining = max(target - saved, Decimal("0"))
    percent = Decimal("0") if target == 0 else saved * 100 / target
    display_percent = min(percent, Decimal("100"))

    lines = [
        f"🎯 {name}",
        f"ออมแล้ว {format_amount(saved)} จาก {format_amount(target)} บาท "
        f"({format_amount(display_percent)}%)",
    ]
    if remaining:
        lines.append(f"อีก {format_amount(remaining)} บาทก็ถึงเป้า")
    elif target > 0:
        lines.append("ถึงเป้าแล้ว เก่งมาก 🎉")

    due_date = _format_date(goal.get("due_date"))
    if due_date:
        lines.append(f"ภายใน {due_date}")
    return limit_line_text("\n".join(lines))


# Both names are convenient at integration sites.
format_savings_progress = format_savings_goal


def format_savings_goal_created(goal: Mapping[str, object]) -> str:
    return limit_line_text(f"ตั้งเป้าเรียบร้อย!\n\n{format_savings_goal(goal)}")


def format_savings_added(goal: Mapping[str, object]) -> str:
    return limit_line_text(f"💰 เก็บเพิ่มแล้ว!\n\n{format_savings_goal(goal)}")


def format_no_savings_goal() -> str:
    return 'ยังไม่มีเป้าหมายการออม ลองพิมพ์ "ตั้งเป้า 1500 ซื้อหนังสือ" ดูครับ'


def friendly_reason(reason: str | None) -> str:
    """Map a parser reason to user-facing copy (unknown reasons pass through)."""

    text = _clean(reason, "")
    if not text:
        return UNKNOWN_HEADING
    return FRIENDLY_REASONS.get(text, text)


def format_unknown_message(reason: str | None = None) -> str:
    """Explain an unresolved command, optionally including the parser reason."""

    heading = friendly_reason(reason)
    if heading != UNKNOWN_HEADING:
        return f"{heading}\n\n{HELP_HINT}"
    return (
        f"{UNKNOWN_HEADING}\n"
        "ลองพิมพ์แบบนี้ดูครับ\n"
        "• ข้าว 50\n"
        "• เงินเดือน 20000\n"
        "• สรุปเดือนนี้\n\n"
        f"หรือ{HELP_HINT}"
    )


def format_pending_transaction_prompt(
    *,
    amount: object | None,
    description: str | None,
) -> str:
    if amount is None:
        item = _clean(description, "รายการนี้")
        return f"{item} กี่บาทครับ? พิมพ์แค่ตัวเลขได้เลย เช่น 50"
    if item := _clean(description, ""):
        return limit_line_text(f'{item} {format_amount(amount)} บาท เป็นรายรับหรือรายจ่ายครับ?\nกดปุ่มด้านล่าง หรือตอบ "รายจ่าย" / "รายรับ" ได้เลย')
    return f'{format_amount(amount)} บาทนี้ เป็นรายรับหรือรายจ่ายครับ? ตอบสั้นๆ ได้เลย เช่น "รายจ่าย"'


def format_pending_conflict() -> str:
    return 'ข้อความนี้ไม่ตรงกับรายการที่ถามค้างไว้ครับ ตอบเฉพาะที่ขาด หรือพิมพ์ "ยกเลิก"'


def format_invalid_followup() -> str:
    return 'ยังจดไม่ได้ ขาดข้อมูลอีกนิดครับ ตอบเฉพาะที่ถาม หรือพิมพ์ "ยกเลิก"'


def format_feedback_success(rating: int) -> str:
    return limit_line_text(f"ได้รับแล้ว {rating} ดาว ขอบคุณที่ช่วยให้หมูตุ๋นดีขึ้นครับ 🐷")


def format_feedback_instruction() -> str:
    return limit_line_text(
        'อยากบอกอะไรหมูตุ๋น พิมพ์ "เสนอแนะ" ตามด้วยคะแนน 1-5 และข้อความ (ถ้ามี) เช่น\n'
        "• เสนอแนะ 5\n"
        "• เสนอแนะ 4 ใช้ง่ายดีครับ"
    )


def format_feedback_invalid_rating() -> str:
    return 'คะแนนต้องเป็นเลข 1 ถึง 5 ครับ เช่น "เสนอแนะ 5"'


def format_feedback_comment_too_long() -> str:
    return "ข้อความยาวไปหน่อย ได้ไม่เกิน 1,000 ตัวอักษร ช่วยย่อแล้วส่งใหม่นะครับ"


def format_problem_report_instruction() -> str:
    return limit_line_text(
        "แจ้งปัญหาได้โดยพิมพ์ 'แจ้งปัญหา <ข้อความ>' ครับ ไม่ต้องให้คะแนน\n"
        "บอกสั้น ๆ ว่าทำอะไร คาดว่าจะเกิดอะไร และเกิดอะไรขึ้นจริง เช่น:\n"
        "แจ้งปัญหา พิมพ์สรุปเดือนนี้แล้ว คาดว่าจะเห็นยอดสรุป แต่บอตไม่ตอบ\n"
        "ใช้ตัวเลขสมมติและไม่ส่งรหัสผ่านหรือข้อมูลบัญชีครับ"
    )


def format_problem_report_too_long() -> str:
    return "ข้อความรายงานปัญหายาวเกินไป (สูงสุด 1000 ตัวอักษร) กรุณาสรุปแล้วส่งใหม่ครับ"


def format_problem_report_reference(report_id: str) -> str:
    return f"PR-{report_id}"


def format_problem_report_success(report_id: str) -> str:
    """Acknowledge a saved report with its opaque reference; never echo the body."""

    return limit_line_text(
        "บันทึกรายงานปัญหาแล้วครับ 🐷\n"
        f"รหัสอ้างอิง: {format_problem_report_reference(report_id)}\n"
        "ขอบคุณที่ช่วยพัฒนาหมูตุ๋นครับ"
    )


def format_export_link(url: str) -> str:
    return f"📄 ไฟล์ CSV พร้อมแล้ว กดลิงก์เพื่อดาวน์โหลด (ใช้ได้ 10 นาที)\n{url}"


def format_export_no_data() -> str:
    return "ยังไม่มีรายการให้ส่งออกครับ"


def format_export_unavailable() -> str:
    return "ตอนนี้ส่งออกข้อมูลไม่ได้ ลองใหม่อีกสักพักนะครับ"


def format_onboarding_welcome() -> str:
    return limit_line_text(
        "🐷 สวัสดีครับ หมูตุ๋นช่วยจดรายรับรายจ่ายและเงินออมให้ แค่พิมพ์ในแชต\n\n"
        "ลองเลย เช่น\n"
        "• ข้าว 50\n"
        "• เงินเดือน 20000\n"
        "• สรุปเดือนนี้\n\n"
        'ดูคำสั่งทั้งหมด: "ช่วยเหลือ"\n'
        'ดูข้อความนี้อีกครั้ง: "เริ่มใช้งาน"\n'
        'บอกความเห็น: "เสนอแนะ 5 ใช้ง่ายดี"\n\n'
        'ข้อมูลของคุณแยกตามบัญชี LINE และลบทั้งหมดได้ทุกเมื่อด้วย "ลบข้อมูลทั้งหมด"'
    )


def format_onboarding_usage() -> str:
    return limit_line_text('พิมพ์แค่ "เริ่มใช้งาน" คำเดียวพอครับ ไม่ต้องใส่อะไรต่อท้าย')


# Help follows the ref: a short lead-in, then one answer per quick-reply topic, each
# opening with "[<topic>]". Keys must match postback.HELP_TOPICS.
HELP_TOPIC_TITLES: Final[dict[str, str]] = {
    "expense": "💸 จดรายจ่าย",
    "income": "🤑 จดรายรับ",
    "categories": "📊 หมวดและงบ",
    "privacy": "🔒 นโยบายข้อมูลส่วนตัว",
    "other": "❓ ปัญหาอื่นๆ",
}
_HELP_TOPIC_BODIES: Final[dict[str, str]] = {
    "expense": (
        "🐷 จ่ายค่าอะไรไป บอกหมูตุ๋นได้เลยนะครับ หมูตุ๋นจะจดและจัดประเภทให้อัตโนมัติครับ\n\n"
        'เช่น "ชาบู 300" หรือ "ค่าแท็กซี่ 150"\n'
        "จดหลายรายการพร้อมกันได้ แค่พิมพ์แยกบรรทัดละ 1 รายการ\n"
        'ถ้าจดผิด พิมพ์แก้รายการล่าสุดได้ เช่น "แก้ 60" หรือ "แก้ เมื่อวาน"'
    ),
    "income": (
        "🐷 ได้รับเงินมา บอกหมูตุ๋นได้เลยนะครับ หมูตุ๋นจะจดและจัดประเภทให้อัตโนมัติครับ\n\n"
        'เช่น "เงินเดือน 25000" หรือ "โบนัส 5000"'
    ),
    "categories": (
        "🐷 ตอนนี้หมูตุ๋นจัดหมวดให้อัตโนมัติจากชื่อรายการครับ "
        "ดูยอดแต่ละหมวดได้ที่เมนู 'หมวด/งบ' และเปลี่ยนหมวดของรายการไหนก็ได้ด้วยปุ่มดินสอบนการ์ดรายการนั้น\n\n"
        "ส่วนการตั้งงบรายหมวดยังไม่เปิดให้ใช้นะครับ"
    ),
    "privacy": (
        "🐷 ไม่ต้องกังวลเรื่องข้อมูลส่วนตัวนะครับ หมูตุ๋นเก็บแค่รายการที่คุณจด แยกตามบัญชี LINE "
        "ไม่เก็บชื่อหรือเบอร์โทรศัพท์\n\n"
        'ลบข้อมูลทั้งหมดได้ทุกเมื่อด้วย "ลบข้อมูลทั้งหมด"'
    ),
    "other": (
        "🐷 ขออภัยสำหรับปัญหาที่เกิดขึ้นนะครับ\n\n"
        'บอกทีมงานได้เลย พิมพ์ "เสนอแนะ" ตามด้วยคะแนน 1-5 และเรื่องที่เจอ\n'
        '👉 เช่น "เสนอแนะ 3 สรุปไม่ขึ้น"\n\n'
        "แจ้งปัญหา: แจ้งปัญหา <ข้อความ> (ไม่ต้องให้คะแนน)\n"
        '👉 เช่น "แจ้งปัญหา พิมพ์สรุปเดือนนี้แล้วบอตไม่ตอบ"\n\n'
        "ทีมงานจะรีบดูแลให้เร็วที่สุดครับ 🙏"
    ),
}
HELP_TOPIC_TEXT: Final[dict[str, str]] = {
    topic: f"[{title}]\n\n{_HELP_TOPIC_BODIES[topic]}" for topic, title in HELP_TOPIC_TITLES.items()
}

# The rich menu's "จด" tile answers with this card text (flex.compose_card).
COMPOSE_PROMPT_LINES: Final = (
    "🐷 พิมพ์บอกหมูตุ๋นได้เลย เช่น",
    "- ข้าวมันไก่ 50",
    "- เงินเดือน 20000",
    "หมูตุ๋นจะจดและจัดประเภทให้อัตโนมัติครับ",
)


def format_compose_prompt() -> str:
    return "\n".join(COMPOSE_PROMPT_LINES)


def format_already_deleted() -> str:
    return "รายการนี้ลบไปแล้วครับ"


def format_not_deleted() -> str:
    return "รายการนี้ยังไม่ได้ถูกลบครับ"


def format_undo_button_expired() -> str:
    return "เลย 10 นาทีแล้ว หรือมีคำสั่งใหม่มาแทน เลยเอาคืนไม่ได้ครับ"


def format_help_message() -> str:
    return "🐷 สงสัยตรงไหนครับ เลือกหัวข้อจากเมนูด้านล่างได้เลยนะครับ 💕"


def limit_line_text(text: str, limit: int = SAFE_LINE_TEXT_LIMIT) -> str:
    """Keep generated text under LINE's limit without cutting silently."""

    if limit < 2:
        raise ValueError("limit must be at least 2")
    if len(text) <= limit:
        return text
    return f"{text[: limit - 1].rstrip()}…"


def _details(transaction: Mapping[str, object], *, missing_date: str = "") -> str:
    """One line: note · category · date (note and date only when known)."""

    parts = []
    note = _clean(transaction.get("note"), "")
    if note and note != "ไม่ระบุรายการ":
        parts.append(note)
    parts.append(_clean(transaction.get("category"), "ไม่ระบุหมวด"))
    if transaction.get("account_route"):
        parts.append(str(transaction["account_route"]))
    happened_on = _with_time(_format_date(transaction.get("date")) or missing_date, transaction.get("occurred_time"))
    if happened_on:
        parts.append(happened_on)
    return " · ".join(parts)


def _short_line(transaction: Mapping[str, object]) -> str:
    amount = abs(_decimal(transaction.get("amount", 0)))
    category = _clean(transaction.get("category"), "ไม่ระบุหมวด")
    happened_on = _with_time(_format_date(transaction.get("date")) or "ไม่ระบุวันที่", transaction.get("occurred_time"))
    return f"{category} · {format_amount(amount)} บาท · {happened_on}"


def _decimal(value: object) -> Decimal:
    if isinstance(value, bool) or value is None:
        return Decimal("0")
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal("0")
    return number if number.is_finite() else Decimal("0")


def _kind(value: object) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in {"income", "รายรับ", "รับ", "+", "credit"}:
        return "รายรับ"
    if normalized == "transfer":
        return "โอน"
    return "รายจ่าย"


def _clean(value: object, fallback: str) -> str:
    if value is None:
        return fallback
    text = str(value).strip().replace("\n", " ")
    return text or fallback


def _format_date(value: object) -> str:
    if isinstance(value, datetime):
        return format_buddhist_date(value)
    if isinstance(value, date):
        return format_buddhist_date(value)
    return _clean(value, "")
