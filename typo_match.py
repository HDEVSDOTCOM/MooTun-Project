"""Pure, conservative typo catching for one item-name word (Phase 4 / A3).

Only the category inference may use this: the caller keeps the description
exactly as the user typed it.  Nothing here touches amounts, direction words
(จ่าย / รับ / ได้ ...) or commands, and the parser stays a pure function: the
user's lexicon arrives as plain data.

A fix is applied only when ALL of these hold:

* the word is one token of letters, at least ``MIN_WORD_LENGTH`` characters;
* the word is not (and is not one edit away from) a direction or command word;
* no known keyword already occurs in it (exact matches are handled first);
* every candidate keyword at Damerau-Levenshtein distance exactly 1 points at
  the SAME (type, category).  Two different categories = ambiguous = no fix.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Mapping

from taxonomy import CATEGORY_RULES, TransactionType, _contains_keyword, normalize_keyword

MIN_WORD_LENGTH = 4
# Latin words are short and collide with everyday English (boat/bolt, crab/grab),
# so a Latin word and a Latin candidate both need a longer minimum.
MIN_LATIN_LENGTH = 5

# Direction words and chat commands: never corrected, and never a fix target for
# a word that is one edit away from them.
PROTECTED_WORDS: frozenset[str] = frozenset(
    {
        "จ่าย", "รายจ่าย", "ซื้อ", "เสีย", "จ่ายแล้ว",
        "รับ", "รายรับ", "ได้รับ", "เงินเข้า", "ได้", "ได้เงิน",
        "แก้", "แก้ไข", "ลบ", "ลบล่าสุด", "ยกเลิก", "ยืนยัน",
        "สรุป", "ล่าสุด", "รายการล่าสุด", "ช่วยเหลือ", "ช่วยด้วย", "วิธีใช้",
        "เมนู", "help", "เป้าหมาย", "ตั้งเป้า", "ออม", "เก็บเงิน",
        "ส่งออกข้อมูล", "ลบข้อมูลทั้งหมด", "เริ่มใช้งาน", "เสนอแนะ", "แจ้งปัญหา",
        "วันนี้", "เมื่อวาน", "เมื่อเช้า", "พรุ่งนี้",
    }
)

# Ordinary words one edit away from a keyword that must never turn into an item.
_ORDINARY_WORDS: frozenset[str] = frozenset(
    {"ข้าม", "ข้าง", "ขนาด", "ขนบ", "ชาติ", "ชาวบ้าน", "ข้าราชการ"}
)


def damerau_levenshtein(a: str, b: str, limit: int | None = None) -> int:
    """Optimal-string-alignment distance (insert, delete, substitute, swap).

    ``limit`` allows an early exit: any result above it is returned as
    ``limit + 1``.  Stdlib only.
    """

    if a == b:
        return 0
    la, lb = len(a), len(b)
    if limit is not None and abs(la - lb) > limit:
        return limit + 1
    if not la:
        return lb
    if not lb:
        return la
    previous2: list[int] | None = None
    previous = list(range(lb + 1))
    for i in range(1, la + 1):
        current = [i] + [0] * lb
        row_min = i
        for j in range(1, lb + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            value = min(
                previous[j] + 1,
                current[j - 1] + 1,
                previous[j - 1] + cost,
            )
            if (
                previous2 is not None
                and i > 1
                and j > 1
                and a[i - 1] == b[j - 2]
                and a[i - 2] == b[j - 1]
            ):
                value = min(value, previous2[j - 2] + 1)
            current[j] = value
            row_min = min(row_min, value)
        if limit is not None and row_min > limit:
            return limit + 1
        previous2, previous = previous, current
    return previous[lb]


def _is_latin(text: str) -> bool:
    return text.isascii()


def _is_plain_word(word: str) -> bool:
    """One token made only of letters and combining marks (no digits/punct)."""

    return bool(word) and all(
        unicodedata.category(ch)[0] in ("L", "M") for ch in word
    )


def _long_enough(word: str) -> bool:
    if _is_latin(word):
        return len(word) >= MIN_LATIN_LENGTH
    return len(word) >= MIN_WORD_LENGTH


def _taxonomy_keywords(
    explicit_type: TransactionType | None,
) -> Iterable[tuple[str, TransactionType, str, str]]:
    for rule in CATEGORY_RULES:
        if explicit_type is not None and rule.transaction_type != explicit_type:
            continue
        for keyword in rule.keywords:
            yield keyword, rule.transaction_type, rule.category, rule.rule_id


def _contains_known_keyword(word: str) -> bool:
    """Whether exact matching already owns this word (same rules as taxonomy)."""

    return any(
        _contains_keyword(
            word,
            keyword,
            prefix_only=rule.prefix_only,
            exact_only=keyword in rule.exact_keywords,
        )
        for rule in CATEGORY_RULES
        for keyword in rule.keywords
    )


def _near_protected(word: str) -> bool:
    return any(
        damerau_levenshtein(word, protected, 1) <= 1 for protected in PROTECTED_WORDS
    )


def correct_item_word(
    description: str,
    explicit_type: TransactionType | None,
    lexicon: Mapping[str, tuple[str, str]] | None,
) -> tuple[TransactionType, str, str] | None:
    """Return ``(type, category, rule_id)`` for a single safe typo fix, else None."""

    word = normalize_keyword(description)
    if (
        not _is_plain_word(word)
        or not _long_enough(word)
        or word in PROTECTED_WORDS
        or word in _ORDINARY_WORDS
        or word.startswith(("ค่า", "เงิน"))
        or _near_protected(word)
        or _contains_known_keyword(word)
    ):
        return None

    outcomes: dict[tuple[TransactionType, str], str] = {}

    def consider(keyword: str, kind: str, category: str, rule_id: str) -> None:
        if kind not in ("income", "expense"):
            return
        if explicit_type is not None and kind != explicit_type:
            return
        if not _is_plain_word(keyword) or not _long_enough(keyword):
            return
        if _is_latin(keyword) != _is_latin(word):
            return
        if damerau_levenshtein(word, keyword, 1) == 1:
            outcomes.setdefault((kind, category), rule_id)  # type: ignore[arg-type]

    for keyword, kind, category, rule_id in _taxonomy_keywords(explicit_type):
        consider(keyword, kind, category, rule_id)
    for keyword, (kind, category) in (lexicon or {}).items():
        consider(keyword, kind, category, "user.keyword")

    if len(outcomes) != 1:
        return None
    (kind, category), rule_id = next(iter(outcomes.items()))
    return kind, category, f"typo.{rule_id}"


__all__ = ["damerau_levenshtein", "correct_item_word", "PROTECTED_WORDS"]
