from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import date, datetime, timezone
from decimal import Decimal

import pytest

from parser import (
    BatchCommand,
    BatchError,
    CommandKind,
    EDIT_INCOMPLETE_REASON,
    EDIT_MISSING_DETAILS_REASON,
    EditLatestCommand,
    IncompleteCommand,
    PartialEditLatestCommand,
    TransactionCommand,
    UnresolvedCommand,
    UnresolvedEditCommand,
    parse_batch,
    parse_command,
    parse_followup,
)


TODAY = date(2026, 9, 14)


@pytest.mark.parametrize(
    ("text", "expected_amount", "expected_date"),
    [
        ("แก้ 60", Decimal("60"), None),
        ("แก้ไข 60 บาท", Decimal("60"), None),
        ("แก้ 1,200", Decimal("1200"), None),
        ("แก้ไข 1,200.50 บาท", Decimal("1200.50"), None),
        ("แก้ ๖๐ บาท", Decimal("60"), None),
        ("แก้ไข ๑,๒๐๐.๕๐", Decimal("1200.50"), None),
        ("แก้ เมื่อวาน", None, date(2026, 9, 13)),
        ("แก้ไข วันนี้", None, TODAY),
        ("แก้ 13/09/2569", None, date(2026, 9, 13)),
        ("แก้ไข 2026-09-10", None, date(2026, 9, 10)),
        ("แก้ 60 เมื่อวาน", Decimal("60"), date(2026, 9, 13)),
        ("แก้ไข เมื่อวาน 1,250 บาท", Decimal("1250"), date(2026, 9, 13)),
        ("แก้ 60 บาท 14/09/2569", Decimal("60"), TODAY),
    ],
)
def test_partial_edit_accepts_amount_and_or_date(text, expected_amount, expected_date):
    cmd = parse_command(text, now=TODAY)
    assert cmd == PartialEditLatestCommand(
        kind=CommandKind.EDIT_LATEST,
        amount=expected_amount,
        transaction_date=expected_date,
    )


def test_partial_edit_is_frozen():
    cmd = parse_command("แก้ 60", now=TODAY)
    assert isinstance(cmd, PartialEditLatestCommand)
    with pytest.raises(FrozenInstanceError):
        cmd.amount = Decimal("70")  # type: ignore[misc]


@pytest.mark.parametrize(
    ("text", "expected_reason"),
    [
        ("แก้ 0", "จำนวนเงินต้องมากกว่า 0"),
        ("แก้ไข 0.00 บาท", "จำนวนเงินต้องมากกว่า 0"),
        ("แก้ -60", "จำนวนเงินต้องมากกว่า 0"),
        ("แก้ไข −100 บาท", "จำนวนเงินต้องมากกว่า 0"),
        ("แก้ 1,00", "รูปแบบจำนวนเงินไม่ถูกต้อง"),
        ("แก้ไข 1,000.", "รูปแบบจำนวนเงินไม่ถูกต้อง"),
        ("แก้ 60.123", "จำนวนเงินมีทศนิยมได้ไม่เกิน 2 ตำแหน่ง"),
        ("แก้ 60 70", "พบจำนวนเงินมากกว่าหนึ่งค่า"),
        ("แก้ไข 60 บาท 80 บาท", "พบจำนวนเงินมากกว่าหนึ่งค่า"),
        ("แก้ วันนี้ เมื่อวาน", "พบวันที่มากกว่าหนึ่งค่า"),
        ("แก้ไข 60 เมื่อวาน 14/09/2569", "พบวันที่มากกว่าหนึ่งค่า"),
        ("แก้ 31/02/2569", "วันที่ไม่ถูกต้อง"),
        ("แก้ไข 60 32/09/2569", "วันที่ไม่ถูกต้อง"),
        ("แก้ 2026-09-15", "วันที่ไม่ถูกต้อง"),
        ("แก้ไข 60 15/09/2569", "วันที่ไม่ถูกต้อง"),
        ("แก้ พรุ่งนี้", "ข้อความนี้ดูเป็นรายการที่ยังไม่เกิดขึ้น จึงยังไม่บันทึก"),
        ("แก้ 60 พรุ่งนี้", "ข้อความนี้ดูเป็นรายการที่ยังไม่เกิดขึ้น จึงยังไม่บันทึก"),
    ],
)
def test_partial_edit_rejects_invalid_inputs_as_unresolved_edit(text, expected_reason):
    cmd = parse_command(text, now=TODAY)
    assert isinstance(cmd, UnresolvedEditCommand)
    assert cmd.reason == expected_reason


