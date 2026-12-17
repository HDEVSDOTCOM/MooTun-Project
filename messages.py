"""Thai text-message formatting for MooToon.

The formatters accept ``TypedDict``-shaped mappings, but at runtime ordinary
dictionaries are enough.  This keeps database and webhook integration simple.

Copy style (owner's choice 2026-12-14): formal, natural Thai with no ครับ/ค่ะ (the AI
"turned on" card title is the one exception), lead with the result, one idea per line, a blank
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

UNKNOWN_HEADING: Final = "ระบบไม่เข้าใจข้อความนี้ 🐷"
HELP_HINT: Final = 'พิมพ์ "ช่วยเหลือ" เพื่อดูวิธีใช้งาน'

class Notice(NamedTuple):
    """The words of one short event card; ``text`` is its altText."""

    kind: str
    title: str
    lines: tuple[str, ...]

    @property
    def text(self) -> str:
        return "\n".join((self.title, *self.lines))


class Card(NamedTuple):
    """The words of one short chat card (``flex.notice_card``) and the pig pose beside them.

    The reply's altText stays the plain-text wording that ``format_*`` returns, so notifications
    and replays read as before; the card carries the same news in fewer words.
    """

    kind: str
    title: str
    lines: tuple[str, ...]
    pose: str
    footnote: str | None = None


# The Mini App's consent prompts show this while the provider is on a free tier that may train on
# and read what is sent; the chat card says the same in fewer words.
AI_FREE_TIER_NOTICE: Final = (
    "ตอนนี้เป็นบริการแบบฟรี ผู้ให้บริการอาจนำสิ่งที่ส่งไปพัฒนาบริการและให้คนเปิดอ่านได้ อย่าส่งข้อมูลส่วนตัวหรือข้อมูลลับ (สำหรับอายุ 18 ปีขึ้นไป)"
)
AI_FREE_TIER_FOOTNOTE: Final = (
    "บริการนี้ไม่มีค่าใช้จ่าย ผู้ให้บริการอาจนำข้อมูลไปพัฒนาบริการและอาจมีบุคคลเปิดอ่าน กรุณาอย่าส่งข้อมูลส่วนตัวหรือข้อมูลลับ สำหรับผู้มีอายุ 18 ปีขึ้นไป"
)
AI_CONSENT: Final = Notice("ask", "ใช้ AI ช่วยอ่านข้อความหรือไม่", (
    "ระบบจะส่งเฉพาะข้อความที่อ่านไม่ได้ วันที่ และชื่อหมวดหมู่กับบัญชี ให้บริการ AI ภายนอก",
    "ระบบไม่ส่ง LINE ID และจะไม่บันทึกจนกว่าคุณจะกดบันทึก",
))
AI_CONSENT_GRANTED: Final = Notice(
    "success", "เปิดระบบ AI ของหมูตุ๋น พร้อมให้บริการแล้วครับ", ("กรุณาส่งข้อความล่าสุดอีกครั้ง",))
AI_CONSENT_DECLINED: Final = Notice(
    "info", "ปิดการใช้ AI ช่วยอ่านแล้ว", ("ยังบันทึกรายการได้ตามปกติ และเปลี่ยนได้ที่หน้าตั้งค่า",))
# The card that ends the Mini App's start page (/app/start).
START_READY: Final = Notice(
    "success", "พร้อมใช้งานแล้ว", ('กรุณาพิมพ์ "ข้าว 50" เพื่อเริ่มบันทึก',))
START_EXAMPLE: Final = "ข้าว 50"
# Welcome (a follow and "เริ่มใช้งาน"): a short greeting card, then a carousel of five cards. The
# pictures carry no words; each card's heading and line are Flex text.
WELCOME_GREETING: Final = Notice("info", "สวัสดี ยินดีต้อนรับ", ("หมูตุ๋นช่วยบันทึกรายรับรายจ่าย เพียงพิมพ์ในแชต",))
WELCOME_ALT: Final = "หมูตุ๋นพร้อมแล้ว เลื่อนดูว่าทำอะไรได้บ้าง"
WELCOME_START_BUTTON: Final = "เริ่มใช้งาน (1 นาที)"
WELCOME_TRY_BUTTON: Final = "ลองบันทึก"  # without a LIFF ID the button fills in the keyboard instead


class WelcomeCard(NamedTuple):
    title: str
    line: str
    footnote: str | None = None


WELCOME_CARDS: Final = (
    WelcomeCard("พิมพ์ข้อความ ระบบบันทึกให้", 'พิมพ์ "ข้าว 50" ระบบจัดหมวดหมู่ให้อัตโนมัติ'),
    WelcomeCard("บันทึกหลายรายการพร้อมกัน", "บรรทัดละหนึ่งรายการ ใส่วันที่ในบรรทัดแรกได้"),
    WelcomeCard("ดูยอดคงเหลือได้ทันที", 'พิมพ์ "สรุป" เพื่อดูยอดของเดือนนี้'),
    WelcomeCard("พิมพ์ไม่ชัดเจนก็อ่านได้", "เปิดให้ AI ช่วยอ่านได้ และต้องยืนยันก่อนบันทึกทุกครั้ง"),
    WelcomeCard("เริ่มต้นภายใน 1 นาที", "ตั้งเงินตั้งต้น เป้าหมายการออม และหมวดหมู่ที่ใช้",
                "ข้อมูลแยกตามบัญชี LINE ลบได้ทุกเมื่อ"),
)
# "เริ่มใช้งาน" followed by anything else: the ask card that shows the exact command.
ONBOARDING_USAGE: Final = Notice(
    "ask", "กรุณาพิมพ์เพียงคำเดียว", ('พิมพ์ "เริ่มใช้งาน" โดยไม่ต้องใส่ข้อความต่อท้าย',))
ONBOARDING_COMMAND: Final = "เริ่มใช้งาน"
AI_PROPOSAL_TITLE: Final = "ตรวจสอบรายการ"
AI_CANCELLED: Final = Notice("info", "ยกเลิกข้อเสนอแล้ว", ("รายการนี้ยังไม่ได้ถูกบันทึก",))
AI_EXPIRED: Final = Notice(
    "oops", "ข้อเสนอนี้ใช้งานไม่ได้แล้ว", ("ข้อเสนอหมดอายุหรือถูกใช้ไปแล้ว กรุณาส่งรายการใหม่",))
AI_LIMIT_NOTICE: Final = Notice("warn", "การใช้ AI ถึงขีดจำกัดแล้ว", ("ยังบันทึกด้วยคำสั่งเดิมได้ เช่น ข้าว 50",))

# Parser reasons stay stable (code compares them); users see these instead.
FRIENDLY_REASONS: Final[dict[str, str]] = {
    "ไม่รู้จักคำสั่ง": UNKNOWN_HEADING,
    "คำสั่งสรุปมีคำต่อท้าย": 'พิมพ์ "สรุป" เพื่อดูยอดเดือนนี้',
    "ไม่มีข้อความให้ประมวลผล": "ไม่พบข้อความ กรุณาพิมพ์ใหม่อีกครั้ง",
    "กรุณาระบุว่าเป็นรายรับหรือรายจ่าย": 'กรุณาระบุว่าเป็นรายรับหรือรายจ่าย เช่น "จ่าย ของขวัญ 300" หรือ "รับ ค่าขนม 500"',
    "กรุณาระบุจำนวนเงินของเป้าหมาย": 'กรุณาระบุจำนวนเงินของเป้าหมาย เช่น "ตั้งเป้า 1500 ซื้อหนังสือ"',
    "กรุณาระบุจำนวนเงินที่ออม": 'กรุณาระบุจำนวนเงินที่ต้องการออม เช่น "ออม 100"',
    "คำสั่งเพิ่มเงินออมมีข้อมูลที่ไม่รู้จัก": 'คำสั่งออมระบุได้เฉพาะจำนวนเงิน เช่น "ออม 100"',
    "จำนวนเงินต้องมากกว่า 0": "จำนวนเงินต้องมากกว่า 0 บาท",
    "จำนวนเงินมีทศนิยมได้ไม่เกิน 2 ตำแหน่ง": "จำนวนเงินมีทศนิยมได้ไม่เกิน 2 ตำแหน่ง เช่น 45.50",
    "รูปแบบจำนวนเงินไม่ถูกต้อง": "ระบบอ่านจำนวนเงินไม่ได้ กรุณาพิมพ์เป็นตัวเลข เช่น 50 หรือ 1,250",
    "พบจำนวนเงินมากกว่าหนึ่งค่า": "พบจำนวนเงินมากกว่าหนึ่งจำนวน กรุณาส่งทีละรายการ",
    "พบทั้งรายรับและรายจ่ายในข้อความเดียวกัน": "ข้อความนี้มีทั้งรายรับและรายจ่าย กรุณาแยกส่งทีละรายการ",
    "พบวันที่มากกว่าหนึ่งค่า": "พบวันที่มากกว่าหนึ่งวัน กรุณาระบุเพียงวันเดียว",
    "กรุณาระบุเวลาและรายการในบรรทัดเดียวกัน": "กรุณาระบุเวลาและรายการในบรรทัดเดียวกัน",
    "ข้อความนี้ไม่ชัดเจนว่าเป็นรายการที่เกิดขึ้นแล้ว": "ข้อความนี้ยังไม่ชัดเจนว่าเป็นรายการที่เกิดขึ้นแล้ว",
    "รูปแบบเวลาไม่ถูกต้อง": "รูปแบบเวลาไม่ถูกต้อง",
    "วันที่ไม่ถูกต้อง": 'วันที่ไม่ถูกต้อง กรุณาลองใหม่ เช่น "ข้าว 50 เมื่อวาน"',
    "ข้อความนี้เป็นการปฏิเสธ จึงยังไม่บันทึก": "ข้อความนี้เป็นประโยคปฏิเสธ ระบบจึงยังไม่บันทึก",
    "ข้อความนี้ดูเป็นรายการที่ยังไม่เกิดขึ้น จึงยังไม่บันทึก": "ข้อความนี้เป็นรายการที่ยังไม่เกิดขึ้น ระบบจึงยังไม่บันทึก",
    "ชื่อรายการยาวเกิน 500 ตัวอักษร": "ชื่อรายการต้องไม่เกิน 500 ตัวอักษร",
    "ชื่อหมวดยาวเกิน 100 ตัวอักษร": "ชื่อหมวดหมู่ต้องไม่เกิน 100 ตัวอักษร",
    "ชื่อเป้าหมายยาวเกิน 200 ตัวอักษร": "ชื่อเป้าหมายต้องไม่เกิน 200 ตัวอักษร",
    "ยังไม่มีข้อมูลธุรกรรมที่ใช้เติมรายการ": "ข้อมูลยังไม่ครบ กรุณาตอบเฉพาะข้อมูลที่ระบบสอบถาม",
    "ยังไม่มีข้อมูลใหม่ที่ใช้เติมรายการ": "ข้อความนี้ไม่มีข้อมูลที่ยังขาดอยู่ กรุณาตอบเฉพาะข้อมูลที่ระบบสอบถาม",
    'ข้อมูลนี้ขัดกับรายการที่ค้างไว้ครับ กรุณาส่งข้อมูลที่ขาด หรือพิมพ์ "ยกเลิก"':
        'ข้อความนี้ไม่ตรงกับรายการที่ค้างอยู่ กรุณาส่งเฉพาะข้อมูลที่ขาด หรือพิมพ์ "ยกเลิก"',
    'กรุณาระบุข้อมูลใหม่หลังคำว่า "แก้ไข" ครับ': 'กรุณาพิมพ์ข้อมูลใหม่ต่อจากคำว่า "แก้ไข" เช่น "แก้ไข ข้าว 60"',
    "คำสั่งแก้ไขต้องระบุรายการและจำนวนเงินให้ครบในข้อความเดียวครับ":
        'การแก้ไขต้องระบุทั้งชื่อรายการและจำนวนเงิน เช่น "แก้ไข ข้าว 60"',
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
    """Format a baht amount with separators: whole baht bare, otherwise both satang digits."""

    amount = _decimal(value)
    if amount == amount.to_integral_value():
        return f"{amount:,.0f}"
    return f"{amount:,.2f}"


def _format_percent(value: Decimal) -> str:
    """A percentage keeps only its meaningful decimals (33.3, not 33.30)."""

    if value == value.to_integral_value():
        return f"{value:,.0f}"
    return f"{value:,.2f}".rstrip("0").rstrip(".")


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
        f"✅ บันทึกรายการแล้ว {kind} {format_amount(amount)} บาท\n"
        f"{_details(transaction)}\n\n"
        'หากบันทึกผิด พิมพ์ "ลบล่าสุด"'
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
        f"✏️ แก้ไขรายการแล้ว ปัจจุบันเป็น{kind} {format_amount(amount)} บาท\n"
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
        elif kind == "โอน":
            sign = ""
        else:
            expense_total += amount
            sign = "−"
        note = _note(item)
        category = _clean(item.get("category"), "ไม่ระบุหมวด")
        label = f"{note} · {category}" if note else category
        if item.get("account_route"):
            label = f"{label} · {item['account_route']}"
        happened_on = _with_time(_format_date(item.get("date")), item.get("occurred_time"))
        date_suffix = f" · {happened_on}" if happened_on else ""
        item_lines.append(f"{label} · {sign}{format_amount(amount)} บาท{date_suffix}")

    summary_lines: list[str] = []
    if income_total > 0:
        summary_lines.append(f"รวมรายรับ {format_amount(income_total)} บาท")
    if expense_total > 0:
        summary_lines.append(f"รวมรายจ่าย {format_amount(expense_total)} บาท")

    heading = f"✅ บันทึกครบ {len(items):,} รายการแล้ว"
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
        f'ระบบยังไม่ได้บันทึกรายการใด เนื่องจากบรรทัดที่ {line_number} ("{snippet}") ยังไม่ชัดเจน\n'
        f"{cause}\n\n"
        "กรุณาแก้ไขบรรทัดนี้แล้วส่งใหม่อีกครั้ง"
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
        "ต้องการลบรายการนี้หรือไม่\n"
        f"{kind} {format_amount(amount)} บาท\n"
        f"{_details(transaction, missing_date='ไม่ระบุวันที่')}\n\n"
        'พิมพ์ "ยืนยัน" เพื่อลบ หรือ "ยกเลิก" เพื่อไม่ลบ'
    )


def format_delete_success(transaction: Mapping[str, object]) -> str:
    """Confirm a completed deletion and advertise the 10-minute undo window."""

    return limit_line_text(
        "🗑️ ลบรายการแล้ว\n"
        f"{_short_line(transaction)}\n\n"
        'หากต้องการกู้คืน พิมพ์ "เลิกทำ" ภายใน 10 นาที'
    )


def format_delete_all_confirmation_prompt(transaction_count: int, *, sheet_linked: bool = False) -> str:
    """Warn before irreversibly erasing every piece of the user's data."""

    return limit_line_text(
        "⚠️ ต้องการลบข้อมูลทั้งหมดหรือไม่\n"
        f"รายการ {transaction_count:,} รายการ เป้าหมายการออม ข้อเสนอแนะ รายงานปัญหา "
        "และข้อมูลที่ค้างอยู่จะถูกลบ "
        "และไม่สามารถกู้คืนได้\n"
        "(ระบบยังเก็บบันทึกการทำงานบางส่วนไว้ เพื่อป้องกันข้อผิดพลาด)\n"
        f"{DELETE_ALL_SHEET_FOOTNOTE + chr(10) if sheet_linked else ''}\n"
        'พิมพ์ "ยืนยัน" เพื่อลบทั้งหมด หรือ "ยกเลิก" เพื่อไม่ลบ'
    )


