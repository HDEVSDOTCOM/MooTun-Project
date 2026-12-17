"""Validation for the Mini App edit form's JSON body (no database access)."""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date, time
from decimal import Decimal

import sheets_api
from account_rules import ACCOUNT_OMITTED, TRANSFER_CATEGORY, AccountSelection
from taxonomy import categories, hideable_categories
from webapp_auth import WebAppError

MAX_BODY_BYTES = 4096
MAX_DESCRIPTION = 500
MAX_SAVINGS_TITLE = 200
MAX_FEEDBACK_COMMENT = 1000
MAX_SHEET_URL = 500
MAX_SHEET_NICKNAME = 40
MAX_INTEGER_DIGITS = 9
MAX_ACTION_VERSION = 2_147_483_647
EARLIEST = date(2000, 1, 1)
EMPTY_FIELDS: frozenset[str] = frozenset()
FIELDS = frozenset({"transaction_type", "amount_baht", "category", "description", "occurred_on", "occurred_time"})
ADD_TRANSACTION_FIELDS = frozenset({"request_id", *FIELDS})
TRANSACTION_ACCOUNT_FIELDS = frozenset({"account_id", "to_account_id"})
ACCOUNT_FIELDS = frozenset({"name", "kind", "icon", "hue", "opening_balance_baht"})
CATEGORY_FIELDS = frozenset({"name", "icon", "hue", "keywords"})
CREATE_CATEGORY_FIELDS = frozenset({"request_id", "transaction_type", *CATEGORY_FIELDS})
SAVINGS_GOAL_FIELDS = frozenset({"title", "target_baht", "deadline"})
SAVINGS_PROGRESS_FIELDS = frozenset({"request_id", "amount_baht"})
MAX_REPLACED_REQUESTS = 20
FEEDBACK_FIELDS = frozenset({"request_id", "rating", "comment"})
CATEGORY_VISIBILITY_FIELDS = frozenset({"expense_hidden", "income_hidden"})
ONBOARDING_FIELDS = frozenset({"request_id", "source"})
# "Where did you hear about MooTun"; must match SOURCES in frontend/src/routes/Start.tsx.
ONBOARDING_SOURCES = (
    "friend", "school", "tiktok", "instagram", "facebook", "youtube", "line_search", "other",
)
DELETE_ALL_ACTION_FIELDS = frozenset({"action_id", "version"})
THAI_DIGITS = str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789")
# A JSON string only: numbers would pass through float before we ever see them.
# ASCII [0-9] only (never \d, which matches non-ASCII digits after our ๐-๙ pass).
PLAIN_AMOUNT = re.compile(r"[0-9]+(?:\.[0-9]{1,2})?")
GROUPED_AMOUNT = re.compile(r"[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]{1,2})?")
TOO_MANY_DECIMALS = re.compile(r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)\.[0-9]{3,}")
ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
ISO_TIME = re.compile(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]")
HEX32 = re.compile(r"[0-9a-f]{32}")
REQUEST_ID = HEX32
# PostgreSQL text cannot hold NUL, and a lone UTF-16 surrogate (JSON "\ud800") cannot be encoded
# as UTF-8: both pass SQLite tests but make the production driver raise -> HTTP 500. Refuse them here.
UNSAFE_TEXT = re.compile(r"[\x00\ud800-\udfff]")


@dataclass(frozen=True)
class EditFields:
    transaction_type: str
    amount_baht: str
    category: str
    description: str | None
    occurred_on: date
    occurred_time: time | None
    account_id: AccountSelection = ACCOUNT_OMITTED
    to_account_id: AccountSelection = ACCOUNT_OMITTED


@dataclass(frozen=True)
class AddTransactionFields:
    request_id: str
    transaction_type: str
    amount_baht: str
    category: str
    description: str | None
    occurred_on: date
    occurred_time: time | None
    account_id: AccountSelection = ACCOUNT_OMITTED
    to_account_id: AccountSelection = ACCOUNT_OMITTED


@dataclass(frozen=True)
class SavingsGoalFields:
    title: str
    target_baht: str
    deadline: date | None


