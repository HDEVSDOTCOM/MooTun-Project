"""Deterministic Bangkok-time greetings and insights shared by both interfaces."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING

from messages import BANGKOK, format_amount

if TYPE_CHECKING:
    from collections.abc import Sequence

    from repository import CategoryComparison, DailyTotal, RecordingStreak


def greeting(moment: datetime) -> str:
    aware = moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)
    hour = aware.astimezone(BANGKOK).hour
    if 5 <= hour < 12:
        return "อรุณสวัสดิ์"
    if 12 <= hour < 17:
        return "สวัสดีตอนบ่าย"
    if 17 <= hour < 21:
        return "สวัสดีตอนเย็น"
    return "สวัสดีตอนค่ำ"


def _baht(satang: int) -> str:
    return f"{format_amount(Decimal(satang) / 100)} บาท"


def savings_pace(remaining_satang: int, deadline: date | None, today: date) -> str | None:
    """Match the Mini App pace plan and round required contributions up to a satang."""

    if deadline is None or remaining_satang <= 0:
        return None
    if deadline < today:
        return f"เกินกำหนดแล้ว ยังขาดอีก {_baht(remaining_satang)}"
    months = (deadline.year - today.year) * 12 + deadline.month - today.month
    if months <= 1:
        return f"ควรออมอีก {_baht(remaining_satang)} ก่อนถึงกำหนด"
    per_month = (remaining_satang + months - 1) // months
    return f"ควรออมเดือนละ {_baht(per_month)} เพื่อให้ถึงเป้าหมายทันกำหนด"


def _month_projection(daily: Sequence[DailyTotal], today: date) -> str | None:
    elapsed = [day.expense_satang for day in daily if day.day <= today and day.expense_satang > 0]
    if len(elapsed) < 3 or not 7 <= today.day < len(daily):
        return None
    projected = (sum(elapsed) * len(daily) + today.day // 2) // today.day
    return f"หากใช้จ่ายในอัตรานี้ รายจ่ายเดือนนี้จะประมาณ {_baht(projected)}"


def advice(
    today: date,
    daily: Sequence[DailyTotal],
    streak: RecordingStreak,
    *,
    top_category: CategoryComparison | None = None,
    remaining_satang: int = 0,
    deadline: date | None = None,
) -> tuple[str, ...]:
    """Prefer recording feedback and observed changes, then goal pace and estimates."""

    lines = []
    if streak.days in (3, 7, 30):
        lines.append(f"บันทึกต่อเนื่องครบ {streak.days} วันแล้ว")
    elif streak.last_recorded_on is not None:
        gap = (today - streak.last_recorded_on).days
        if gap >= 2:
            lines.append(f"บันทึกล่าสุดเมื่อ {gap:,} วันก่อน สามารถบันทึกต่อได้")

    if top_category is not None and top_category.previous_satang > 0:
        delta = top_category.current_satang - top_category.previous_satang
        if delta:
            direction = "เพิ่มขึ้น" if delta > 0 else "ลดลง"
            lines.append(f"ค่า{top_category.category} {direction} {_baht(abs(delta))} เมื่อเทียบกับช่วงเดียวกันของเดือนก่อน")

    if pace := savings_pace(remaining_satang, deadline, today):
        lines.append(pace)
    if estimate := _month_projection(daily, today):
        lines.append(estimate)
    return tuple(lines[:2])