def format_delete_all_success() -> str:
    """Confirm a completed total wipe without advertising an undo window."""

    return limit_line_text(
        "🗑️ ลบข้อมูลทั้งหมดแล้ว\n"
        "ระบบได้ลบรายการ เป้าหมายการออม ข้อเสนอแนะ รายงานปัญหา และข้อมูลที่ค้างอยู่เรียบร้อยแล้ว"
    )


def format_delete_all_cancelled() -> str:
    return "ยกเลิกการลบแล้ว ข้อมูลทั้งหมดยังอยู่ครบถ้วน"


def format_delete_all_no_data() -> str:
    return "ไม่มีข้อมูลให้ลบ"


def format_delete_all_expired() -> str:
    return 'คำสั่งลบข้อมูลทั้งหมดหมดเวลาแล้ว หากยังต้องการลบ กรุณาพิมพ์ "ลบข้อมูลทั้งหมด" อีกครั้ง'


def format_undo_restored(transaction: Mapping[str, object]) -> str:
    """Confirm that a deleted transaction was restored from its snapshot."""

    return limit_line_text(f"↩️ กู้คืนรายการแล้ว\n{_short_line(transaction)}")


def format_undo_expired() -> str:
    return "เกิน 10 นาทีแล้ว จึงไม่สามารถกู้คืนรายการที่ลบได้"


