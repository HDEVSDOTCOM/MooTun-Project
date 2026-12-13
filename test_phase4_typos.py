"""Phase 4 / A3: safe typo catching for the item-name word.

The fix only changes category inference; the stored description stays exactly
as typed, and anything doubtful stays unresolved/asked.
"""

from __future__ import annotations

import ast
import copy
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType

import pytest

import typo_match
from parser import (
    CommandKind,
    IncompleteCommand,
    TransactionCommand,
    UnresolvedCommand,
    parse_batch,
    parse_command,
    parse_followup,
)
from typo_match import correct_item_word, damerau_levenshtein

NOW = date(2026, 12, 13)

LEXICON = MappingProxyType(
    {
        "pizzaa": ("expense", "อาหาร"),
        "pizzab": ("expense", "ชอปปิง"),
        "สตาร์บัคส์": ("expense", "อาหาร"),
        "ติวเตอร์": ("income", "งานพิเศษ"),
        "ยืนยัน": ("expense", "อาหาร"),
    }
)


def _tx(text: str, **kwargs):
    return parse_command(text, now=NOW, **kwargs)


# --- Damerau-Levenshtein -------------------------------------------------


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ("abc", "abc", 0),
        ("abc", "abd", 1),  # substitution
        ("abc", "abcd", 1),  # insertion
        ("abcd", "abc", 1),  # deletion
        ("abc", "acb", 1),  # transposition counts as one edit
        ("abc", "xyz", 3),
        ("", "ab", 2),
        ("กาแฟ", "กาแฝ", 1),
    ],
)
def test_damerau_levenshtein(a, b, expected):
    assert damerau_levenshtein(a, b) == expected
    assert damerau_levenshtein(b, a) == expected


def test_damerau_levenshtein_limit_short_circuits():
    assert damerau_levenshtein("abcdef", "uvwxyz", 1) == 2
    assert damerau_levenshtein("abc", "abcdefg", 1) == 2


# --- single-candidate fixes ----------------------------------------------


@pytest.mark.parametrize(
    ("text", "kind", "category", "item"),
    [
        ("กาแฝ 50", CommandKind.EXPENSE, "อาหาร", "กาแฝ"),  # substitution
        ("ปากาก 20", CommandKind.EXPENSE, "การศึกษา", "ปากาก"),  # transposition
        ("รถเมล 20", CommandKind.EXPENSE, "เดินทาง", "รถเมล"),  # deletion
        ("ชอปปิ้ง 100", CommandKind.EXPENSE, "ชอปปิง", "ชอปปิ้ง"),  # extra tone mark
        ("netflx 199", CommandKind.EXPENSE, "บันเทิง", "netflx"),
        ("lazadaa 300", CommandKind.EXPENSE, "ชอปปิง", "lazadaa"),
        ("โบนัด 500", CommandKind.INCOME, "เงินได้รับ", "โบนัด"),
    ],
)
def test_single_candidate_typo_is_fixed_and_description_kept(text, kind, category, item):
    command = _tx(text)
    assert isinstance(command, TransactionCommand)
    assert command.kind is kind
    assert command.category == category
    assert command.description == item  # exactly as typed, never "corrected"
    assert command.inference_rule.startswith("typo.")
    assert command.amount > 0


def test_typo_fix_keeps_amount_date_and_time_untouched():
    command = _tx("กาแฝ 50 14:30")
    assert isinstance(command, TransactionCommand)
    assert command.amount == Decimal("50")
    assert command.transaction_date == NOW
    assert command.occurred_time is not None and command.occurred_time.hour == 14


def test_explicit_direction_still_wins_over_typo_inference():
    spend = _tx("จ่าย กาแฝ 50")
    assert isinstance(spend, TransactionCommand) and spend.category == "อาหาร"
    earn = _tx("รับ กาแฝ 50")
    assert isinstance(earn, TransactionCommand)
    assert earn.kind is CommandKind.INCOME
    # the expense-only typo candidate is not usable for an income command
    assert earn.category == "รายรับอื่นๆ"
    assert earn.inference_rule == "explicit.รับ"


def test_batch_applies_typo_fix_per_line():
    result = parse_batch("กาแฝ 50\nnetflx 199", now=NOW)
    assert [item.category for item in result.items] == ["อาหาร", "บันเทิง"]


def test_followup_applies_typo_to_the_draft_item():
    draft = _tx("ซื้อ กาแฝ")  # no amount yet: draft keeps the fallback category
    assert isinstance(draft, IncompleteCommand)
    assert draft.category == "อื่นๆ"
    merged = parse_followup(draft, "50", now=NOW)
    assert isinstance(merged, TransactionCommand)
    assert merged.category == "อาหาร"
    assert merged.description == "กาแฝ"


# --- no fix: ambiguity, length, distance ---------------------------------


def test_two_candidates_in_different_categories_means_no_fix():
    # pizzac is one edit from both user words, which map to different categories.
    command = _tx("pizzac 50", lexicon=LEXICON)
    assert isinstance(command, IncompleteCommand)
    assert command.transaction_type is None
    assert command.description == "pizzac"


def test_taxonomy_and_lexicon_disagreeing_means_no_fix():
    lexicon = {"netflix": ("expense", "อาหาร")}  # taxonomy says บันเทิง
    command = _tx("netflx 199", lexicon=lexicon)
    assert isinstance(command, IncompleteCommand) and command.transaction_type is None