@dataclass(frozen=True)
class SavingsProgressFields:
    request_id: str
    amount_baht: str
    # Earlier tries of this entry whose answer never came, newest first.
    replaces: tuple[str, ...] = ()


@dataclass(frozen=True)
class FeedbackFields:
    request_id: str
    rating: int
    comment: str | None


@dataclass(frozen=True)
class DeleteAllActionFields:
    action_id: str
    version: int


def _invalid(field: str, message: str) -> WebAppError:
    return WebAppError(422, "INVALID_FIELD", field, message)


def normalize_amount_baht(raw: object, *, field: str = "amount_baht", signed: bool = False) -> str:
    """Validate and normalize a baht input string without floating-point math."""

    if not isinstance(raw, str):
        raise _invalid(field, "จำนวนเงินต้องส่งเป็นข้อความตัวเลข")
    trimmed = raw.strip().translate(THAI_DIGITS)
    negative = signed and trimmed.startswith(("-", "−"))
    if negative:
        trimmed = trimmed[1:]
    if not trimmed:
        raise _invalid(field, "กรุณากรอกจำนวนเงิน")
    if TOO_MANY_DECIMALS.fullmatch(trimmed) is not None:
        raise _invalid(field, "กรุณาระบุทศนิยมไม่เกิน 2 ตำแหน่ง")
    if PLAIN_AMOUNT.fullmatch(trimmed) is None and GROUPED_AMOUNT.fullmatch(trimmed) is None:
        if "," in trimmed:
            raise _invalid(field, "คั่นหลักพันด้วยลูกน้ำไม่ถูกต้อง เช่น 1,200.50")
        raise _invalid(field, "รูปแบบจำนวนเงินไม่ถูกต้อง เช่น 120 หรือ 1,200.50")
    normalized = trimmed.replace(",", "")
    integer_part = normalized.split(".", 1)[0]
    if len(integer_part) > MAX_INTEGER_DIGITS:
        raise _invalid(field, "จำนวนเงินมากเกินไป (ไม่เกิน 999,999,999.99 บาท)")
    if not signed and Decimal(normalized) <= 0:
        raise _invalid(field, "จำนวนเงินต้องมากกว่า 0 บาท")
    return f"-{normalized}" if negative else normalized


def parse_occurred_on(raw: object, *, today: date, field: str = "occurred_on") -> date:
    """Validate an ISO transaction date within [2000-01-01, today]."""

    if not isinstance(raw, str):
        raise _invalid(field, "กรุณาเลือกวันที่ให้ถูกต้อง")
    if not raw.strip():
        raise _invalid(field, "กรุณาเลือกวันที่")
    if ISO_DATE.fullmatch(raw) is None:
        raise _invalid(field, "รูปแบบวันที่ไม่ถูกต้อง")
    try:
        occurred_on = date.fromisoformat(raw)
    except ValueError:
        raise _invalid(field, "วันที่ไม่มีอยู่จริงในปฏิทิน") from None
    if occurred_on > today:
        raise _invalid(field, "ไม่สามารถเลือกวันที่ในอนาคตได้")
    if occurred_on < EARLIEST:
        raise _invalid(field, "เลือกได้ตั้งแต่วันที่ 1 ม.ค. 2543 เป็นต้นไป")
    return occurred_on


def parse_occurred_time(raw: object) -> time | None:
    if raw is None:
        return None
    if not isinstance(raw, str) or ISO_TIME.fullmatch(raw) is None:
        raise _invalid("occurred_time", "เวลาไม่ถูกต้อง ใช้รูปแบบ 24 ชั่วโมง HH:MM เช่น 14:30")
    return time.fromisoformat(raw)