def format_undo_unavailable() -> str:
    return "ไม่มีรายการที่ลบล่าสุดให้กู้คืน"


def format_delete_not_confirmed_yet() -> str:
    return 'ยังไม่มีการลบข้อมูล พิมพ์ "ยืนยัน" เพื่อลบ หรือ "ยกเลิก" เพื่อไม่ลบ'


def format_undo_id_collision() -> str:
    return "ไม่สามารถกู้คืนรายการได้ เนื่องจากมีข้อมูลซ้ำกัน"


def format_recent_transactions(
    transactions: Iterable[Mapping[str, object]],
    *,
    limit: int = 10,
) -> str:
    """Render recent transactions as a compact list, newest first."""

    if limit <= 0:
        return "ไม่มีรายการให้แสดง"

    items = list(transactions)[:limit]
    if not items:
        return 'ยังไม่มีรายการ กรุณาลองพิมพ์ "ข้าว 50"'

    lines = ["🧾 รายการล่าสุด", ""]
    for item in items:
        kind = _kind(item.get("type"))
        sign = {"รายรับ": "+", "รายจ่าย": "−", "โอน": ""}[kind]
        amount = format_amount(abs(_decimal(item.get("amount", 0))))
        category = _clean(item.get("category"), "ไม่ระบุหมวด")
        if item.get("account_route"):
            category = f"{category} · {item['account_route']}"
        happened_on = _with_time(_format_date(item.get("date")), item.get("occurred_time")) or "ไม่ระบุวันที่"
        lines.append(f"{happened_on} · {category} · {sign}{amount} บาท")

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
        f"สุทธิ {format_amount(balance)} บาท"
        if balance >= 0
        else f"รายจ่ายเกินรายรับ {format_amount(-balance)} บาท",
    ]
    count = summary.get("transaction_count")
    if isinstance(count, int) and count >= 0:
        lines.append(f"บันทึกแล้ว {count:,} รายการ")

    categories = summary.get("top_categories")
    if isinstance(categories, list) and categories:
        lines.extend(["", "หมวดหมู่ที่ใช้จ่ายมากที่สุด"])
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
        name,
        f"ออมแล้ว {format_amount(saved)} จาก {format_amount(target)} บาท "
        f"({_format_percent(display_percent)}%)",
    ]
    if remaining:
        lines.append(f"ยังขาดอีก {format_amount(remaining)} บาทจะถึงเป้าหมาย")
    elif target > 0:
        lines.append("ออมถึงเป้าหมายแล้ว")

    due_date = _format_date(goal.get("due_date"))
    if due_date:
        lines.append(f"ภายใน {due_date}")
    return limit_line_text("\n".join(lines))


