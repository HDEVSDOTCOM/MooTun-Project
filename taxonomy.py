"""Deterministic transaction taxonomy for short Thai finance messages.

The rules intentionally stay small and explainable.  They are ordered by
strength so action phrases such as ``ขาย`` can override an object phrase such
as ``ข้าว`` in ``ขายข้าว 50``.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

TransactionType = Literal["expense", "income"]


def normalize_keyword(text: str) -> str:
    """Canonicalize a complete learned description without matching substrings."""
    return unicodedata.normalize("NFC", " ".join(text.split()).casefold())

@dataclass(frozen=True)
class CategoryRule:
    rule_id: str
    transaction_type: TransactionType
    category: str
    keywords: tuple[str, ...]
    priority: int = 50
    prefix_only: bool = False
    exact_keywords: tuple[str, ...] = ()

@dataclass(frozen=True)
class Classification:
    transaction_type: TransactionType
    category: str
    rule_id: str

SEMANTIC_ACTION_PHRASES: dict[TransactionType, tuple[str, ...]] = {
    "expense": (
        "รับประทาน",
        "เติมน้ำมัน",
        "เรียนพิเศษ",
        "ชอปปิง",
        "เดินทาง",
        "ดูหนัง",
    ),
    "income": (
        "เงินเดือนเข้า",
        "ผู้ปกครองโอนให้",
        "ผู้ปกครองให้",
        "สอนพิเศษ",
        "งานพิเศษ",
        "ฟรีแลนซ์",
        "แม่โอนให้",
        "พ่อโอนให้",
        "แม่ให้",
        "พ่อให้",
        "ได้เงิน",
        "ได้ค่าขนม",
        "ทุนการศึกษา",
        "เงินรางวัล",
        "เงินเดือน",
        "โบนัส",
        "ขาย",
    ),
}

CATEGORY_RULES: tuple[CategoryRule, ...] = (
    CategoryRule(
        "income.salary",
        "income",
        "เงินเดือน",
        ("เงินเดือน",),
        priority=100,
        prefix_only=True,
    ),
    CategoryRule(
        "income.sale",
        "income",
        "ขายของ",
        ("ขายของ", "ขายสินค้า", "ขายข้าว", "ขาย"),
        priority=100,
        prefix_only=True,
    ),
    CategoryRule(
        "income.side_job",
        "income",
        "งานพิเศษ",
        ("งานพิเศษ", "สอนพิเศษ", "ฟรีแลนซ์", "ค่าจ้าง"),
        90,
    ),
    CategoryRule(
        "income.received",
        "income",
        "เงินได้รับ",
        (
            "แม่ให้",
            "พ่อให้",
            "ผู้ปกครองให้",
            "ได้เงิน",
            "ได้ค่าขนม",
            "โบนัส",
            "แม่โอนให้",
            "พ่อโอนให้",
            "ผู้ปกครองโอนให้",
            "ทุนการศึกษา",
            "เงินรางวัล",
        ),
        90,
    ),
    CategoryRule(
        "expense.food",
        "expense",
        "อาหาร",
        (
            "ข้าว",
            "อาหาร",
            "กาแฟ",
            "ชา",
            "ขนม",
            "ก๋วยเตี๋ยว",
            "น้ำดื่ม",
            "หมูกระทะ",
            "ชาบู",
            "กะเพรา",
            "กระเพรา",
            "ส้มตำ",
            "ไก่ทอด",
            "หมูปิ้ง",
            "ลูกชิ้น",
            "มาม่า",
            "บะหมี่",
            "โจ๊ก",
            "ข้าวเหนียว",
            "ขนมปัง",
            "เค้ก",
            "ไอศกรีม",
            "ไอติม",
            "บิงซู",
            "น้ำปั่น",
            "โกโก้",
            "มัทฉะ",
            "อาหารตามสั่ง",
            "ข้าวกล่อง",
        ),
    ),
    CategoryRule(
        "expense.transport",
        "expense",
        "เดินทาง",
        (
            "bts",
            "mrt",
            "เดินทาง",
            "รถเมล์",
            "รถไฟ",
            "แท็กซี่",
            "วินมอเตอร์ไซค์",
            "นั่งวิน",
            "เติมน้ำมัน",
            "ค่าน้ำมัน",
            "ทางด่วน",
            "แกร็บ",
            "grab",
            "bolt",
            "วิน",
            "รถตู้",
            "รถสองแถว",
            "เรือ",
            "ค่าเดินทาง",
        ),
        exact_keywords=("วิน",),
    ),
    CategoryRule(
        "expense.housing",
        "expense",
        "ที่พัก",
        ("ที่พัก", "ค่าหอ", "ค่าเช่า", "ค่าเช่าห้อง", "หอพัก"),
    ),
    CategoryRule(
        "expense.bills",
        "expense",
        "บิลและบริการ",
        (
            "ค่าไฟ",
            "ค่าน้ำ",
            "บิลและบริการ",
            "ค่าเน็ต",
            "ค่าอินเทอร์เน็ต",
            "ค่าโทรศัพท์",
            "subscription",
            "ค่าสมาชิก",
            "ค่าส่ง",
            "ค่าธรรมเนียม",
            "เน็ตมือถือ",
            "เติมเงินมือถือ",
        ),
    ),
    CategoryRule(
        "expense.education",
        "expense",
        "การศึกษา",
        (
            "การศึกษา",
            "ค่าเทอม",
            "หนังสือเรียน",
            "หนังสือ",
            "อุปกรณ์การเรียน",
            "เรียนพิเศษ",
            "ค่าชีท",
            "ชีทเรียน",
            "ปริ้นงาน",
            "ปริ้นเอกสาร",
            "ถ่ายเอกสาร",
            "เครื่องเขียน",
            "ปากกา",
            "สมุด",
            "คอร์สเรียน",
        ),
    ),
    CategoryRule(
        "expense.health",
        "expense",
        "สุขภาพ",
        ("สุขภาพ", "ค่ายา", "ค่าหมอ", "ค่ารักษา", "โรงพยาบาล", "คลินิก"),
        exact_keywords=("ค่ายา",),
    ),
    CategoryRule(
        "expense.shopping",
        "expense",
        "ชอปปิง",
        (
            "ชอปปิง",
            "shopee",
            "lazada",
            "เสื้อผ้า",
            "เสื้อ",
            "รองเท้า",
            "ซื้อของ",
            "เซเว่น",
            "7-11",
            "ของใช้ส่วนตัว",
            "สบู่",
            "ยาสีฟัน",
            "ซักผ้า",
            "ค่าซักผ้า",
        ),
    ),
    CategoryRule(
        "expense.entertainment",
        "expense",
        "บันเทิง",
        ("บันเทิง", "ดูหนัง", "เกม", "คอนเสิร์ต", "netflix", "spotify"),
    ),
)

# Words that begin like a known item but are not one.  ``ชา`` must match only at
# the start of a word (so วิชา / ประชา never match) and never as the prefix of
# ชาติ / ชาวบ้าน, which are ordinary words rather than drinks.
_PREFIX_BLOCKED_WORDS: dict[str, tuple[str, ...]] = {
    "ชา": ("ติ", "ว"),
}

def _contains_blocked_prefix(
    text: str,
    keyword: str,
    blocked_followers: tuple[str, ...],
) -> bool:
    """Match ``keyword`` at a word start unless a blocker follows it."""

    for match in re.finditer(rf"(?:^|\s){re.escape(keyword)}", text):
        if not text.startswith(blocked_followers, match.end()):
            return True
    return False

def _contains_keyword(
    text: str,
    keyword: str,
    *,
    prefix_only: bool,
    exact_only: bool,
) -> bool:
    """Match Thai phrases by substring and Latin words on token boundaries."""

    if exact_only:
        return bool(re.search(rf"(?:^|\s){re.escape(keyword)}(?=\s|$)", text))
    if prefix_only:
        return text.startswith(keyword)
    blocked_followers = _PREFIX_BLOCKED_WORDS.get(keyword)
    if blocked_followers is not None:
        return _contains_blocked_prefix(text, keyword, blocked_followers)
    if keyword.isascii() and keyword.isalnum():
        return bool(re.search(rf"(?<![a-z0-9]){re.escape(keyword)}(?![a-z0-9])", text))
    return keyword in text

def _starts_with_keyword(normalized: str, keyword: str) -> bool:
    """Whether an item starts with ``keyword``, honouring blocked prefixes."""

    blocked_followers = _PREFIX_BLOCKED_WORDS.get(keyword)
    if blocked_followers is None:
        return normalized.startswith(keyword)
    pattern = rf"^{re.escape(keyword)}(?!{'|'.join(map(re.escape, blocked_followers))})"
    return re.match(pattern, normalized) is not None

def has_supported_item_prefix(text: str) -> bool:
    """Return whether an attached short command has a known item boundary."""

    normalized = re.sub(r"\s+", " ", text.strip().lower())
    if normalized.startswith(("ค่า", "เงิน")):
        return True
    for rule in CATEGORY_RULES:
        for keyword in rule.keywords:
            if keyword in rule.exact_keywords:
                if re.match(rf"^{re.escape(keyword)}(?=\s|$)", normalized):
                    return True
            elif keyword.isascii() and keyword.isalnum():
                if re.match(rf"^{re.escape(keyword)}(?![a-z0-9])", normalized):
                    return True
            elif _starts_with_keyword(normalized, keyword):
                return True
    return False

def _is_leading_expense_context(text: str, keyword: str) -> bool:
    return text.startswith(keyword) or bool(
        re.match(rf"^ค่า\s*{re.escape(keyword)}", text)
    )

# "ค่า..." phrases that must never imply a direction on their own.  They are
# either not money spent (statistics and readings) or a fee that is just as
# likely to have been received (wages, tips, tutoring fees, compensation).
_UNDIRECTED_FEE_PATTERN = re.compile(
    r"^ค่า\s*(?:"
    # Statistics, readings and abstract values.
    r"เฉลี่ย|เงิน|นิยม|ความ|สูงสุด|ต่ำสุด|กลาง|มาตรฐาน|คงที่|ดัชนี|ประมาณ"
    r"|เท่า|น้ำตาล|ฝุ่น|อุณหภูมิ|bmi|ph(?![a-z])"
    # Fees a student may equally earn.
    r"|จ้าง|แรง|ตอบแทน|ตัว|นายหน้า|คอม(?!พิว)|สอน|ติว|ทิป|โอที|ล่วงเวลา"
    r"|เบี้ยเลี้ยง|เลี้ยงดู|ชดเชย|เสียหาย|ลิขสิทธิ์|รางวัล|ขาย"
    r")"
)

# Wording that says the money came in (from a person, or paid back).
_INCOMING_MONEY_PATTERN = re.compile(
    r"จาก\s*(?:คุณ)?(?:แม่|พ่อ|ผู้ปกครอง|ยาย|ย่า|ปู่|ป้า|ลุง|น้า|พี่|เพื่อน"
    r"|ลูกค้า|นักเรียน|ลูกศิษย์|นายจ้าง)"
    r"|(?:แม่|พ่อ|ผู้ปกครอง|ยาย|ย่า|ปู่|ตา|ป้า|ลุง|น้า|พี่|เพื่อน|ลูกค้า)\s*(?:โอน|ให้)"
    r"|โอน\s*(?:ให้|มา|เข้า)"
    r"|ได้\s*(?:ค่า|เงิน|รับ)"
    # Paid back, but not the night meanings (เมื่อคืน / กลางคืน / คืนนี้).
    r"|(?<!เมื่อ)(?<!กลาง)คืน(?!นี้|ก่อน|ละ|เดียว)"
)

# Extra doubt that only blocks the catch-all fee rule, where no category word
# vouches that the phrase is a purchase: plans, denials, questions and income.
_FEE_FALLBACK_BLOCKERS = (
    "ไม่",
    "จะ",
    "อยาก",
    "ค้าง",
    "ยกเลิก",
    "เท่าไร",
    "เท่าไหร่",
    "ไหม",
    "?",
    "ได้",
    "ขาย",
    "รายรับ",
    "เงินเข้า",
    "เข้าบัญชี",
    "โบนัส",
    "เงินเดือน",
    "สอนพิเศษ",
    "งานพิเศษ",
    "ฟรีแลนซ์",
    "ทุนการศึกษา",
    "เงินรางวัล",
)

def _is_undirected_fee(normalized: str) -> bool:
    return normalized.startswith("ค่า") and bool(
        _UNDIRECTED_FEE_PATTERN.match(normalized)
        or _INCOMING_MONEY_PATTERN.search(normalized)
    )

def classify_fee_expense(text: str) -> Classification | None:
    """Classify an otherwise unknown ``ค่า<สิ่งของ>`` phrase as an expense.

    This is the last resort for a message that already has an amount and no
    explicit direction, after :func:`classify_item` found nothing.  A known
    word right after ``ค่า`` keeps its category; anything else is ``อื่นๆ``.
    Any doubt returns ``None`` so the user is asked instead.
    """

    normalized = re.sub(r"\s+", " ", text.strip().lower())
    # The word must be attached to ค่า: a lone or stretched ค่า (ค่าาา) is a
    # polite particle, and ค่าย (camp) is a different word from ค่ายา.
    if not re.match(r"ค่า(?!า)[ก-ฮเ-ไa-z]", normalized):
        return None
    if re.match(r"ค่าย(?!า)", normalized) or _is_undirected_fee(normalized):
        return None
    if any(word in normalized for word in _FEE_FALLBACK_BLOCKERS):
        return None
    # An income or tied match is a conflict, not an unknown item.
    if any(
        _contains_keyword(
            normalized,
            word,
            prefix_only=rule.prefix_only,
            exact_only=word in rule.exact_keywords,
        )
        for rule in CATEGORY_RULES
        for word in rule.keywords
    ):
        return None

    item = classify_item(normalized.removeprefix("ค่า"), explicit_type="expense")
    if item is not None:
        return item
    return Classification("expense", fallback_category("expense"), "expense.fee_prefix")

def classify_item(
    text: str,
    *,
    explicit_type: TransactionType | None = None,
) -> Classification | None:
    """Return the strongest compatible category rule, or ``None``.

    An explicit transaction type always wins.  Without one, a higher-priority
    intent phrase (for example ``ขาย``) wins over ordinary category nouns.
    Ties across different categories are left unresolved rather than guessed.
    """

    normalized = re.sub(r"\s+", " ", text.strip().lower())
    if not normalized:
        return None
    if explicit_type is None and _is_undirected_fee(normalized):
        return None

    candidates: list[tuple[int, int, CategoryRule]] = []
    for rule in CATEGORY_RULES:
        if explicit_type is not None and rule.transaction_type != explicit_type:
            continue
        matched = [
            word
            for word in rule.keywords
            if _contains_keyword(
                normalized,
                word,
                prefix_only=rule.prefix_only,
                exact_only=word in rule.exact_keywords,
            )
        ]
        if matched:
            priority = rule.priority
            if rule.transaction_type == "expense" and any(
                _is_leading_expense_context(normalized, word) for word in matched
            ):
                priority = max(priority, 95)
            candidates.append((priority, max(map(len, matched)), rule))

    if not candidates:
        return None

    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
    best_priority, best_length, best_rule = candidates[0]
    if (
        explicit_type is None
        and normalized.startswith("ค่า")
        and best_rule.transaction_type == "income"
    ):
        return None
    tied_categories = {
        rule.category
        for priority, length, rule in candidates
        if priority == best_priority and length == best_length
    }
    if len(tied_categories) > 1:
        return None

    return Classification(
        best_rule.transaction_type,
        best_rule.category,
        best_rule.rule_id,
    )

def fallback_category(transaction_type: TransactionType) -> str:
    return "รายรับอื่นๆ" if transaction_type == "income" else "อื่นๆ"

def categories(transaction_type: TransactionType) -> tuple[str, ...]:
    """Every category the rules can produce for one type, fallback last."""

    names = dict.fromkeys(
        rule.category for rule in CATEGORY_RULES if rule.transaction_type == transaction_type
    )
    names.pop(fallback_category(transaction_type), None)
    return (*names, fallback_category(transaction_type))


def hideable_categories(transaction_type: TransactionType) -> tuple[str, ...]:
    """Defaults a user may hide from the Mini App's pickers: all but the fallback."""

    return categories(transaction_type)[:-1]

__all__ = [
    "CATEGORY_RULES",
    "CategoryRule",
    "Classification",
    "SEMANTIC_ACTION_PHRASES",
    "TransactionType",
    "categories",
    "classify_fee_expense",
    "classify_item",
    "fallback_category",
    "has_supported_item_prefix",
]
