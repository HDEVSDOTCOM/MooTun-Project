"""Explicit clock tokens are independent of transaction money and draft evidence."""

from datetime import date, time
from decimal import Decimal

import pytest

from parser import (
    FOLLOWUP_CONFLICT_REASON,
    BatchCommand,
    BatchError,
    EditLatestCommand,
    IncompleteCommand,
    PartialEditLatestCommand,
    TransactionCommand,
    UnresolvedCommand,
    parse_batch,
    parse_command,
    parse_followup,
)

TODAY = date(2026, 11, 20)
YESTERDAY = date(2026, 11, 19)


@pytest.mark.parametrize(
    ('text', 'expected_time'),
    [
        ('14:30 ข้าว 50', time(14, 30)),
        ('14.30 ข้าว 50', time(14, 30)),
        ('ข้าว 50 14.30', time(14, 30)),
        ('ข้าว 50 บ่าย 2', time(14)),
        ('ข้าว 50 ตอนบ่ายสองโมง', time(14)),
        ('ข้าว 50 2 ทุ่ม', time(20)),
        ('ข้าว 50 สองทุ่มครึ่ง', time(20, 30)),
        ('ข้าว 50 ตี 1', time(1)),
        ('ข้าว 50 ตีหนึ่ง', time(1)),
        ('ข้าว 50 8 โมง', time(8)),
        ('ข้าว 50 แปดโมงเช้า', time(8)),
        ('ข้าว 50 6 โมงเย็น', time(18)),
        ('เวลา ๑๔:๓๐ ข้าว 50', time(14, 30)),
        ('ตอน 14.30 ข้าว 50', time(14, 30)),
        ('ข้าว 50 14.30 น.', time(14, 30)),
        ('00:00 ข้าว 50', time(0)),
    ],
)
def test_explicit_time_and_separate_money(text, expected_time):
    parsed = parse_command(text, now=TODAY)
    assert isinstance(parsed, TransactionCommand)
    assert parsed.amount == Decimal('50')
    assert parsed.description == 'ข้าว'
    assert parsed.transaction_date == TODAY
    assert parsed.occurred_time == expected_time


@pytest.mark.parametrize(
    'clock',
    ['25:00', '25:00.', '14:75', '14:30:00:30', 'บ่าย 9', '9 ทุ่ม',
     '14:30 15:00', '14.30 15.00', '8 โมง 90 นาที'],
)
def test_invalid_or_competing_clocks_do_not_supply_money_or_time(clock):
    parsed = parse_command(f'ข้าว 50 {clock}', now=TODAY)
    assert isinstance(parsed, TransactionCommand)
    assert parsed.amount == Decimal('50')
    assert parsed.occurred_time is None
    assert parsed.description == 'ข้าว'

    incomplete = parse_command(f'ข้าว {clock}', now=TODAY)
    assert isinstance(incomplete, IncompleteCommand)
    assert incomplete.amount is None
    assert incomplete.occurred_time is None


def test_dotted_clock_needs_independent_evidence_and_decimal_money_still_works():
    ambiguous = parse_command('ข้าว 14.30', now=TODAY)
    assert isinstance(ambiguous, IncompleteCommand)
    assert ambiguous.amount is None
    assert ambiguous.occurred_time is None
    explicit = parse_command('ข้าว เวลา 14.30', now=TODAY)
    assert isinstance(explicit, IncompleteCommand)
    assert explicit.amount is None
    assert explicit.occurred_time == time(14, 30)
    for text, amount in [
        ('ข้าว 14.30 บาท', '14.30'),
        ('ข้าว ฿14.30', '14.30'),
        ('ข้าว 14.75', '14.75'),
        ('ข้าว 50.30', '50.30'),
        ('ข้าว 1,234.50', '1234.50'),
    ]:
        parsed = parse_command(text, now=TODAY)
        assert isinstance(parsed, TransactionCommand)
        assert parsed.amount == Decimal(amount)
        assert parsed.occurred_time is None


@pytest.mark.parametrize(('word', 'expected_date'), [('เมื่อเช้า', TODAY), ('เมื่อวาน', YESTERDAY)])
def test_relative_date_does_not_imply_a_time(word, expected_date):
    parsed = parse_command(f'{word} ข้าว 50', now=TODAY)
    assert isinstance(parsed, TransactionCommand)
    assert parsed.transaction_date == expected_date
    assert parsed.occurred_time is None