# Both names are convenient at integration sites.
format_savings_progress = format_savings_goal


def format_savings_goal_created(goal: Mapping[str, object]) -> str:
    return limit_line_text(f"ตั้งเป้าหมายเรียบร้อยแล้ว\n\n{format_savings_goal(goal)}")


def format_savings_added(goal: Mapping[str, object]) -> str:
    return limit_line_text(f"💰 บันทึกเงินออมเพิ่มแล้ว\n\n{format_savings_goal(goal)}")


def format_no_savings_goal() -> str:
    return 'ยังไม่มีเป้าหมายการออม กรุณาลองพิมพ์ "ตั้งเป้า 1500 ซื้อหนังสือ"'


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
        "ตัวอย่างการพิมพ์\n"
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
        return f"{item} จำนวนเงินเท่าไร กรุณาพิมพ์เฉพาะตัวเลข เช่น 50"
    if item := _clean(description, ""):
        return limit_line_text(f'{item} {format_amount(amount)} บาท เป็นรายรับหรือรายจ่าย\nกรุณากดปุ่มด้านล่าง หรือตอบ "รายจ่าย" / "รายรับ"')
    return f'จำนวน {format_amount(amount)} บาท เป็นรายรับหรือรายจ่าย กรุณาตอบ เช่น "รายจ่าย"'


def format_pending_conflict() -> str:
    return 'ข้อความนี้ไม่ตรงกับรายการที่ค้างอยู่ กรุณาส่งเฉพาะข้อมูลที่ขาด หรือพิมพ์ "ยกเลิก"'


def format_invalid_followup() -> str:
    return 'ข้อมูลยังไม่ครบ กรุณาตอบเฉพาะข้อมูลที่ระบบสอบถาม หรือพิมพ์ "ยกเลิก"'


def format_feedback_success(rating: int) -> str:
    return limit_line_text(f"ได้รับคะแนน {rating} ดาวแล้ว ขอบคุณสำหรับข้อเสนอแนะ 🐷")


def format_feedback_instruction() -> str:
    return limit_line_text(
        'หากต้องการเสนอแนะ พิมพ์ "เสนอแนะ" ตามด้วยคะแนน 1-5 และข้อความ (ถ้ามี) เช่น\n'
        "• เสนอแนะ 5\n"
        "• เสนอแนะ 4 ใช้งานง่าย"
    )


def format_feedback_invalid_rating() -> str:
    return 'คะแนนต้องเป็นตัวเลข 1 ถึง 5 เช่น "เสนอแนะ 5"'


def format_feedback_comment_too_long() -> str:
    return "ข้อความต้องไม่เกิน 1,000 ตัวอักษร กรุณาย่อแล้วส่งใหม่"


def format_problem_report_instruction() -> str:
    return limit_line_text(
        "แจ้งปัญหาได้โดยพิมพ์ 'แจ้งปัญหา <ข้อความ>' โดยไม่ต้องให้คะแนน\n"
        "กรุณาระบุว่าทำอะไร คาดว่าจะเกิดอะไร และเกิดอะไรขึ้นจริง เช่น\n"
        "แจ้งปัญหา พิมพ์สรุปเดือนนี้แล้ว คาดว่าจะเห็นยอดสรุป แต่ระบบไม่ตอบ\n"
        "กรุณาใช้ตัวเลขสมมติ และไม่ส่งรหัสผ่านหรือข้อมูลบัญชี"
    )


def format_problem_report_too_long() -> str:
    return "ข้อความรายงานปัญหาต้องไม่เกิน 1,000 ตัวอักษร กรุณาสรุปแล้วส่งใหม่"


def format_problem_report_reference(report_id: str) -> str:
    return f"PR-{report_id}"


def format_problem_report_success(report_id: str) -> str:
    """Acknowledge a saved report with its opaque reference; never echo the body."""

    return limit_line_text(
        "บันทึกรายงานปัญหาแล้ว 🐷\n"
        f"รหัสอ้างอิง: {format_problem_report_reference(report_id)}\n"
        "ขอบคุณที่ช่วยพัฒนาบริการ"
    )


