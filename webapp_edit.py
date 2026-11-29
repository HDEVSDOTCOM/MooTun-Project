"""Validation for the Mini App edit form's JSON body (no database access)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from taxonomy import categories
from webapp_auth import WebAppError

MAX_BODY_BYTES = 4096
MAX_DESCRIPTION = 500
MAX_INTEGER_DIGITS = 9
EARLIEST = date(2000, 1, 1)
FIELDS = frozenset({"transaction_type", "amount_baht", "category", "description", "occurred_on"})
THAI_DIGITS = str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789")
# A JSON string only: numbers would pass through float before we ever see them.
# ASCII [0-9] only (never \d, which matches non-ASCII digits after our ๐-๙ pass).
PLAIN_AMOUNT = re.compile(r"[0-9]+(?:\.[0-9]{1,2})?")
GROUPED_AMOUNT = re.compile(r"[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]{1,2})?")
TOO_MANY_DECIMALS = re.compile(r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)\.[0-9]{3,}")
ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


@dataclass(frozen=True)
class EditFields:
    transaction_type: str
    amount_baht: str
    category: str
    description: str | None
    occurred_on: date


def _invalid(field: str, message: str) -> WebAppError:
    return WebAppError(422, "INVALID_FIELD", field, message)


def normalize_amount_baht(raw: object, *, field: str = "amount_baht") -> str:
    """Validate and normalize a baht input string without floating-point math."""

    if not isinstance(raw, str):
        raise _invalid(field, "จำนวนเงินต้องส่งเป็นข้อความตัวเลข")
    trimmed = raw.strip().translate(THAI_DIGITS)
    if not trimmed:
        raise _invalid(field, "กรุณากรอกจำนวนเงิน")
    if TOO_MANY_DECIMALS.fullmatch(trimmed) is not None:
        raise _invalid(field, "ใส่ทศนิยมได้ไม่เกิน 2 ตำแหน่ง")
    if PLAIN_AMOUNT.fullmatch(trimmed) is None and GROUPED_AMOUNT.fullmatch(trimmed) is None:
        if "," in trimmed:
            raise _invalid(field, "คั่นหลักพันด้วยลูกน้ำไม่ถูกต้อง เช่น 1,200.50")
        raise _invalid(field, "รูปแบบจำนวนเงินไม่ถูกต้อง เช่น 120 หรือ 1,200.50")
    normalized = trimmed.replace(",", "")
    integer_part = normalized.split(".", 1)[0]
    if len(integer_part) > MAX_INTEGER_DIGITS:
        raise _invalid(field, "จำนวนเงินมากเกินไป (ไม่เกิน 999,999,999.99 บาท)")
    if Decimal(normalized) <= 0:
        raise _invalid(field, "จำนวนเงินต้องมากกว่า 0 บาท")
    return normalized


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
        raise _invalid(field, "เลือกวันที่ในอนาคตไม่ได้")
    if occurred_on < EARLIEST:
        raise _invalid(field, "เลือกได้ตั้งแต่วันที่ 1 ม.ค. 2543 เป็นต้นไป")
    return occurred_on


def parse_edit_body(raw: bytes, *, today: date, current_type: str, current_category: str) -> EditFields:
    """Strictly validate one edit; raise 422 naming the first bad field and its Thai reason."""

    if len(raw) > MAX_BODY_BYTES:
        raise _invalid("body", "ข้อมูลที่ส่งมามีขนาดใหญ่เกินไป")
    try:
        body = json.loads(raw)
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise _invalid("body", "ข้อมูลที่ส่งมาไม่อยู่ในรูปแบบ JSON ที่ถูกต้อง") from None
    if not isinstance(body, dict) or set(body) != FIELDS:
        raise _invalid("body", "ข้อมูลที่ส่งมาไม่ครบหรือมีช่องที่ไม่รู้จัก")

    kind = body["transaction_type"]
    if kind not in ("expense", "income"):
        raise _invalid("transaction_type", "กรุณาเลือกประเภทรายการเป็นรายจ่ายหรือรายรับ")

    amount = normalize_amount_baht(body["amount_baht"])

    category = body["category"]
    if not isinstance(category, str):
        raise _invalid("category", "กรุณาเลือกหมวดหมู่ให้ถูกต้อง")
    category = category.strip()
    if not category:
        raise _invalid("category", "กรุณาเลือกหมวดหมู่")
    # The row's own category stays valid for its own type, so legacy rows save unchanged.
    if category not in categories(kind) and (kind, category) != (current_type, current_category.strip()):
        raise _invalid("category", "หมวดหมู่ไม่ตรงกับประเภทรายการที่เลือก")

    description = body["description"]
    if description is not None:
        if not isinstance(description, str):
            raise _invalid("description", "รายละเอียดต้องเป็นข้อความ")
        description = description.strip()
        if len(description) > MAX_DESCRIPTION:
            raise _invalid("description", f"รายละเอียดต้องไม่เกิน {MAX_DESCRIPTION} ตัวอักษร")
        description = description or None

    occurred_on = parse_occurred_on(body["occurred_on"], today=today)

    return EditFields(kind, amount, category, description, occurred_on)