def test_candidates_that_share_one_category_count_as_one():
    lexicon = {"pizzaa": ("expense", "อาหาร"), "pizzab": ("expense", "อาหาร")}
    command = _tx("pizzac 50", lexicon=lexicon)
    assert isinstance(command, TransactionCommand)
    assert command.category == "อาหาร"


def test_three_character_word_is_never_fixed():
    command = _tx("ขนน 50")  # one edit from ขนม but only 3 characters long
    assert isinstance(command, IncompleteCommand) and command.transaction_type is None
    assert correct_item_word("ขนน", None, None) is None


def test_short_latin_word_is_never_fixed():
    for word in ("grap", "boat", "good"):
        command = _tx(f"{word} 50")
        assert isinstance(command, IncompleteCommand), word
        assert command.transaction_type is None, word


@pytest.mark.parametrize("text", ["กาฝฝ 50", "netfl 199", "กาแฝฝ 50"])
def test_two_edits_away_means_no_fix(text):
    command = _tx(text)
    assert not isinstance(command, TransactionCommand)


def test_typo_alone_without_an_amount_never_opens_a_draft():
    for text in ("กาแฝ", "netflx"):
        assert isinstance(_tx(text), UnresolvedCommand), text


def test_multi_word_descriptions_are_not_fixed():
    command = _tx("กาแฝ ร้านป้า 50")
    assert isinstance(command, IncompleteCommand) and command.transaction_type is None


# --- direction words, commands and amounts are never touched --------------


@pytest.mark.parametrize(
    "word",
    ["จ่ายย", "จ่ายแล้ว", "รับบ", "รายรับ", "ได้เงินน", "ยืนยันน", "ยกเลิกก", "ลบล่าสุดด", "สรุปป"],
)
def test_direction_and_command_words_are_never_corrected(word):
    assert correct_item_word(word, None, LEXICON) is None
    assert correct_item_word(word, "expense", LEXICON) is None


def test_lexicon_cannot_turn_a_command_typo_into_an_item():
    # Even with the exact command word taught as a keyword, a near-miss of it
    # must not become a transaction.
    command = _tx("ยืนยันน 50", lexicon=LEXICON)
    assert not isinstance(command, TransactionCommand)


def test_command_text_keeps_its_meaning():
    assert _tx("ลบล่าสุด").kind is CommandKind.DELETE_LATEST
    assert not isinstance(_tx("ลบล่าสุดด"), TransactionCommand)


def test_amount_tokens_are_never_corrected():
    # A broken amount stays an unresolved/incomplete draft, never a fixed one.
    assert not isinstance(_tx("กาแฝ 5O"), TransactionCommand)
    assert isinstance(_tx("กาแฝ 50 100"), UnresolvedCommand)
    assert correct_item_word("50", None, None) is None
    assert correct_item_word("5O0", None, None) is None
    assert correct_item_word("กาแฝ50", None, None) is None  # digits glued on


# --- ordinary sentences must not become transactions ----------------------


@pytest.mark.parametrize(
    "text",
    [
        "ข้าม 50",
        "ฝนตกหนัก 5 ครั้ง",
        "แมวมอง 50",
        "ตลาดนัด 50",
        "boat 50",
        "crab 50",
        "good 50",
        "hello 100",
        "ขอบคุณ 5 ครั้ง",
        "สอบ 3 วิชา",
        "วันนี้อากาศดี 30 องศา",
    ],
)
def test_ordinary_sentences_do_not_become_transactions(text):
    assert not isinstance(_tx(text), TransactionCommand)
    assert not isinstance(_tx(text, lexicon=LEXICON), TransactionCommand)


# --- the user's lexicon is a typo target too ------------------------------


def test_lexicon_word_typo_is_fixed():
    command = _tx("สตาร์บัคซ์ 90", lexicon=LEXICON)
    assert isinstance(command, TransactionCommand)
    assert command.category == "อาหาร"
    assert command.description == "สตาร์บัคซ์"
    assert command.inference_rule == "typo.user.keyword"


def test_lexicon_income_word_typo_is_fixed_and_respects_explicit_direction():
    command = _tx("ติวเตอร 500", lexicon=LEXICON)
    assert isinstance(command, TransactionCommand)
    assert command.kind is CommandKind.INCOME
    assert command.category == "งานพิเศษ"
    spend = _tx("จ่าย ติวเตอร 500", lexicon=LEXICON)
    assert isinstance(spend, TransactionCommand)
    assert spend.kind is CommandKind.EXPENSE
    assert spend.category != "งานพิเศษ"


def test_without_the_lexicon_the_same_typo_is_not_fixed():
    command = _tx("สตาร์บัคซ์ 90")
    assert isinstance(command, IncompleteCommand) and command.transaction_type is None


# --- purity ---------------------------------------------------------------


def test_parser_stays_pure_and_deterministic():
    lexicon = copy.deepcopy(dict(LEXICON))
    snapshot = copy.deepcopy(lexicon)
    first = _tx("สตาร์บัคซ์ 90", lexicon=lexicon)
    second = _tx("สตาร์บัคซ์ 90", lexicon=lexicon)
    assert first == second
    assert lexicon == snapshot  # input never mutated
    assert correct_item_word("กาแฝ", None, None) == correct_item_word("กาแฝ", None, None)


def test_typo_module_imports_only_stdlib_and_taxonomy():
    tree = ast.parse(Path(typo_match.__file__).read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported <= {"__future__", "unicodedata", "collections", "taxonomy"}