def format_export_link() -> str:
    """The notification text; the link itself is only the card button's address."""

    return "ไฟล์ CSV พร้อมแล้ว กรุณากดปุ่มดาวน์โหลด (ใช้ได้ 10 นาที)"


def format_export_no_data() -> str:
    return "ไม่มีรายการให้ส่งออก"


def format_export_unavailable() -> str:
    return "ขณะนี้ไม่สามารถส่งออกข้อมูลได้ กรุณาลองใหม่ภายหลัง"


# Help follows the ref: a short lead-in, then one answer per quick-reply topic, each
# opening with "[<topic>]". Keys must match postback.HELP_TOPICS.
HELP_TOPIC_TITLES: Final[dict[str, str]] = {
    "expense": "💸 บันทึกรายจ่าย",
    "income": "🤑 บันทึกรายรับ",
    "categories": "📊 หมวดและงบ",
    "privacy": "🔒 นโยบายข้อมูลส่วนตัว",
    "other": "❓ ปัญหาอื่นๆ",
}
_HELP_TOPIC_BODIES: Final[dict[str, str]] = {
    "expense": (
        "🐷 บันทึกรายจ่ายได้โดยพิมพ์ชื่อรายการตามด้วยจำนวนเงิน ระบบจะจัดหมวดหมู่ให้อัตโนมัติ\n\n"
        'เช่น "ชาบู 300" หรือ "ค่าแท็กซี่ 150"\n'
        "บันทึกหลายรายการพร้อมกันได้ โดยพิมพ์บรรทัดละ 1 รายการ\n"
        'หากบันทึกผิด สามารถแก้ไขรายการล่าสุดได้ เช่น "แก้ 60" หรือ "แก้ เมื่อวาน"'
    ),
    "income": (
        "🐷 บันทึกรายรับได้โดยพิมพ์ชื่อรายการตามด้วยจำนวนเงิน ระบบจะจัดหมวดหมู่ให้อัตโนมัติ\n\n"
        'เช่น "เงินเดือน 25000" หรือ "โบนัส 5000"'
    ),
    "categories": (
        "🐷 ระบบจัดหมวดหมู่จากชื่อรายการโดยอัตโนมัติ "
        "ดูยอดแต่ละหมวดหมู่ได้ที่เมนู 'หมวด/งบ' และเปลี่ยนหมวดหมู่ของรายการได้ด้วยปุ่มดินสอบนการ์ดรายการ\n\n"
        "ขณะนี้ยังไม่เปิดให้ตั้งงบประมาณรายหมวดหมู่"
    ),
    "privacy": (
        "🐷 ระบบเก็บรายการที่คุณบันทึก แยกตามบัญชี LINE "
        "และอาจเก็บสถิติการใช้งาน โดยไม่เก็บชื่อหรือหมายเลขโทรศัพท์\n\n"
        'คุณสามารถลบข้อมูลได้ทุกเมื่อด้วยคำสั่ง "ลบข้อมูลทั้งหมด"'
    ),
    "other": (
        "🐷 ขออภัยในความไม่สะดวก\n\n"
        'ส่งความคิดเห็นได้โดยพิมพ์ "เสนอแนะ" ตามด้วยคะแนน 1-5 และเรื่องที่พบ\n'
        'เช่น "เสนอแนะ 3 สรุปไม่ขึ้น"\n\n'
        "แจ้งปัญหา: แจ้งปัญหา <ข้อความ> (ไม่ต้องให้คะแนน)\n"
        'เช่น "แจ้งปัญหา พิมพ์สรุปเดือนนี้แล้วระบบไม่ตอบ"\n\n'
        "ทีมงานจะดูแลโดยเร็วที่สุด"
    ),
}
HELP_TOPIC_TEXT: Final[dict[str, str]] = {
    topic: f"[{title}]\n\n{_HELP_TOPIC_BODIES[topic]}" for topic, title in HELP_TOPIC_TITLES.items()
}

# A card's altText may hold one emoji; the topic's own icon stays and the pig of the body goes.
HELP_TOPIC_ALT: Final[dict[str, str]] = {
    topic: text.replace("🐷 ", "", 1) for topic, text in HELP_TOPIC_TEXT.items()
}

# The rich menu's "จด" tile answers with this card text (flex.compose_card).
COMPOSE_PROMPT_LINES: Final = (
    "🐷 กรุณาพิมพ์รายการ ตัวอย่างเช่น",
    "- ข้าวมันไก่ 50",
    "- เงินเดือน 20000",
    "ระบบจะบันทึกและจัดหมวดหมู่ให้อัตโนมัติ",
)


def format_compose_prompt() -> str:
    return "\n".join(COMPOSE_PROMPT_LINES)


def format_already_deleted() -> str:
    return "รายการนี้ถูกลบแล้ว"


def format_not_deleted() -> str:
    return "รายการนี้ยังไม่ถูกลบ"


def format_undo_button_expired() -> str:
    return "เกิน 10 นาทีแล้ว หรือมีคำสั่งใหม่เข้ามาแทน จึงไม่สามารถกู้คืนได้"


def format_help_message() -> str:
    return "🐷 ต้องการความช่วยเหลือเรื่องใด กรุณาเลือกหัวข้อจากเมนูด้านล่าง"


# ---------------------------------------------------------------------------------------------
# Chat cards. Every bot reply is a card (Flex); the ``format_*`` functions above stay the plain
# wording of its altText, and the ``Card`` values below are the short words on the card itself:
# a title of about 24 characters, one or two lines (help topics: three), no emoji.
# ---------------------------------------------------------------------------------------------