def test_partial_edit_keeps_full_edit_and_incomplete_edit_paths():
    full = parse_command("แก้ ข้าว 60", now=TODAY)
    assert full == EditLatestCommand(
        CommandKind.EDIT_LATEST,
        "expense",
        Decimal("60"),
        "อาหาร",
        "ข้าว",
        TODAY,
        False,
        "expense.food",
    )

    full_with_date = parse_command("แก้ไข ข้าว 60 เมื่อวาน", now=TODAY)
    assert isinstance(full_with_date, EditLatestCommand)
    assert full_with_date.explicit_occurred_on is True
    assert full_with_date.transaction_date == date(2026, 9, 13)

    item_only = parse_command("แก้ ข้าว", now=TODAY)
    assert isinstance(item_only, UnresolvedEditCommand)
    assert item_only.reason == EDIT_INCOMPLETE_REASON

    empty = parse_command("แก้ ", now=TODAY)
    assert isinstance(empty, UnresolvedEditCommand)
    assert empty.reason == EDIT_MISSING_DETAILS_REASON


def test_partial_edit_never_merges_into_followup():
    draft = IncompleteCommand("expense", None, "อาหาร", TODAY, "ข้าว", "expense.food")
    followup = parse_followup(draft, "แก้ 60", now=TODAY)
    assert isinstance(followup, UnresolvedCommand)


def test_batch_parses_multiple_unambiguous_lines_and_blank_lines():
    result = parse_batch("\nกะเพรา 50\n\nชาไทย 45\nวิน 20\n", now=TODAY)
    assert isinstance(result, BatchCommand)
    assert len(result.items) == 3
    assert [(i.description, i.amount, i.category, i.transaction_date) for i in result.items] == [
        ("กะเพรา", Decimal("50"), "อาหาร", TODAY),
        ("ชาไทย", Decimal("45"), "อาหาร", TODAY),
        ("วิน", Decimal("20"), "เดินทาง", TODAY),
    ]


def test_batch_supports_crlf_and_aware_datetime():
    utc_late = datetime(2026, 9, 13, 18, 0, tzinfo=timezone.utc)  # 2026-09-14 01:00 Bangkok
    result = parse_batch("กะเพรา 50\r\nชาไทย 45\r\nเงินเดือน 20,000", now=utc_late)
    assert isinstance(result, BatchCommand)
    assert [(i.kind, i.description, i.amount, i.transaction_date) for i in result.items] == [
        (CommandKind.EXPENSE, "กะเพรา", Decimal("50"), TODAY),
        (CommandKind.EXPENSE, "ชาไทย", Decimal("45"), TODAY),
        (CommandKind.INCOME, "เงินเดือน", Decimal("20000"), TODAY),
    ]


@pytest.mark.parametrize(
    ("header", "expected_date"),
    [
        ("เมื่อวาน", date(2026, 9, 13)),
        ("วันนี้", TODAY),
        ("10/09/2569", date(2026, 9, 10)),
        ("2026-09-01", date(2026, 9, 1)),
    ],
)
def test_batch_date_header_applies_to_all_items(header, expected_date):
    result = parse_batch(f"{header}\nกะเพรา 50\nวิน 20", now=TODAY)
    assert isinstance(result, BatchCommand)
    assert [i.transaction_date for i in result.items] == [expected_date, expected_date]