def _parse_json_object(
    raw: bytes, expected_fields: frozenset[str], *, optional_fields: frozenset[str] = frozenset(),
) -> dict[str, object]:
    if len(raw) > MAX_BODY_BYTES:
        raise _invalid("body", "ข้อมูลที่ส่งมามีขนาดใหญ่เกินไป")
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise _invalid("body", "ข้อมูลที่ส่งมาไม่อยู่ในรูปแบบ JSON ที่ถูกต้อง") from None
    if not isinstance(body, dict) or not expected_fields <= body.keys() <= expected_fields | optional_fields:
        raise _invalid("body", "ข้อมูลที่ส่งมาไม่ครบหรือมีช่องที่ไม่รู้จัก")
    return body


def parse_request_id(raw: object, *, field: str = "request_id") -> str:
    if not isinstance(raw, str) or REQUEST_ID.fullmatch(raw) is None:
        raise _invalid(field, "รหัสคำขอไม่ถูกต้อง กรุณาลองใหม่อีกครั้ง")
    return raw


def parse_create_category_body(raw: bytes) -> tuple[str, dict[str, object]]:
    body = _parse_json_object(raw, CREATE_CATEGORY_FIELDS)
    return parse_request_id(body.pop("request_id")), body


def parse_update_category_body(raw: bytes) -> dict[str, object]:
    return _parse_json_object(raw, CATEGORY_FIELDS)


def parse_delete_category_body(raw: bytes) -> None:
    if not raw.strip():
        raise _invalid("confirm", "กรุณายืนยันการลบหมวดหมู่")
    body = _parse_json_object(raw, frozenset(), optional_fields=frozenset({"confirm"}))
    if body.get("confirm") is not True:
        raise _invalid("confirm", "กรุณายืนยันการลบหมวดหมู่")


def parse_category_visibility_body(raw: bytes) -> dict[str, list[str]]:
    """Default categories to hide, by type; the fallback of each type always stays."""

    body = _parse_json_object(raw, CATEGORY_VISIBILITY_FIELDS)
    hidden = {}
    for kind, field in (("expense", "expense_hidden"), ("income", "income_hidden")):
        names = body[field]
        if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
            raise _invalid(field, "กรุณาระบุหมวดหมู่ที่ต้องการซ่อนเป็นรายการชื่อ")
        if categories(kind)[-1] in names:
            raise _invalid(field, f"ไม่สามารถซ่อนหมวดหมู่ {categories(kind)[-1]} ได้")
        if not set(names) <= set(hideable_categories(kind)):
            raise _invalid(field, "สามารถซ่อนได้เฉพาะหมวดหมู่ตั้งต้นของประเภทนี้")
        if len(set(names)) != len(names):
            raise _invalid(field, "มีหมวดหมู่ซ้ำกันในรายการที่ต้องการซ่อน")
        hidden[kind] = names
    return hidden


def parse_onboarding_body(raw: bytes) -> tuple[str, str | None]:
    body = _parse_json_object(raw, ONBOARDING_FIELDS)
    request_id = parse_request_id(body["request_id"])
    source = body["source"]
    if source is not None and (not isinstance(source, str) or source not in ONBOARDING_SOURCES):
        raise _invalid("source", "กรุณาเลือกช่องทางที่มีในรายการ")
    return request_id, source


def parse_account_body(raw: bytes, *, creating: bool) -> tuple[str | None, dict[str, object]]:
    expected = ACCOUNT_FIELDS | {"request_id"} if creating else ACCOUNT_FIELDS
    body = _parse_json_object(raw, expected, optional_fields=frozenset() if creating else frozenset({"archived"}))
    request_id = parse_request_id(body.pop("request_id")) if creating else None
    if "archived" in body and type(body["archived"]) is not bool:
        raise _invalid("archived", "กรุณาระบุสถานะบัญชีให้ถูกต้อง")
    amount = normalize_amount_baht(body.pop("opening_balance_baht"), field="opening_balance_baht", signed=True)
    body["opening_balance_satang"] = int(Decimal(amount).scaleb(2))
    return request_id, body


def parse_delete_account_body(raw: bytes) -> None:
    body = _parse_json_object(raw, EMPTY_FIELDS, optional_fields=frozenset({"confirm"})) if raw.strip() else {}
    if body.get("confirm") is not True:
        raise _invalid("confirm", "กรุณายืนยันการลบบัญชี")