CONFIRM_COMMAND: Final = "ยืนยัน"
CANCEL_COMMAND: Final = "ยกเลิก"
HELP_COMMAND: Final = "ช่วยเหลือ"
DELETE_LATEST_COMMAND: Final = "ลบล่าสุด"
DELETE_ALL_COMMAND: Final = "ลบข้อมูลทั้งหมด"
UNKNOWN_EXAMPLE: Final = "ข้าว 50"
UNKNOWN_EXAMPLE_BUTTON: Final = "ลองพิมพ์ ข้าว 50"
SAVINGS_EXAMPLE: Final = "ตั้งเป้า 1500 ซื้อหนังสือ"
SAVINGS_EXAMPLE_BUTTON: Final = "ลองตั้งเป้าหมาย"
FEEDBACK_EXAMPLE: Final = "เสนอแนะ 5"
FEEDBACK_EXAMPLE_BUTTON: Final = "ลองพิมพ์ เสนอแนะ 5"
DOWNLOAD_BUTTON: Final = "ดาวน์โหลด"
CARD_TITLE_LIMIT: Final = 24

# Group 1: a message the bot cannot read.
UNKNOWN_CARD: Final = Card(
    "oops", "ระบบไม่เข้าใจข้อความนี้", ("กรุณาลองพิมพ์ตามตัวอย่าง หรือกดช่วยเหลือ",), "confused")
UNKNOWN_REASON_TITLE: Final = "ข้อความยังไม่ชัดเจน"

# Group 3: confirmations, cancels, restores and timeouts.
DELETE_ALL_CARD_TITLE: Final = "ลบข้อมูลทั้งหมดหรือไม่"
DELETE_ALL_FOOTNOTE: Final = "ระบบยังเก็บบันทึกการทำงานบางส่วนไว้ เพื่อป้องกันข้อผิดพลาด"
DELETE_ALL_SUCCESS_CARD: Final = Card(
    "success", "ลบข้อมูลทั้งหมดแล้ว",
    ("ระบบได้ลบรายการ เป้าหมายการออม ข้อเสนอแนะ รายงานปัญหา และข้อมูลที่ค้างอยู่เรียบร้อยแล้ว",), "delete")
DELETE_ALL_CANCELLED_CARD: Final = Card(
    "info", "ยกเลิกการลบแล้ว", ("ข้อมูลทั้งหมดยังอยู่ครบถ้วน",), "restore")
DELETE_ALL_NO_DATA_CARD: Final = Card(
    "info", "ไม่มีข้อมูลให้ลบ", ("ยังไม่มีข้อมูลของคุณในระบบ",), "help")
DELETE_ALL_EXPIRED_CARD: Final = Card(
    "oops", "คำสั่งลบหมดเวลาแล้ว", ('หากยังต้องการลบ กรุณาพิมพ์ "ลบข้อมูลทั้งหมด" อีกครั้ง',), "oops")
DELETE_EXPIRED_CARD: Final = Card(
    "oops", "คำสั่งลบหมดเวลาแล้ว", ('หากยังต้องการลบ กรุณาพิมพ์ "ลบล่าสุด" อีกครั้ง',), "oops")
DELETE_CANCELLED_CARD: Final = Card("info", "ยกเลิกการลบแล้ว", ("รายการนี้ยังอยู่เหมือนเดิม",), "restore")
DELETE_MISSING_CARD: Final = Card(
    "info", "ไม่พบรายการที่ต้องการลบ", ("รายการอาจถูกลบไปแล้ว",), "delete")
DELETE_NOT_CONFIRMED_CARD: Final = Card(
    "warn", "ยังไม่มีการลบข้อมูล", ("กรุณากดยืนยันเพื่อลบ หรือกดยกเลิกเพื่อไม่ลบ",), "warn")
NOTHING_TO_DELETE_CARD: Final = Card("info", "ไม่มีรายการให้ลบ", ("ยังไม่มีรายการที่บันทึกไว้",), "ask")
NOTHING_TO_EDIT_CARD: Final = Card("info", "ไม่มีรายการให้แก้ไข", ("ยังไม่มีรายการที่บันทึกไว้",), "ask")
UNDO_EXPIRED_CARD: Final = Card(
    "oops", "เกิน 10 นาทีแล้ว", ("ไม่สามารถกู้คืนรายการที่ลบได้",), "oops")
UNDO_UNAVAILABLE_CARD: Final = Card("info", "ไม่มีรายการให้กู้คืน", ("ไม่พบรายการที่ลบล่าสุด",), "help")
UNDO_COLLISION_CARD: Final = Card("oops", "ไม่สามารถกู้คืนได้", ("เนื่องจากมีข้อมูลซ้ำกัน",), "oops")
UNDO_BUTTON_EXPIRED_CARD: Final = Card(
    "oops", "ไม่สามารถกู้คืนได้", ("เกิน 10 นาทีแล้ว หรือมีคำสั่งใหม่เข้ามาแทน",), "oops")
ALREADY_DELETED_CARD: Final = Card("info", "รายการนี้ถูกลบแล้ว", ("รายการนี้ไม่อยู่ในระบบแล้ว",), "delete")
NOT_DELETED_CARD: Final = Card("info", "รายการนี้ยังไม่ถูกลบ", ("รายการยังอยู่ในระบบเหมือนเดิม",), "help")
PENDING_CANCELLED_CARD: Final = Card(
    "info", "ยกเลิกรายการที่ค้างอยู่แล้ว", ("ระบบไม่ได้บันทึกรายการนี้",), "restore")

# Group 10: a second message arrived at the same time (optimistic concurrency).
RETRY_CARD: Final = Card(
    "warn", "กรุณาส่งข้อความอีกครั้ง", ("มีข้อความอื่นเข้ามาพร้อมกัน ระบบจึงยังไม่ได้ดำเนินการ",), "oops")

# Group 4: savings goal.
NO_SAVINGS_GOAL_CARD: Final = Card(
    "info", "ยังไม่มีเป้าหมายการออม", ('กรุณาลองพิมพ์ "ตั้งเป้า 1500 ซื้อหนังสือ"',), "savings")
SAVINGS_TITLES: Final = {
    "created": "ตั้งเป้าหมายแล้ว",
    "added": "บันทึกเงินออมแล้ว",
    "view": "เป้าหมายการออม",
    "reached": "ถึงเป้าหมายแล้ว",
}

# Group 5: recent transactions.
RECENT_TITLE: Final = "รายการล่าสุด"
RECENT_EMPTY_CARD: Final = Card("info", "ยังไม่มีรายการ", ('กรุณาลองพิมพ์ "ข้าว 50"',), "ask")
BATCH_MORE_ROWS: Final = 10

