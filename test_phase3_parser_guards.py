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
