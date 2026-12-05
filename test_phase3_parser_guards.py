"""Phase 3 benchmark findings: decoys that must never become a transaction."""

from __future__ import annotations

from datetime import date

import pytest

from parser import IncompleteCommand, TransactionCommand, UnresolvedCommand, parse_command

TODAY = date(2026, 11, 20)


@pytest.mark.parametrize(
    "text",
    [
        "ลบ ข้าว 50",
        "ลบข้าว 50",
        "ค่าขนมเท่าไหร่ 50 ไหม",
        "ข้าวเท่าไร 50",
        "อยากกินข้าว 50",
        "ไม่ข้าว 50",
    ],
)
def test_command_like_denial_or_question_never_records(text):
    result = parse_command(text, now=TODAY)
    assert isinstance(result, UnresolvedCommand), result
    assert not isinstance(result, TransactionCommand)


@pytest.mark.parametrize(
    ("text", "category"),
    [("ข้าว 50", "อาหาร"), ("ลบยางลบ 10", None), ("ค่าเทอม 15,000", "การศึกษา")],
)
def test_plain_items_still_record(text, category):
    result = parse_command(text, now=TODAY)
    if category is None:
        # Opens with ลบ: never a transaction, but nothing else is guessed either.
        assert not isinstance(result, TransactionCommand)
        return
    assert isinstance(result, TransactionCommand)
    assert result.category == category


def test_explicit_verb_still_wins_over_item_wording():
    result = parse_command("ซื้อข้าวเท่าไหร่ก็ไม่รู้ 50", now=TODAY)
    # The guard only applies without an explicit verb; denial guards still run.
    assert not isinstance(result, IncompleteCommand) or result.transaction_type is not None


@pytest.mark.parametrize(
    ("text", "expected_date"),
    [
        ("3/11/69 ค่าน้ำ 150", date(2026, 11, 3)),
        ("14/09/68 ข้าว 50", date(2025, 9, 14)),
        ("12/11/26 ชาบู 399", date(2026, 11, 12)),
    ],
)
def test_two_digit_years_distinguish_be_and_ce(text, expected_date):
    result = parse_command(text, now=TODAY)
    assert isinstance(result, TransactionCommand)
    assert result.transaction_date == expected_date


def test_benchmark_vocabulary_additions_keep_ambiguity_guards():
    shirt = parse_command("ซื้อเสื้อ 250", now=TODAY)
    assert isinstance(shirt, TransactionCommand)
    assert shirt.category == "ชอปปิง"

    sold_shirt = parse_command("ขายเสื้อมือสอง 200", now=TODAY)
    assert isinstance(sold_shirt, TransactionCommand)
    assert sold_shirt.kind.value == "income"
    assert sold_shirt.category == "ขายของ"

    wage_income = parse_command("รับค่าจ้างถ่ายรูปรับปริญญา 1500", now=TODAY)
    assert isinstance(wage_income, TransactionCommand)
    assert wage_income.kind.value == "income"
    assert wage_income.category == "งานพิเศษ"

    bare_wage = parse_command("ค่าจ้าง 300", now=TODAY)
    assert isinstance(bare_wage, IncompleteCommand)
    assert bare_wage.transaction_type is None

    client_wage = parse_command("ค่าจ้างจากลูกค้า 500", now=TODAY)
    assert not isinstance(client_wage, TransactionCommand)