# Group 7: export.
EXPORT_READY_CARD: Final = Card(
    "success", "ไฟล์ CSV พร้อมแล้ว", ("กรุณากดปุ่มดาวน์โหลด ใช้ได้ภายใน 10 นาที",), "ready")
EXPORT_NO_DATA_CARD: Final = Card("info", "ไม่มีรายการให้ส่งออก", ("ยังไม่มีรายการที่บันทึกไว้",), "ask")
EXPORT_UNAVAILABLE_CARD: Final = Card(
    "oops", "ไม่สามารถส่งออกข้อมูลได้", ("กรุณาลองใหม่ภายหลัง",), "oops")

# Group 8: feedback and problem reports.
FEEDBACK_INSTRUCTION_CARD: Final = Card(
    "info", "เสนอแนะการใช้งาน",
    ('พิมพ์ "เสนอแนะ" ตามด้วยคะแนน 1-5 และข้อความ (ถ้ามี)', 'เช่น "เสนอแนะ 4 ใช้งานง่าย"'), "help")
FEEDBACK_INVALID_RATING_CARD: Final = Card(
    "ask", "คะแนนไม่ถูกต้อง", ('คะแนนต้องเป็นตัวเลข 1 ถึง 5 เช่น "เสนอแนะ 5"',), "help")
FEEDBACK_TOO_LONG_CARD: Final = Card(
    "ask", "ข้อความยาวเกินไป", ("ข้อความต้องไม่เกิน 1,000 ตัวอักษร กรุณาย่อแล้วส่งใหม่",), "help")
PROBLEM_INSTRUCTION_CARD: Final = Card(
    "info", "แจ้งปัญหาการใช้งาน",
    ("พิมพ์ แจ้งปัญหา ตามด้วยข้อความ ระบุว่าทำอะไร คาดว่าจะเกิดอะไร และเกิดอะไรขึ้นจริง",
     "กรุณาใช้ตัวเลขสมมติ และไม่ส่งรหัสผ่านหรือข้อมูลบัญชี"), "help")
PROBLEM_TOO_LONG_CARD: Final = Card(
    "ask", "ข้อความยาวเกินไป", ("ข้อความรายงานปัญหาต้องไม่เกิน 1,000 ตัวอักษร กรุณาสรุปแล้วส่งใหม่",), "help")

# Group 9: help. The topic cards keep three lines; their altText is the full ``HELP_TOPIC_TEXT``.
HELP_CARD: Final = Card("info", "ต้องการความช่วยเหลือเรื่องใด", ("กรุณาเลือกหัวข้อจากปุ่มด้านล่าง",), "help")
HELP_TOPIC_CARD_LINES: Final[dict[str, tuple[str, ...]]] = {
    "expense": (
        'พิมพ์ชื่อรายการตามด้วยจำนวนเงิน เช่น "ชาบู 300" ระบบจัดหมวดหมู่ให้อัตโนมัติ',
        "บันทึกหลายรายการพร้อมกันได้ บรรทัดละหนึ่งรายการ",
        'แก้ไขรายการล่าสุดได้ เช่น "แก้ 60" หรือ "แก้ เมื่อวาน"',
    ),
    "income": (
        'พิมพ์ชื่อรายการตามด้วยจำนวนเงิน เช่น "เงินเดือน 25000"',
        "ระบบจัดหมวดหมู่ให้อัตโนมัติ",
    ),
    "categories": (
        "ระบบจัดหมวดหมู่จากชื่อรายการโดยอัตโนมัติ",
        "ดูยอดแต่ละหมวดหมู่ได้ที่เมนู หมวด/งบ และเปลี่ยนหมวดหมู่ด้วยปุ่มแก้ไขบนการ์ด",
        "ขณะนี้ยังไม่เปิดให้ตั้งงบประมาณรายหมวดหมู่",
    ),
    "privacy": (
        "ระบบเก็บรายการที่คุณบันทึก แยกตามบัญชี LINE",
        "อาจเก็บสถิติการใช้งาน โดยไม่เก็บชื่อหรือหมายเลขโทรศัพท์",
        'ลบข้อมูลได้ทุกเมื่อด้วยคำสั่ง "ลบข้อมูลทั้งหมด"',
    ),
    "other": (
        'ส่งความคิดเห็นด้วย "เสนอแนะ 3 สรุปไม่ขึ้น"',
        "แจ้งปัญหาด้วย แจ้งปัญหา ตามด้วยข้อความ ไม่ต้องให้คะแนน",
        "ทีมงานจะดูแลโดยเร็วที่สุด",
    ),
}
HELP_TOPIC_CARD_TITLES: Final[dict[str, str]] = {
    "expense": "บันทึกรายจ่าย",
    "income": "บันทึกรายรับ",
    "categories": "หมวดและงบ",
    "privacy": "นโยบายข้อมูลส่วนตัว",
    "other": "ปัญหาอื่นๆ",
}


def _short(text: object, limit: int) -> str:
    value = _clean(text, "")
    return value if len(value) <= limit else f"{value[: limit - 1].rstrip()}…"


def _plain_reason(reason: str | None) -> str:
    """The user-facing reason for a card body: the generic heading loses its pig emoji."""

    heading = friendly_reason(reason)
    return UNKNOWN_CARD.title if heading == UNKNOWN_HEADING else heading


def card_unknown(reason: str | None = None) -> Card:
    """Group 1: the generic "cannot read" card, or the specific reason in one line."""

    heading = friendly_reason(reason)
    if heading == UNKNOWN_HEADING:
        return UNKNOWN_CARD
    return Card("ask", UNKNOWN_REASON_TITLE, (heading,), "confused")


