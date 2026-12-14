from datetime import date, datetime, timezone

import pytest

from insights import advice, greeting, savings_pace
from repository import CategoryComparison, DailyTotal, RecordingStreak

TODAY = date(2026, 12, 7)
EMPTY = RecordingStreak(0, None)


@pytest.mark.parametrize(("utc_hour", "line"), [
    (22, "อรุณสวัสดิ์"), (5, "สวัสดีตอนบ่าย"), (10, "สวัสดีตอนเย็น"),
    (14, "สวัสดีตอนค่ำ"), (17, "สวัสดีตอนค่ำ"),
])
def test_greeting_uses_bangkok_time(utc_hour, line):
    assert greeting(datetime(2026, 12, 6, utc_hour, tzinfo=timezone.utc)) == line


@pytest.mark.parametrize("days", [3, 7, 30])
def test_milestone_at_exact_streak_length(days):
    assert advice(TODAY, (), RecordingStreak(days, TODAY)) == (f"บันทึกต่อเนื่องครบ {days} วันแล้ว",)
    assert advice(TODAY, (), RecordingStreak(days + 1, TODAY)) == ()


def test_recording_gap_needs_a_known_entry_and_at_least_two_days():
    assert advice(TODAY, (), EMPTY) == ()
    assert advice(TODAY, (), RecordingStreak(1, TODAY.replace(day=6))) == ()
    assert advice(TODAY, (), RecordingStreak(0, TODAY.replace(day=5))) == (
        "บันทึกล่าสุดเมื่อ 2 วันก่อน สามารถบันทึกต่อได้",
    )


@pytest.mark.parametrize(("earlier", "expected"), [
    (0, ()), (905, ()), (904, ("ค่าอาหาร เพิ่มขึ้น 0.01 บาท เมื่อเทียบกับช่วงเดียวกันของเดือนก่อน",)),
    (906, ("ค่าอาหาร ลดลง 0.01 บาท เมื่อเทียบกับช่วงเดียวกันของเดือนก่อน",)),
])
def test_category_advice_requires_data_from_both_periods(earlier, expected):
    assert advice(TODAY, (), EMPTY, top_category=CategoryComparison("อาหาร", 905, earlier)) == expected


@pytest.mark.parametrize("length", [28, 29, 30, 31])
def test_projection_is_labelled_and_uses_actual_month_length(length):
    year, month = {28: (2026, 2), 29: (2024, 2), 30: (2026, 4), 31: (2026, 12)}[length]
    days = tuple(DailyTotal(date(year, month, day), expense_satang=700 if day <= 3 else 0)
                 for day in range(1, length + 1))
    assert advice(date(year, month, 7), days, EMPTY) == (
        f"หากใช้จ่ายในอัตรานี้ รายจ่ายเดือนนี้จะประมาณ {3 * length} บาท",
    )
    assert advice(date(year, month, 6), days, EMPTY) == ()
    assert advice(date(year, month, length), days, EMPTY) == ()
    assert advice(date(year, month, 7), (DailyTotal(days[0].day), *days[1:]), EMPTY) == ()


def test_savings_pace_needs_a_deadline_and_remaining_amount_and_rounds_up():
    april = date(2027, 4, 1)
    assert savings_pace(401, april, TODAY) == "ควรออมเดือนละ 1.01 บาท เพื่อให้ถึงเป้าหมายทันกำหนด"
    assert savings_pace(401, date(2027, 1, 1), TODAY) == "ควรออมอีก 4.01 บาท ก่อนถึงกำหนด"
    assert savings_pace(401, TODAY, TODAY) == "ควรออมอีก 4.01 บาท ก่อนถึงกำหนด"
    assert savings_pace(401, TODAY.replace(day=6), TODAY) == "เกินกำหนดแล้ว ยังขาดอีก 4.01 บาท"
    assert savings_pace(0, april, TODAY) is None
    assert savings_pace(401, None, TODAY) is None
    assert advice(TODAY, (), EMPTY, remaining_satang=401, deadline=april) == (
        "ควรออมเดือนละ 1.01 บาท เพื่อให้ถึงเป้าหมายทันกำหนด",
    )


def test_advice_limits_output_to_two_items():
    assert advice(
        TODAY, (), RecordingStreak(3, TODAY),
        top_category=CategoryComparison("อาหาร", 200, 100), remaining_satang=400, deadline=date(2027, 4, 1),
    ) == ("บันทึกต่อเนื่องครบ 3 วันแล้ว", "ค่าอาหาร เพิ่มขึ้น 1 บาท เมื่อเทียบกับช่วงเดียวกันของเดือนก่อน")