def test_batch_line_with_own_date_under_header_is_error():
    result = parse_batch("เมื่อวาน\nกะเพรา 50\nวิน 20 วันนี้", now=TODAY)
    assert result == BatchError(3, "วิน 20 วันนี้", "พบวันที่มากกว่าหนึ่งค่า")


def test_batch_returns_none_for_legacy_single_message_cases():
    assert parse_batch("กะเพรา 50", now=TODAY) is None
    assert parse_batch("\nกะเพรา 50\n", now=TODAY) is None
    assert parse_batch("เมื่อวาน\nกะเพรา 50", now=TODAY) is None
    # Split single draft / legacy: item on line 1, bare amount on line 2
    assert parse_batch("ข้าว\n50", now=TODAY) is None
    # Prefixes reserved for single-message handlers
    assert parse_batch("แก้ ข้าว 60\nชาไทย 45", now=TODAY) is None
    assert parse_batch("แก้ไข 60\nชาไทย 45", now=TODAY) is None
    assert parse_batch("เสนอแนะ 5 ดีมาก\nกะเพรา 50\nชาไทย 45", now=TODAY) is None
    assert parse_batch("เริ่มใช้งาน\nกะเพรา 50\nชาไทย 45", now=TODAY) is None


@pytest.mark.parametrize(
    ("text", "expected_line", "expected_line_text", "expected_reason"),
    [
        ("กะเพรา 50\nชาไทย", 2, "ชาไทย", "ไม่รู้จักคำสั่ง"),
        ("กะเพรา 50\n\nของขวัญเพื่อน 200", 3, "ของขวัญเพื่อน 200", "กรุณาระบุว่าเป็นรายรับหรือรายจ่าย"),
        ("กะเพรา 50\nไม่ได้ซื้อชาไทย 45", 2, "ไม่ได้ซื้อชาไทย 45", "ข้อความนี้เป็นการปฏิเสธ จึงยังไม่บันทึก"),
        ("กะเพรา 50\nจะซื้อชาไทย 45", 2, "จะซื้อชาไทย 45", "ข้อความนี้ดูเป็นรายการที่ยังไม่เกิดขึ้น จึงยังไม่บันทึก"),
        ("กะเพรา 50\nชาไทย 45 60", 2, "ชาไทย 45 60", "พบจำนวนเงินมากกว่าหนึ่งค่า"),
        ("กะเพรา 50\nชาไทย 1,00", 2, "ชาไทย 1,00", "รูปแบบจำนวนเงินไม่ถูกต้อง"),
        ("กะเพรา 50\nสรุปเดือนนี้", 2, "สรุปเดือนนี้", "ไม่รู้จักคำสั่ง"),
        ("กะเพรา 50\n50", 2, "50", "กรุณาระบุว่าเป็นรายรับหรือรายจ่าย"),
        ("31/02/2569\nกะเพรา 50\nชาไทย 45", 1, "31/02/2569", "วันที่ไม่ถูกต้อง"),
    ],
)
def test_batch_rejects_ambiguous_or_unsafe_lines_with_exact_line_number(
    text, expected_line, expected_line_text, expected_reason
):
    result = parse_batch(text, now=TODAY)
    assert result == BatchError(expected_line, expected_line_text, expected_reason)


def test_batch_enforces_description_length_and_max_20_items():
    too_long_line = f"จ่าย {'ก' * 501} 50"
    res_long = parse_batch(f"กะเพรา 50\n{too_long_line}", now=TODAY)
    assert res_long == BatchError(2, too_long_line, "ชื่อรายการยาวเกิน 500 ตัวอักษร")

    twenty_lines = "\n".join(f"กะเพรา {i}" for i in range(1, 21))
    ok_20 = parse_batch(twenty_lines, now=TODAY)
    assert isinstance(ok_20, BatchCommand)
    assert len(ok_20.items) == 20

    twenty_one_lines = "\n".join(f"กะเพรา {i}" for i in range(1, 22))
    err_21 = parse_batch(twenty_one_lines, now=TODAY)
    assert isinstance(err_21, BatchError)
    assert err_21.line_number == 21
    assert err_21.line_text == "กะเพรา 21"