def card_pending_prompt(*, amount: object | None, description: str | None) -> Card:
    """Group 2: ask for the missing amount, or for income versus expense."""

    item = _short(description, 60)
    if amount is None:
        return Card("ask", "ระบุจำนวนเงิน",
                    (f"{item or 'รายการนี้'} จำนวนเงินเท่าไร", "กรุณาพิมพ์เฉพาะตัวเลข เช่น 50"), "ask")
    head = f"{item} {format_amount(amount)} บาท" if item else f"จำนวน {format_amount(amount)} บาท"
    return Card("ask", "รายรับหรือรายจ่าย", (head, "กรุณาเลือกจากปุ่มด้านล่าง"), "ask")


PENDING_CONFLICT_CARD: Final = Card(
    "ask", "ข้อมูลไม่ตรงกับรายการที่ค้างอยู่", ("กรุณาส่งเฉพาะข้อมูลที่ขาด หรือกดยกเลิกรายการนี้",), "ask")
INVALID_FOLLOWUP_CARD: Final = Card(
    "ask", "ข้อมูลยังไม่ครบ", ("กรุณาตอบเฉพาะข้อมูลที่ระบบสอบถาม หรือกดยกเลิกรายการนี้",), "ask")


def card_account_prompt(reason: str) -> Card:
    """Group 2: an unknown or ambiguous account name; the choices are the quick replies."""

    return Card("ask", "กรุณาตรวจสอบบัญชี", (_short(reason, 120),), "ask")


def card_delete_confirmation(transaction: Mapping[str, object]) -> Card:
    """Group 3: name the exact transaction awaiting a yes."""

    kind = _kind(transaction.get("type"))
    amount = abs(_decimal(transaction.get("amount", 0)))
    return Card("warn", "ลบรายการนี้หรือไม่", (
        f"{kind} {format_amount(amount)} บาท", _details(transaction, missing_date="ไม่ระบุวันที่"),
    ), "warn")


# Phase 7: the user's own Google Sheet.
SHEET_COMMANDS: Final = frozenset({"เชื่อมชีต", "เชื่อมชีท"})
SHEET_LINK_BUTTON: Final = "เชื่อม Google Sheets"
SHEET_LINK_CARD: Final = Card(
    "info", "เชื่อม Google Sheets",
    ("ระบบจะบันทึกรายการใหม่ลงในชีตของคุณโดยอัตโนมัติ", "กรุณาเชื่อมชีตในหน้าตั้งค่าของ Mini App"), "summary",
    "ทุกคนที่เปิดชีตได้จะเห็นรายการทั้งหมดในชีตนั้น")
DELETE_ALL_SHEET_FOOTNOTE: Final = "ระบบจะยกเลิกการเชื่อมชีตด้วย แต่แถวที่อยู่ใน Google Sheets จะไม่ถูกลบ กรุณาลบในชีตเอง"
# Why sending to a linked sheet stopped, by the link's last_error; shown in the Mini App.
SHEET_LINK_ERRORS: Final[dict[str, str]] = {
    "denied": "ระบบไม่มีสิทธิ์แก้ไขชีตนี้แล้ว กรุณาแชร์ชีตให้อีเมลของระบบในบทบาทผู้แก้ไข (Editor) อีกครั้ง",
    "missing": "ไม่พบชีตนี้แล้ว ชีตอาจถูกลบ กรุณากู้คืนชีต หรือยกเลิกการเชื่อมแล้วเชื่อมชีตใหม่",
    "header": 'หัวตารางในแท็บ "MooTun" ไม่ตรงกับของระบบ กรุณาเปลี่ยนชื่อแท็บนั้น แล้วระบบจะสร้างแท็บใหม่ให้',
    "write": "Google Sheets ไม่รับข้อมูลของระบบ ชีตอาจเต็ม กรุณาตรวจสอบชีต หรือเชื่อมชีตใหม่",
}

SHEET_STOPPED_BUTTON: Final = "ตรวจสอบชีต"


def card_sheet_stopped(reason: str) -> Card:
    """Said once, after another reply, when the bot can no longer write to the linked sheet."""

    return Card("warn", "ส่งรายการลงชีตไม่ได้", (
        SHEET_LINK_ERRORS[reason], "การบันทึกรายการยังใช้งานได้ตามปกติ"), "warn")


def card_delete_all_confirmation(transaction_count: int, *, sheet_linked: bool = False) -> Card:
    """Group 3: say how many transactions go, and that nothing can bring them back."""

    return Card("warn", DELETE_ALL_CARD_TITLE, (
        f"รายการ {transaction_count:,} รายการ เป้าหมายการออม ข้อเสนอแนะ รายงานปัญหา และข้อมูลที่ค้างอยู่จะถูกลบ",
        "ไม่สามารถกู้คืนได้",
    ), "warn", f"{DELETE_ALL_FOOTNOTE}\n{DELETE_ALL_SHEET_FOOTNOTE}" if sheet_linked else DELETE_ALL_FOOTNOTE)


def card_batch_error(line_number: int, line_text: str, reason: str | None) -> Card:
    """Group 10: nothing was saved; the title carries the offending line's number."""

    return Card("ask", f"บรรทัดที่ {line_number} ยังไม่ชัดเจน",
                (f'"{_short(line_text, 60)}"', _plain_reason(reason)), "confused",
                "ระบบยังไม่ได้บันทึกรายการใด กรุณาแก้ไขบรรทัดนี้แล้วส่งใหม่")


def card_feedback_success(rating: int) -> Card:
    return Card("success", "ขอบคุณสำหรับข้อเสนอแนะ", (f"ได้รับคะแนน {rating} ดาวแล้ว",), "help")


def card_problem_report_success(report_id: str) -> Card:
    return Card("success", "บันทึกรายงานปัญหาแล้ว",
                (f"รหัสอ้างอิง {format_problem_report_reference(report_id)}", "ขอบคุณที่ช่วยพัฒนาบริการ"), "help")


def card_help_topic(topic: str) -> Card:
    """Group 9: a help topic in at most three lines; the privacy topic has its own pose."""

    return Card("info", HELP_TOPIC_CARD_TITLES[topic], HELP_TOPIC_CARD_LINES[topic],
                "privacy" if topic == "privacy" else "help")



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