@pytest.mark.parametrize(
    'text',
    [
        '14:30',
        'นัดกินข้าว 14:30',
        'เจอกัน 14.30 ที่ร้านข้าว',
        'ข้าวตอนบ่าย 2 ราคา 50 ใช่ไหมคะ',
        'กินข้าวตอน 8 โมง กับเพื่อน 2 คน',
        'ไม่ได้ 14:30 ซื้อข้าว 50',
        'จะ 14:30 ซื้อข้าว 50',
        '14:30 ลบ ข้าว 50',
        'ข้าว -14:30',
        'ข้าว 14:30 50 70',
        '14:30\nข้าว 50',
        'ข้าว\n50 บ่าย 2',
    ],
)
def test_non_transaction_messages_abstain(text):
    assert isinstance(parse_command(text, now=TODAY), UnresolvedCommand)


def test_followup_can_supply_remember_and_conflict_check_time_without_text_joining():
    draft = parse_command('ข้าว', now=TODAY)
    assert isinstance(draft, IncompleteCommand)
    timed = parse_followup(draft, '14:30', now=TODAY)
    assert isinstance(timed, IncompleteCommand)
    assert (timed.amount, timed.occurred_time) == (None, time(14, 30))
    assert isinstance(parse_followup(timed, '14:30', now=TODAY), UnresolvedCommand)
    conflict = parse_followup(timed, '50 15:30', now=TODAY)
    assert isinstance(conflict, UnresolvedCommand)
    assert conflict.reason == FOLLOWUP_CONFLICT_REASON
    for evidence in ('50', '50 14:30'):
        result = parse_followup(timed, evidence, now=TODAY)
        assert isinstance(result, TransactionCommand)
        assert (result.amount, result.description, result.occurred_time) == (Decimal('50'), 'ข้าว', time(14, 30))
    result = parse_followup(draft, '50 บ่าย 2', now=TODAY)
    assert isinstance(result, TransactionCommand)
    assert (result.amount, result.occurred_time) == (Decimal('50'), time(14))
    for text in ('14.30', '25:00', '14:75', 'เมื่อวาน 14:30', '14:30\n50', 'นัดกัน 14:30'):
        assert isinstance(parse_followup(draft, text, now=TODAY), UnresolvedCommand)


def test_incomplete_direction_draft_keeps_time_when_direction_is_supplied():
    draft = parse_command('ของขวัญเพื่อน 50 บ่าย 2', now=TODAY)
    assert isinstance(draft, IncompleteCommand)
    assert draft.transaction_type is None
    assert draft.occurred_time == time(14)
    result = parse_followup(draft, 'จ่าย', now=TODAY)
    assert isinstance(result, TransactionCommand)
    assert (result.amount, result.occurred_time) == (Decimal('50'), time(14))


def test_batch_preserves_each_lines_time_with_a_date_header():
    result = parse_batch('เมื่อวาน\nข้าว 50 บ่าย 2\n14:30 ชาไทย 45\nวิน 20', now=TODAY)
    assert isinstance(result, BatchCommand)
    assert [(row.transaction_date, row.amount, row.occurred_time) for row in result.items] == [
        (YESTERDAY, Decimal('50'), time(14)),
        (YESTERDAY, Decimal('45'), time(14, 30)),
        (YESTERDAY, Decimal('20'), None),
    ]
    assert parse_batch('14:30\n8 โมง', now=TODAY) is None
    invalid_batch = parse_batch('ข้าว 50\n14:30', now=TODAY)
    assert isinstance(invalid_batch, BatchError)
    assert invalid_batch.line_number == 2


def test_edit_parser_carries_explicit_time():
    partial = parse_command('แก้ไข 14:30', now=TODAY)
    assert isinstance(partial, PartialEditLatestCommand)
    assert (partial.amount, partial.transaction_date, partial.occurred_time) == (None, None, time(14, 30))
    edit = parse_command('แก้ ข้าว 50 บ่าย 2', now=TODAY)
    assert isinstance(edit, EditLatestCommand)
    assert (edit.amount, edit.occurred_time) == (Decimal('50'), time(14))