def _account_id(body: dict[str, object], field: str) -> AccountSelection:
    value = body.get(field, ACCOUNT_OMITTED)
    if value is None or value is ACCOUNT_OMITTED:
        return value
    if type(value) is not int or not 0 < value <= MAX_ACTION_VERSION:
        raise _invalid(field, "กรุณาเลือกบัญชีให้ถูกต้อง")
    return value


def reject_unsafe_text(value: str, *, field: str, label: str) -> None:
    """422 for text PostgreSQL cannot store (NUL, lone surrogates) instead of a 500 from the driver."""

    if UNSAFE_TEXT.search(value) is not None:
        raise _invalid(field, f"{label}มีอักขระพิเศษที่ระบบไม่สามารถบันทึกได้ กรุณาลบอักขระนั้นแล้วลองอีกครั้ง")


def _parse_description(raw: object) -> str | None:
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise _invalid("description", "รายละเอียดต้องเป็นข้อความ")
    reject_unsafe_text(raw, field="description", label="รายละเอียด")
    description = raw.strip()
    if len(description) > MAX_DESCRIPTION:
        raise _invalid("description", f"รายละเอียดต้องไม่เกิน {MAX_DESCRIPTION} ตัวอักษร")
    return description or None


def parse_deadline(raw: object, *, field: str = "deadline") -> date | None:
    """Validate an optional ISO deadline date >= 2000-01-01."""

    if raw is None:
        return None
    if not isinstance(raw, str):
        raise _invalid(field, "กรุณาเลือกวันครบกำหนดให้ถูกต้อง")
    if not raw.strip():
        raise _invalid(field, "กรุณาเลือกวันครบกำหนดให้ถูกต้อง")
    if ISO_DATE.fullmatch(raw) is None:
        raise _invalid(field, "รูปแบบวันครบกำหนดไม่ถูกต้อง")
    try:
        deadline = date.fromisoformat(raw)
    except ValueError:
        raise _invalid(field, "วันครบกำหนดไม่มีอยู่จริงในปฏิทิน") from None
    if deadline < EARLIEST:
        raise _invalid(field, "เลือกวันครบกำหนดได้ตั้งแต่วันที่ 1 ม.ค. 2543 เป็นต้นไป")
    return deadline


def validate_transaction_category(
    kind: str, category: str, *, custom_categories: Mapping[str, Collection[str]] | None = None,
) -> None:
    if kind == "transfer" and category == TRANSFER_CATEGORY:
        return
    if category not in categories(kind) and (
        custom_categories is None or category not in custom_categories.get(kind, ())
    ):
        raise _invalid("category", "หมวดหมู่ไม่ตรงกับประเภทรายการที่เลือก")


def parse_edit_body(
    raw: bytes, *, today: date, current_type: str, current_category: str,
    custom_categories: Mapping[str, Collection[str]] | None = None,
) -> EditFields:
    """Strictly validate one edit; raise 422 naming the first bad field and its Thai reason."""

    body = _parse_json_object(raw, FIELDS, optional_fields=TRANSACTION_ACCOUNT_FIELDS)

    kind = body["transaction_type"]
    if kind not in ("expense", "income", "transfer"):
        raise _invalid("transaction_type", "กรุณาเลือกประเภทรายการเป็นรายจ่าย รายรับ หรือโอน")

    amount = normalize_amount_baht(body["amount_baht"])

    category = TRANSFER_CATEGORY if kind == "transfer" else body["category"]
    if not isinstance(category, str):
        raise _invalid("category", "กรุณาเลือกหมวดหมู่ให้ถูกต้อง")
    category = category.strip()
    if not category:
        raise _invalid("category", "กรุณาเลือกหมวดหมู่")
    # The row's own category stays valid for its own type, so legacy rows save unchanged.
    if (kind, category) != (current_type, current_category.strip()):
        validate_transaction_category(kind, category, custom_categories=custom_categories)

    description = _parse_description(body["description"])
    occurred_on = parse_occurred_on(body["occurred_on"], today=today)
    occurred_time = parse_occurred_time(body["occurred_time"])

    return EditFields(kind, amount, category, description, occurred_on, occurred_time,
                      _account_id(body, "account_id"), _account_id(body, "to_account_id"))


