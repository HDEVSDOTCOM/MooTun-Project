from datetime import date, datetime, time, timezone

from messages import (
    format_amount,
    format_buddhist_date,
    format_card_datetime,
    format_delete_all_confirmation_prompt,
    format_delete_all_success,
    format_delete_confirmation_prompt,
    format_edit_confirmation,
    format_help_message,
    format_monthly_summary,
    format_recent_transactions,
    format_savings_goal,
    format_transaction_confirmation,
    format_unknown_message,
    friendly_reason,
    limit_line_text,
)


def test_format_amount_is_bare_for_whole_baht_and_two_digits_for_satang() -> None:
    assert format_amount(1250) == "1,250"
    assert format_amount("1250.50") == "1,250.50"
    assert format_amount("0.05") == "0.05"
    assert format_amount(None) == "0"


def test_confirmation_contains_clean_transaction_fields() -> None:
    message = format_transaction_confirmation(
        {
            "type": "expense",
            "amount": "80.00",
            "category": "อาหาร",
            "date": date(2026, 9, 14),
            "note": "ข้าวกลางวัน\nโรงอาหาร",
        }
    )

    assert "บันทึกรายการแล้ว รายจ่าย 80 บาท" in message
    assert "ข้าวกลางวัน โรงอาหาร · อาหาร · 14 ก.ย. 69" in message


def test_edit_confirmation_contains_clean_transaction_fields() -> None:
    message = format_edit_confirmation(
        {
            "type": "income",
            "amount": "20000",
            "category": "เงินเดือน",
            "date": date(2026, 9, 14),
            "note": "ไม่ระบุรายการ",
        }
    )

    assert "แก้ไขรายการแล้ว ปัจจุบันเป็นรายรับ 20,000 บาท" in message
    assert "เงินเดือน" in message
    assert "14 ก.ย. 69" in message
    assert "ไม่ระบุรายการ" not in message


def test_delete_confirmation_prompt_identifies_exact_target() -> None:
    message = format_delete_confirmation_prompt(
        {
            "type": "expense",
            "amount": "60",
            "category": "อาหาร",
            "date": date(2026, 9, 21),
            "note": "ข้าว",
        }
    )

    assert "รายจ่าย 60 บาท" in message
    assert "ข้าว · อาหาร · 21 ก.ย. 69" in message
    assert 'พิมพ์ "ยืนยัน"' in message


def test_delete_all_prompt_states_scope_and_irreversibility() -> None:
    message = format_delete_all_confirmation_prompt(3)

    assert "ลบข้อมูลทั้งหมด" in message
    assert "รายการ 3 รายการ" in message
    assert "เป้าหมายการออม" in message
    assert "และไม่สามารถกู้คืนได้" in message
    assert "ระบบยังเก็บบันทึกการทำงานบางส่วนไว้ เพื่อป้องกันข้อผิดพลาด" in message
    assert "ชั่วคราว" not in message
    assert "ยืนยัน" in message
    assert "ยกเลิก" in message


def test_delete_all_success_does_not_offer_undo() -> None:
    message = format_delete_all_success()
    assert "ลบข้อมูลทั้งหมดแล้ว" in message
    assert "เลิกทำ" not in message


def test_recent_transactions_handles_empty_and_mixed_items() -> None:
    assert "ยังไม่มีรายการ" in format_recent_transactions([])

    message = format_recent_transactions(
        [
            {
                "type": "income",
                "amount": 500,
                "category": "ค่าขนม",
                "date": date(2026, 9, 14),
            },
            {
                "type": "expense",
                "amount": 42.5,
                "category": "เดินทาง",
                "date": date(2026, 9, 13),
            },
        ]
    )
    assert "+500 บาท" in message
    assert "−42.50 บาท" in message
    assert "14 ก.ย. 69" in message
    assert "13 ก.ย. 69" in message


def test_monthly_summary_calculates_balance_and_optional_categories() -> None:
    message = format_monthly_summary(
        {
            "month": "เดือนกันยายน 2569",
            "income": 3000,
            "expense": 1250,
            "transaction_count": 12,
            "top_categories": [{"category": "อาหาร", "amount": 900}],
        }
    )
    assert "รายรับ 3,000 บาท" in message
    assert "รายจ่าย 1,250 บาท" in message
    assert "\nสุทธิ 1,750 บาท\n" in message
    assert "คงเหลือ" not in message
    assert "บันทึกแล้ว 12 รายการ" in message
    assert "อาหาร 900 บาท" in message


def test_savings_progress_is_bounded_and_handles_zero_target() -> None:
    complete = format_savings_goal(
        {"name": "ซื้อหนังสือ", "target": 1000, "saved": 1200}
    )
    assert "100%" in complete
    assert "ออมถึงเป้าหมายแล้ว" in complete

    zero_target = format_savings_goal({"name": "ยังไม่กำหนด", "target": 0, "saved": 0})
    assert "(0%)" in zero_target


def test_savings_percentage_keeps_only_meaningful_decimals() -> None:
    half = format_savings_goal({"name": "ซื้อหนังสือ", "target": 200, "saved": 101.5})
    assert "ออมแล้ว 101.50 จาก 200 บาท (50.75%)" in half
    tenth = format_savings_goal({"name": "ซื้อหนังสือ", "target": 200, "saved": 101})
    assert "(50.5%)" in tenth


def test_help_unknown_and_long_messages_are_safe() -> None:
    assert "ช่วยเหลือ" in format_unknown_message()
    assert "กรุณาระบุจำนวนเงิน" in format_unknown_message("กรุณาระบุจำนวนเงิน")  # unmapped reasons pass through
    assert friendly_reason("กรุณาระบุจำนวนเงินที่ออม") in format_unknown_message("กรุณาระบุจำนวนเงินที่ออม")
    assert format_help_message() == "🐷 ต้องการความช่วยเหลือเรื่องใด กรุณาเลือกหัวข้อจากเมนูด้านล่าง"
    limited = limit_line_text("ก" * 6000)
    assert len(limited) == 4900
    assert limited.endswith("…")


def test_card_datetime_full_buddhist_year_and_explicit_time() -> None:
    assert format_card_datetime(date(2026, 11, 1), time(22, 42)) == "1 พ.ย. 2569 22:42"
    assert format_card_datetime(date(2027, 1, 31), time(8, 5)) == "31 ม.ค. 2570 08:05"
    assert format_card_datetime(date(2026, 10, 30), time(0)) == "30 ต.ค. 2569 00:00"


def test_card_datetime_fallbacks() -> None:
    assert format_card_datetime(date(2026, 11, 1)) == "1 พ.ย. 2569"
    assert format_card_datetime(date(2026, 11, 1), None) == "1 พ.ย. 2569"
    assert format_card_datetime(date(2026, 11, 1), "not a datetime") == "1 พ.ย. 2569"
    # The recording timestamp must not be shown as the transaction time.
    assert format_card_datetime(date(2026, 11, 1), datetime(2026, 11, 1, 3, 0, tzinfo=timezone.utc)) == "1 พ.ย. 2569"
    assert format_card_datetime(datetime(2026, 11, 1, 9, 0)) == "1 พ.ย. 2569"
    assert format_card_datetime(None) == "ไม่ระบุวันที่"
    assert format_card_datetime("1 พ.ย. 69") == "1 พ.ย. 69"
    # The short chat date is unchanged.
    assert format_buddhist_date(date(2026, 11, 1)) == "1 พ.ย. 69"