def parse_add_transaction_body(raw: bytes, *, today: date) -> AddTransactionFields:
    """Strictly validate a new transaction body before claiming request_id."""

    body = _parse_json_object(raw, ADD_TRANSACTION_FIELDS, optional_fields=TRANSACTION_ACCOUNT_FIELDS)
    request_id = parse_request_id(body["request_id"])

    kind = body["transaction_type"]
    if kind not in ("expense", "income", "transfer"):
        raise _invalid("transaction_type", "กรุณาเลือกประเภทรายการเป็นรายจ่าย รายรับ หรือโอน")

    amount = normalize_amount_baht(body["amount_baht"])

    category = TRANSFER_CATEGORY if kind == "transfer" else body["category"]
    if not isinstance(category, str):
        raise _invalid("category", "กรุณาเลือกหมวดหมู่ให้ถูกต้อง")
    category = category.strip()
    if not category:
        raise _invalid("category", "กรุณาเลือกหมวดหมู่")
    # Membership is checked in the write transaction under the category lock.
    description = _parse_description(body["description"])
    occurred_on = parse_occurred_on(body["occurred_on"], today=today)
    occurred_time = parse_occurred_time(body["occurred_time"])
    destination = _account_id(body, "to_account_id")
    if kind == "transfer" and destination is ACCOUNT_OMITTED:
        raise _invalid("to_account_id", "กรุณาเลือกบัญชีปลายทาง")

    return AddTransactionFields(request_id, kind, amount, category, description, occurred_on, occurred_time,
                                _account_id(body, "account_id"), destination)


def parse_savings_goal_body(raw: bytes) -> SavingsGoalFields:
    """Strictly validate a savings goal creation/update body."""

    body = _parse_json_object(raw, SAVINGS_GOAL_FIELDS)

    title = body["title"]
    if not isinstance(title, str):
        raise _invalid("title", "ชื่อเป้าหมายต้องเป็นข้อความ")
    reject_unsafe_text(title, field="title", label="ชื่อเป้าหมาย")
    title = title.strip()
    if not title:
        raise _invalid("title", "กรุณากรอกชื่อเป้าหมายการออม")
    if len(title) > MAX_SAVINGS_TITLE:
        raise _invalid("title", f"ชื่อเป้าหมายต้องไม่เกิน {MAX_SAVINGS_TITLE} ตัวอักษร")

    target_baht = normalize_amount_baht(body["target_baht"], field="target_baht")
    deadline = parse_deadline(body["deadline"])

    return SavingsGoalFields(title, target_baht, deadline)


def parse_savings_progress_body(raw: bytes) -> SavingsProgressFields:
    """Strictly validate a savings progress increment body."""

    body = _parse_json_object(raw, SAVINGS_PROGRESS_FIELDS, optional_fields=frozenset({"replaces"}))
    request_id = parse_request_id(body["request_id"])
    amount_baht = normalize_amount_baht(body["amount_baht"])
    raw_replaces = body.get("replaces", [])
    if not isinstance(raw_replaces, list) or len(raw_replaces) > MAX_REPLACED_REQUESTS:
        raise _invalid("replaces", "รหัสคำขอไม่ถูกต้อง กรุณาลองใหม่อีกครั้ง")
    replaces = tuple(parse_request_id(item, field="replaces") for item in raw_replaces)
    if len({request_id, *replaces}) != len(replaces) + 1:
        raise _invalid("replaces", "รหัสคำขอไม่ถูกต้อง กรุณาลองใหม่อีกครั้ง")

    return SavingsProgressFields(request_id, amount_baht, replaces)


def parse_ai_consent_body(raw: bytes) -> bool:
    consented = _parse_json_object(raw, frozenset({"consented"}))["consented"]
    if not isinstance(consented, bool):
        raise _invalid("consented", "กรุณาเลือกเปิดหรือปิดการให้ AI ช่วยอ่านข้อความ")
    return consented


def parse_empty_body(raw: bytes) -> None:
    """Require an exact empty JSON object ``{}``."""

    _parse_json_object(raw, EMPTY_FIELDS)


def parse_feedback_body(raw: bytes) -> FeedbackFields:
    """Strictly validate a user feedback submission body."""

    body = _parse_json_object(raw, FEEDBACK_FIELDS)
    request_id = parse_request_id(body["request_id"])

    rating = body["rating"]
    if type(rating) is not int or not 1 <= rating <= 5:
        raise _invalid("rating", "กรุณาเลือกคะแนนระหว่าง 1 ถึง 5 ดาว")

    comment_raw = body["comment"]
    if comment_raw is None:
        comment = None
    elif isinstance(comment_raw, str):
        reject_unsafe_text(comment_raw, field="comment", label="ข้อเสนอแนะ")
        stripped = comment_raw.strip()
        if len(stripped) > MAX_FEEDBACK_COMMENT:
            raise _invalid("comment", f"ข้อเสนอแนะต้องไม่เกิน {MAX_FEEDBACK_COMMENT} ตัวอักษร")
        comment = stripped or None
    else:
        raise _invalid("comment", "ข้อเสนอแนะต้องเป็นข้อความ")

    return FeedbackFields(request_id, rating, comment)


def parse_delete_all_action_body(raw: bytes) -> DeleteAllActionFields:
    """Strictly validate a delete-all confirm/cancel body."""

    body = _parse_json_object(raw, DELETE_ALL_ACTION_FIELDS)

    action_id = body["action_id"]
    if not isinstance(action_id, str) or HEX32.fullmatch(action_id) is None:
        raise _invalid("action_id", "รหัสยืนยันการลบไม่ถูกต้อง")

    version = body["version"]
    if type(version) is not int or not 1 <= version <= MAX_ACTION_VERSION:
        raise _invalid("version", "เวอร์ชันคำสั่งยืนยันไม่ถูกต้อง")

    return DeleteAllActionFields(action_id, version)


def parse_sheet_link_body(raw: bytes) -> tuple[str, str]:
    """The request id and the spreadsheet ID inside the pasted link."""

    body = _parse_json_object(raw, frozenset({"request_id", "sheet_url"}))
    request_id = parse_request_id(body["request_id"])
    url = body["sheet_url"]
    identifier = sheets_api.spreadsheet_id(url) if isinstance(url, str) and len(url) <= MAX_SHEET_URL else None
    if identifier is None:
        raise _invalid("sheet_url", "กรุณาวางลิงก์ Google Sheets ที่ขึ้นต้นด้วย https://docs.google.com/spreadsheets/d/")
    return request_id, identifier


def parse_sheet_request_body(raw: bytes) -> str:
    return parse_request_id(_parse_json_object(raw, frozenset({"request_id"}))["request_id"])


def parse_sheet_nickname_body(raw: bytes) -> str | None:
    """``null`` turns the nickname off."""

    nickname = _parse_json_object(raw, frozenset({"nickname"}))["nickname"]
    if nickname is None:
        return None
    if not isinstance(nickname, str):
        raise _invalid("nickname", "กรุณากรอกชื่อเล่นเป็นข้อความ")
    reject_unsafe_text(nickname, field="nickname", label="ชื่อเล่น")
    nickname = " ".join(nickname.split())
    if not 1 <= len(nickname) <= MAX_SHEET_NICKNAME:
        raise _invalid("nickname", f"กรุณากรอกชื่อเล่น 1-{MAX_SHEET_NICKNAME} ตัวอักษร")
    return nickname


def parse_unlink_sheet_body(raw: bytes) -> None:
    body = _parse_json_object(raw or b"{}", frozenset(), optional_fields=frozenset({"confirm"}))
    if body.get("confirm") is not True:
        raise _invalid("confirm", "กรุณายืนยันการยกเลิกเชื่อมชีต")
