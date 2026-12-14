"""Rule-based Thai command parser for MooToon.

The parser deliberately does not call an LLM.  It accepts an explicit
income/expense verb or a strong deterministic taxonomy match, and leaves
messages unresolved when their type or amount is still ambiguous.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Literal, TypeAlias
from zoneinfo import ZoneInfo

from account_rules import TRANSFER_CATEGORY, account_name_key
from taxonomy import (
    Classification,
    SEMANTIC_ACTION_PHRASES,
    TransactionType,
    classify_fee_expense,
    classify_item,
    fallback_category,
    has_supported_item_prefix,
    normalize_keyword,
)
from typo_match import correct_item_word


BANGKOK = ZoneInfo("Asia/Bangkok")
MONTHLY_SUMMARY_PHRASES = frozenset({"สรุป", "สรุปเดือนนี้", "ดูสรุปเดือนนี้", "รายงานเดือนนี้"})


class CommandKind(str, Enum):
    EXPENSE = "expense"
    INCOME = "income"
    TRANSFER = "transfer"
    ACCOUNTS = "accounts"
    HELP = "help"
    RECENT = "recent"
    MONTHLY_SUMMARY = "monthly_summary"
    DELETE_LATEST = "delete_latest"
    DELETE_ALL = "delete_all"
    EXPORT = "export"
    FEEDBACK = "feedback"
    PROBLEM_REPORT = "problem_report"
    ONBOARDING = "onboarding"
    EDIT_LATEST = "edit_latest"
    SET_SAVINGS_GOAL = "set_savings_goal"
    ADD_SAVINGS = "add_savings"
    SAVINGS_STATUS = "savings_status"
    UNKNOWN = "unknown"
    AMBIGUOUS = "ambiguous"


@dataclass(frozen=True)
class TransactionCommand:
    kind: CommandKind
    amount: Decimal
    category: str
    transaction_date: date
    description: str
    inference_rule: str
    occurred_time: time | None = None
    account_id: int | None = None
    to_account_id: int | None = None
    account_explicit: bool = False


@dataclass(frozen=True)
class EditLatestCommand:
    kind: CommandKind
    transaction_type: TransactionType | Literal["transfer"]
    amount: Decimal
    category: str
    description: str
    transaction_date: date
    explicit_occurred_on: bool
    inference_rule: str
    occurred_time: time | None = None
    account_id: int | None = None
    to_account_id: int | None = None
    account_explicit: bool = False


@dataclass(frozen=True)
class PartialEditLatestCommand:
    kind: CommandKind
    amount: Decimal | None
    transaction_date: date | None
    occurred_time: time | None = None


@dataclass(frozen=True)
class SimpleCommand:
    kind: CommandKind


@dataclass(frozen=True)
class InvalidOnboardingCommand:
    """Recognized onboarding intent with arguments, never financial evidence."""


@dataclass(frozen=True)
class SavingsGoalCommand:
    kind: CommandKind
    amount: Decimal
    description: str


@dataclass(frozen=True)
class SavingsProgressCommand:
    kind: CommandKind
    amount: Decimal


@dataclass(frozen=True)
class UnresolvedCommand:
    kind: CommandKind
    reason: str


@dataclass(frozen=True)
class UnresolvedEditCommand(UnresolvedCommand):
    """An edit-prefixed command that cannot safely replace a transaction."""


@dataclass(frozen=True)
class AccountCommandError(UnresolvedCommand):
    """Account intent must stay outside draft merging and AI inference."""

    choices: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class FeedbackCommand:
    kind: CommandKind
    rating: int
    comment: str | None


class FeedbackError(str, Enum):
    INSTRUCTION = "instruction"
    INVALID_RATING = "invalid_rating"
    COMMENT_TOO_LONG = "comment_too_long"


@dataclass(frozen=True)
class InvalidFeedbackCommand:
    """Recognized feedback intent, never evidence for a financial follow-up."""

    error: FeedbackError


@dataclass(frozen=True)
class ProblemReportCommand:
    kind: CommandKind
    body: str


class ProblemReportError(str, Enum):
    INSTRUCTION = "instruction"
    TOO_LONG = "too_long"


@dataclass(frozen=True)
class InvalidProblemReportCommand:
    """Recognized problem-report intent, never evidence for a financial follow-up."""

    error: ProblemReportError


@dataclass(frozen=True)
class IncompleteCommand:
    transaction_type: TransactionType | None
    amount: Decimal | None
    category: str | None
    transaction_date: date
    description: str | None
    inference_rule: str | None
    occurred_time: time | None = None


@dataclass(frozen=True)
class BatchCommand:
    items: tuple[TransactionCommand, ...]


@dataclass(frozen=True)
class BatchError:
    line_number: int
    line_text: str
    reason: str
    account_choices: tuple[tuple[str, str], ...] = ()


ParsedCommand: TypeAlias = (
    TransactionCommand
    | EditLatestCommand
    | PartialEditLatestCommand
    | IncompleteCommand
    | SimpleCommand
    | SavingsGoalCommand
    | SavingsProgressCommand
    | UnresolvedCommand
    | FeedbackCommand
    | InvalidFeedbackCommand
    | ProblemReportCommand
    | InvalidProblemReportCommand
    | InvalidOnboardingCommand
)


_AMOUNT_PATTERN = r"(?<![\d.])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,2})?(?![\d.])"
_WRITTEN_DATE_PATTERN = r"(?<!\d)(?:\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[/-]\d{1,2}[/-]\d{2,4})(?!\d)"
_RELATIVE_DATES = ("วันนี้", "เมื่อวาน", "เมื่อเช้า")
_THAI_HOURS = {
    "หนึ่ง": 1, "สอง": 2, "สาม": 3, "สี่": 4, "ห้า": 5, "หก": 6,
    "เจ็ด": 7, "แปด": 8, "เก้า": 9, "สิบ": 10, "สิบเอ็ด": 11,
    "สิบสอง": 12,
}
_HOUR_TOKEN = r"(?:\d+|" + "|".join(sorted(_THAI_HOURS, key=len, reverse=True)) + ")"
_CLOCK_PATTERN = re.compile(
    r"(?<![\d.,:+\-−฿])(?P<marked>(?:เวลา|ตอน)\s*)?"
    r"(?P<hour>\d+)\s*(?P<separator>[:.])\s*(?P<minute>\d+)"
    r"(?P<extra>(?:\s*:\s*\d+)*)"
    r"(?P<unit>\s*น\.)?(?!\d|[.,:]\d)"
)
_THAI_CLOCK_PATTERN = re.compile(
    rf"(?:(?:ตอน|เวลา)\s*)?(?:บ่าย\s*(?P<afternoon>{_HOUR_TOKEN})(?:\s*โมง)?"
    rf"|(?<![\d.,:])(?P<night>{_HOUR_TOKEN})\s*ทุ่ม"
    rf"|(?<![^\W\d_])ตี\s*(?P<dawn>{_HOUR_TOKEN})"
    rf"|(?<![\d.,:])(?P<day>{_HOUR_TOKEN})\s*โมง(?P<period>\s*(?:เช้า|เย็น))?)"
    r"(?:\s*(?:(?P<half>ครึ่ง)|(?P<minutes>\d+)\s*นาที))?"
    r"(?![\d.,:])"
)
_CURRENCY_SUFFIX = re.compile(r"^\s*(?:บาท|฿)")
_CLOCK_HINT = re.compile(r"[:.]|บ่าย|ทุ่ม|ตี|โมง")
_UNPARSED_CLOCK = re.compile(r"\d\s*:\s*\d")
_CLOCK_CHATTER = re.compile(
    r"^(?:นัด|เจอกัน|พบกัน|เวลาเจอ|ประชุม)"
    r"|(?:กี่โมง|กี่บาท|เท่าไหร่|เท่าไร|ใช่ไหม|ไหม|หรือเปล่า|[?？])"
    r"\s*(?:ครับ|คะ|ค่ะ)?\s*$"
    r"|\d\s*(?:คน|ชั่วโมง|นาที|ครั้ง)(?![ก-ฮ])"
)
_EXPENSE_WORDS = ("รายจ่าย", "จ่าย", "ซื้อ", "เสีย")
_INCOME_WORDS = ("รายรับ", "ได้รับ", "เงินเข้า", "รับ")
_BOUNDARY_SENSITIVE_COMMANDS = {"รับ", "เสีย", "ได้รับ"}
_LINK_WORDS = ("แล้ว", "และ", "จากนั้น")
_GUARD_SIGNALS = tuple(
    sorted(
        {
            *_EXPENSE_WORDS,
            *_INCOME_WORDS,
            *(phrase for phrases in SEMANTIC_ACTION_PHRASES.values() for phrase in phrases),
            "โบนัส",
            "เงินเดือน",
            "ให้",
        },
        key=len,
        reverse=True,
    )
)
_TRANSACTION_SIGNAL_PATTERN = "(?:" + "|".join(map(re.escape, _GUARD_SIGNALS)) + ")"
_NEGATED_TRANSACTION_PATTERNS = (
    rf"(?:ไม่ได้|ไม่เคย|ไม่){_TRANSACTION_SIGNAL_PATTERN}",
    rf"{_TRANSACTION_SIGNAL_PATTERN}(?:ยัง)?(?:ไม่ได้|ไม่ออก)",
    r"(?:เงินเดือน|โบนัส|รายรับ)(?:ยัง)?ไม่(?:เคย)?(?:เข้า|ได้|ออก)",
    r"ยังไม่ได้",
    r"ยกเลิก",
)
_FUTURE_TRANSACTION_PATTERNS = (
    rf"(?:กำลังจะ|วางแผน|จะ)(?:ไป)?{_TRANSACTION_SIGNAL_PATTERN}",
    r"(?:เงินเดือน|โบนัส|รายรับ)(?:กำลัง)?จะ(?:เข้า|ได้|ออก)",
    r"(?:พรุ่งนี้|มะรืน|สัปดาห์หน้า|เดือนหน้า|ปีหน้า)",
)
_CLAUSE_NEGATED_ACTION_PATTERN = (
    rf"{_TRANSACTION_SIGNAL_PATTERN}.+(?:ยัง)?(?:ไม่ได้|ไม่ออก)"
)

# Text that opens like a command (often a mistyped one) is never an item name, so
# tapping a direction button cannot turn it into a transaction.
_NON_ITEM_PREFIXES = (
    "ลบ",
    "สรุป",
    "ออม",
    "เก็บเงิน",
    "ตั้งเป้า",
    "เป้าหมาย",
    "ส่งออก",
    "แก้ไข",
    "ล่าสุด",
    "รายการล่าสุด",
    "ยืนยัน",
    "เลิกทำ",
    "เริ่มใช้งาน",
    # Denials, plans and wishes the intent guards cannot see without a verb.
    "ไม่",
    "ยังไม่",
    "จะ",
    "กำลังจะ",
    "ว่าจะ",
    "อยาก",
)

# Phase 1C edit prefixes demand whitespace so ordinary items such as "แก้ว 60"
# or "แก้ข้าว 60" are never reinterpreted as edits. "แก้ไข " is matched first.
_EDIT_PREFIX_PATTERN = re.compile(r"^(แก้ไข|แก้)\s+")
_FEEDBACK_PATTERN = re.compile(r"เสนอแนะ(?:\s+(\S+))?(?:\s+([\s\S]*))?")
PROBLEM_REPORT_KEYWORD = "แจ้งปัญหา"
PROBLEM_REPORT_MAX_CHARS = 1000


def _local_date(now: datetime | date | None) -> date:
    if now is None:
        return datetime.now(BANGKOK).date()
    if isinstance(now, datetime):
        if now.tzinfo is None:
            return now.replace(tzinfo=BANGKOK).date()
        return now.astimezone(BANGKOK).date()
    return now


def _amount(raw: str) -> Decimal | None:
    try:
        value = Decimal(raw.replace(",", ""))
    except InvalidOperation:
        return None
    return value if value > 0 else None


def _extract_amount(
    text: str,
    *,
    for_analysis: bool = False,
) -> tuple[Decimal | None, str, int]:
    matches = list(re.finditer(_AMOUNT_PATTERN, text))
    if len(matches) != 1:
        return None, text, len(matches)
    match = matches[0]
    value = _amount(match.group())
    start = match.start()
    end = match.end()
    if for_analysis:
        while start > 0 and _is_analysis_separator(text[start - 1]):
            start -= 1
        while end < len(text) and _is_analysis_separator(text[end]):
            end += 1
        if text.startswith("บาท", end):
            end += len("บาท")
            while end < len(text) and _is_analysis_separator(text[end]):
                end += 1
    cleaned = f"{text[:start]} {text[end:]}"
    if for_analysis:
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return value, cleaned, 1


def _is_analysis_separator(character: str) -> bool:
    return character.isspace() or unicodedata.category(character).startswith("P")


def _normalize_intent_analysis(text: str) -> str:
    normalized = "".join(
        " " if _is_analysis_separator(character) else character
        for character in text
    )
    return re.sub(r"\s+", " ", normalized).strip()


def _invalid_amount_reason(text: str) -> str | None:
    if re.search(rf"(?<![\d/])[-−]\s*{_AMOUNT_PATTERN}", text):
        return "จำนวนเงินต้องมากกว่า 0"
    if re.search(r"(?<!\d)\d+\.\d{3,}(?!\d)", text):
        return "จำนวนเงินมีทศนิยมได้ไม่เกิน 2 ตำแหน่ง"
    if re.search(r"(?<![\d,])\d{1,3},\d{1,2}(?!\d)", text):
        return "รูปแบบจำนวนเงินไม่ถูกต้อง"
    numeric_fragments = re.findall(r"[.,]*\d[\d.,]*", text)
    for fragment in numeric_fragments:
        if ("." in fragment or "," in fragment) and not re.fullmatch(
            _AMOUNT_PATTERN,
            fragment,
        ):
            return "รูปแบบจำนวนเงินไม่ถูกต้อง"
    return None


def _parse_written_date(raw: str) -> date | None:
    try:
        if re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", raw):
            year, month, day = (int(part) for part in raw.split("-"))
        else:
            day, month, year = (int(part) for part in re.split(r"[/-]", raw))
            if 43 <= year < 100:  # Thai 2-digit Buddhist Era, e.g. 3/11/69 -> 2569 -> 2026.
                year += 2500 - 543
            elif year < 43:
                year += 2000
            elif year >= 2400:  # Thai Buddhist Era, e.g. 14/09/2569.
                year -= 543
        return date(year, month, day)
    except (TypeError, ValueError):
        return None


def _extract_date(text: str, today: date) -> tuple[date | None, str, str | None]:
    relative_words = [word for word in _RELATIVE_DATES if word in text]
    written = list(re.finditer(_WRITTEN_DATE_PATTERN, text))
    if len(relative_words) + len(written) > 1:
        return None, text, "พบวันที่มากกว่าหนึ่งค่า"

    if written:
        match = written[0]
        parsed = _parse_written_date(match.group())
        if parsed is None:
            return None, text, "วันที่ไม่ถูกต้อง"
        cleaned = f"{text[:match.start()]} {text[match.end():]}"
        return parsed, cleaned, None

    if relative_words:
        word = relative_words[0]
        parsed = today - timedelta(days=1) if word == "เมื่อวาน" else today
        return parsed, text.replace(word, " ", 1), None

    return today, text, None


def _has_explicit_date(text: str) -> bool:
    return any(word in text for word in _RELATIVE_DATES) or bool(
        re.search(_WRITTEN_DATE_PATTERN, text)
    )


def _clock_number(token: str) -> int:
    # Bound conversion even on inputs with thousands of digits.
    return int(token) if token.isdecimal() and len(token) <= 2 else _THAI_HOURS.get(token, -1)


def _extract_time(text: str) -> tuple[time | None, str, bool]:
    """Return the clock, remaining text and whether a clock token was seen.

    A bare dotted number in clock range (H.MM / HH.MM) has two readings.
    Strip it before looking for money, but assign a clock only when there is
    independent amount evidence. Use ``บาท`` / ``฿`` for a dotted amount in
    clock range, and ``:`` / ``เวลา`` for an explicitly marked clock.
    Invalid or competing clocks cannot supply either component of an amount.
    """

    if not _CLOCK_HINT.search(text):
        return None, text, False
    spans: list[tuple[int, int, time | None, bool]] = []
    for match in _CLOCK_PATTERN.finditer(text):
        hour, minute = (_clock_number(match[name]) for name in ("hour", "minute"))
        clock = time(hour, minute) if 0 <= hour < 24 and 0 <= minute < 60 else None
        if len(match["minute"]) != 2 or match["extra"]:
            clock = None
        bare_dot = match["separator"] == "." and not (match["marked"] or match["unit"])
        if bare_dot and (
            clock is None
            or len(match[0]) != len(match["hour"]) + 1 + len(match["minute"])
            or _CURRENCY_SUFFIX.match(text[match.end():])
            or text[:match.start()].rstrip().endswith("฿")
        ):
            continue
        end = match.end()
        if not bare_dot and text[end:].strip() == ".":
            end = len(text)
        spans.append((match.start(), end, clock, bare_dot))

    for match in _THAI_CLOCK_PATTERN.finditer(text):
        if any(start < match.end() and match.start() < end for start, end, _, _ in spans):
            continue
        form = next(name for name in ("afternoon", "night", "dawn", "day") if match[name])
        hour = _clock_number(match[form])
        minute = _clock_number(match["minutes"]) if match["minutes"] else 30 if match["half"] else 0
        if form == "afternoon" and 1 <= hour <= 5:
            hour += 12
        elif form == "night" and 1 <= hour <= 5:
            hour += 18
        elif form == "dawn" and 1 <= hour <= 5:
            pass
        elif form == "day" and match["period"] and match["period"].strip() == "เย็น":
            hour = hour + 12 if 4 <= hour <= 6 else -1
        elif not (form == "day" and 6 <= hour <= (11 if match["period"] else 12)):
            hour = -1
        clock = time(hour, minute) if hour >= 0 and 0 <= minute < 60 else None
        spans.append((match.start(), match.end(), clock, False))

    if not spans:
        return None, text, False
    cleaned = text
    for start, end, _, _ in sorted(spans, reverse=True):
        cleaned = f"{cleaned[:start]} {cleaned[end:]}"
    if len(spans) != 1:
        return None, cleaned, True
    _, _, clock, bare_dot = spans[0]
    if bare_dot and not re.search(_AMOUNT_PATTERN, cleaned):
        clock = None
    return clock, cleaned, True


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def _expand_numeric_item_aliases(text: str) -> str:
    """Rewrite numeric store names before amount detection.

    ``7-11 50`` contains three digit groups, so without this alias the amount
    guard would reject it as "multiple amounts" instead of recording a 50 baht
    purchase at the shop.  Lookarounds leave full dates such as ``7/11/2026``
    intact.  The alias is lexical only: no amount is inferred.
    """

    return re.sub(r"(?<![\d/-])7\s*[-/]\s*11(?!\s*[-/]|\d)", "เซเว่น", text)


def _display_text(text: str) -> str:
    """Collapse whitespace while preserving the user's item capitalization."""

    return re.sub(r"\s+", " ", text.strip())


def _transaction_intent_rejection(text: str) -> str | None:
    intent_text = re.sub(r"\s+", "", _normalize_intent_analysis(text))
    if any(re.search(pattern, intent_text) for pattern in _NEGATED_TRANSACTION_PATTERNS):
        return "ข้อความนี้เป็นการปฏิเสธ จึงยังไม่บันทึก"

    clauses = re.split("|".join(map(re.escape, _LINK_WORDS)), intent_text)
    if any(re.search(_CLAUSE_NEGATED_ACTION_PATTERN, clause) for clause in clauses):
        return "ข้อความนี้เป็นการปฏิเสธ จึงยังไม่บันทึก"

    if any(re.search(pattern, intent_text) for pattern in _FUTURE_TRANSACTION_PATTERNS):
        return "ข้อความนี้ดูเป็นรายการที่ยังไม่เกิดขึ้น จึงยังไม่บันทึก"
    return None


def _leading_command_word(text: str, words: tuple[str, ...]) -> str | None:
    """Return a leading verb only at a supported command/item boundary."""

    for word in sorted(words, key=len, reverse=True):
        if not text.startswith(word):
            continue
        remainder = text[len(word) :]
        if word not in _BOUNDARY_SENSITIVE_COMMANDS:
            return word
        if (
            not remainder
            or remainder[0].isspace()
            or remainder.startswith(_LINK_WORDS)
            or has_supported_item_prefix(remainder)
        ):
            return word
    return None


def _leading_action_direction(text: str) -> TransactionType | None:
    normalized = re.sub(
        r"^(?:(?:ก็|ไป)\s*|บาท(?:\s+|$))+",
        "",
        text.strip(),
    )
    if _leading_command_word(normalized, _EXPENSE_WORDS):
        return "expense"
    if _leading_command_word(normalized, _INCOME_WORDS):
        return "income"
    for direction, phrases in SEMANTIC_ACTION_PHRASES.items():
        if any(normalized.startswith(phrase) for phrase in phrases):
            return direction
    return None


def _has_linked_direction_conflict(text: str) -> bool:
    clauses = re.split(
        r"(?:แล้ว|และ|จากนั้น)\s*",
        _normalize_intent_analysis(text),
    )
    if len(clauses) < 2:
        return False
    directions = {
        direction
        for clause in clauses
        if (direction := _leading_action_direction(clause)) is not None
    }
    return len(directions) > 1


def _has_unsupported_boundary_sensitive_command_prefix(text: str) -> bool:
    normalized = text.strip()
    if not any(normalized.startswith(word) for word in _BOUNDARY_SENSITIVE_COMMANDS):
        return False
    if _leading_command_word(normalized, tuple(_BOUNDARY_SENSITIVE_COMMANDS)):
        return False
    return not any(
        normalized.startswith(phrase)
        for phrases in SEMANTIC_ACTION_PHRASES.values()
        for phrase in phrases
    )


def _is_unsafe_draft_description(description: str) -> bool:
    """Return whether leftover text is too doubtful to offer as an item name."""

    compact = _normalize_intent_analysis(description.lower()).replace(" ", "")
    if not any(character.isalpha() for character in compact):
        return True
    if compact.startswith(_NON_ITEM_PREFIXES):
        return True
    # Negations without a known transaction verb, e.g. "ตั๋วหนังไม่ได้ใช้".
    return any(word in compact for word in ("ไม่ได้", "ไม่เคย"))


def _strip_transaction_words(text: str, leading_word: str | None = None) -> str:
    text = text.strip()
    text = re.sub(r"^บาท\s*", "", text)
    if leading_word and text.startswith(leading_word):
        text = text[len(leading_word) :]
    text = re.sub(r"\b(?:บาท|หมวด)\b", " ", text)
    cleaned = re.sub(r"\s+", " ", text).strip(" :-")
    cleaned = re.sub(r"^ไป(?:\s+|$)", "", cleaned).strip()
    return re.sub(r"^(?:แล้ว|และ|จากนั้น)\s*", "", cleaned).strip()


def _unresolved(reason: str, *, ambiguous: bool = True) -> UnresolvedCommand:
    return UnresolvedCommand(
        kind=CommandKind.AMBIGUOUS if ambiguous else CommandKind.UNKNOWN,
        reason=reason,
    )


def _unresolved_edit(reason: str) -> UnresolvedEditCommand:
    return UnresolvedEditCommand(CommandKind.AMBIGUOUS, reason)


FOLLOWUP_CONFLICT_REASON = "ข้อมูลนี้ขัดกับรายการที่ค้างไว้ครับ กรุณาส่งข้อมูลที่ขาด หรือพิมพ์ \"ยกเลิก\""

EDIT_MISSING_DETAILS_REASON = "กรุณาระบุข้อมูลใหม่หลังคำว่า \"แก้ไข\" ครับ"
EDIT_INCOMPLETE_REASON = "คำสั่งแก้ไขต้องระบุรายการและจำนวนเงินให้ครบในข้อความเดียวครับ"


def parse_onboarding(text: str) -> SimpleCommand | InvalidOnboardingCommand | None:
    """Recognize only the original keyword or its whitespace-delimited usage."""

    original = text.strip()
    keyword = "เริ่มใช้งาน"
    if original == keyword:
        return SimpleCommand(CommandKind.ONBOARDING)
    if original.startswith(keyword):
        remainder = original[len(keyword):]
        if remainder and remainder[0].isspace():
            return InvalidOnboardingCommand()
    return None


KeywordMatches: TypeAlias = Mapping[str, tuple[str, str]]
Lexicon: TypeAlias = KeywordMatches | Callable[[TransactionType | None], KeywordMatches]
_LEARNED_RULE = "user.keyword"


def _classify_description(
    description: str,
    explicit_type: TransactionType | None,
    lexicon: Lexicon | None,
    *,
    allow_typo: bool = True,
) -> Classification | None:
    plain_item = (
        bool(description)
        and not _is_unsafe_draft_description(description)
        and not any(marker in description for marker in ("?", "？", "เท่าไหร่", "เท่าไร"))
    )
    words = None
    if lexicon is not None and plain_item:
        words = lexicon(explicit_type) if callable(lexicon) else lexicon
        learned = words.get(normalize_keyword(description))
        if learned is not None:
            kind, category = learned
            if kind in ("income", "expense") and (explicit_type is None or explicit_type == kind):
                return Classification(kind, category, _LEARNED_RULE)
    classified = classify_item(description, explicit_type=explicit_type)
    if classified is None and plain_item and allow_typo:
        # Last resort after exact matching: one safe typo fix of the item word.
        # Only the category inference changes; the description stays as typed.
        fixed = correct_item_word(description, explicit_type, words)
        if fixed is not None:
            return Classification(*fixed[:2], fixed[2])
    return classified


def parse_command(
    text: str, now: datetime | date | None = None, *, lexicon: Lexicon | None = None,
    accounts: Mapping[int | None, str] | None = None,
) -> ParsedCommand:
    """Parse one Thai chat message into a typed command.

    Edit prefixes (``แก้ `` / ``แก้ไข ``) are intercepted here and parsed with the
    bounded ``_parse_command_core`` helper so edit parsing never recurses into
    itself.  ``now`` may be a date or datetime for deterministic callers/tests.
    Aware datetimes are converted to Asia/Bangkok; naive datetimes are
    interpreted as Bangkok local time.
    """

    edit_text = text.lstrip()
    edit = _EDIT_PREFIX_PATTERN.match(edit_text)
    body = edit_text[edit.end():] if edit else text
    if body.strip() == "ยอดบัญชี" and edit is None:
        return SimpleCommand(CommandKind.ACCOUNTS)
    account_command = _parse_account_command(body, now, lexicon, accounts) if accounts is not None else None
    if isinstance(account_command, AccountCommandError) and edit:
        return replace(account_command, choices=tuple(
            (label, edit.group() + command) for label, command in account_command.choices
        ))
    if edit and isinstance(account_command, TransactionCommand):
        return EditLatestCommand(
            CommandKind.EDIT_LATEST, account_command.kind.value, account_command.amount,
            account_command.category, account_command.description, account_command.transaction_date,
            _has_explicit_date(body), account_command.inference_rule, account_command.occurred_time,
            account_command.account_id, account_command.to_account_id, True,
        )
    if account_command is not None:
        return account_command
    if edit:
        return _parse_edit_command(edit_text, now, lexicon)
    return _parse_command_core(text, now, lexicon)


def _parse_account_command(
    text: str, now: datetime | date | None, lexicon: Lexicon | None, accounts: Mapping[int | None, str],
) -> TransactionCommand | AccountCommandError | None:
    original = text.strip()
    # Leave stateless command payloads and arbitrary prose with no amount boundary to the core.
    if original.startswith(("เสนอแนะ", "แจ้งปัญหา", "ตั้งเป้า", "ออม ", "เก็บเงิน ")):
        return None
    known = {account_name_key(name): identifier for identifier, name in accounts.items()}
    transfer = re.match(r"^(ย้ายเงิน|โอน)\s*(?=[\d+−-])", original)
    suffix = re.search(r"(?<=\d)\s*(?:บาท\s*)?(เข้า|จาก)\s*(.*)$", original)
    transfer_sides = transfer is not None and (
        transfer[1] == "ย้ายเงิน" or "ไป" in original[transfer.end():]
        or "จาก" in original[transfer.end():]
    )
    if not transfer_sides and suffix is None:
        return None

    def error(reason: str, choices: tuple[tuple[str, str], ...] = ()) -> AccountCommandError:
        return AccountCommandError(CommandKind.AMBIGUOUS, reason, choices)

    if "\n" in original or "\r" in original:
        return error("กรุณาระบุบัญชีและรายการในบรรทัดเดียวกัน")
    if re.search(r"[\x00\ud800-\udfff]", original):
        return error("กรุณาลบอักขระที่ไม่รองรับแล้วส่งใหม่")

    if transfer_sides:
        rest = original[transfer.end():]
        parts = re.fullmatch(r"([\d,.]+)(?=\s|บาท|จาก)\s*(?:บาท\s*)?(?:จาก\s*)?(.+)", rest)
        if parts is None or re.fullmatch(_AMOUNT_PATTERN, parts[1]) is None or (amount := _amount(parts[1])) is None:
            return error("กรุณาระบุจำนวนเงินและบัญชี เช่น โอน 500 จากบัญชีหลักไปเงินเก็บ")
        if amount > Decimal("999999999.99"):
            return error("จำนวนเงินมากเกินไป (ไม่เกิน 999,999,999.99 บาท)")
        destinations = [(parts[2][:match.start()].strip(), parts[2][match.end():].strip())
                        for match in re.finditer("ไป", parts[2])]
        if not destinations:
            return error("กรุณาระบุบัญชีต้นทางและปลายทาง เช่น โอน 500 จากบัญชีหลักไปเงินเก็บ")
        matches = [(account_name_key(source), account_name_key(destination))
                   for source, destination in destinations]
        exact = [(known[source], known[destination]) for source, destination in matches
                 if source in known and destination in known]
        if len(exact) == 1:
            source_id, destination_id = exact[0]
            if source_id == destination_id:
                return error("กรุณาเลือกบัญชีต้นทางและปลายทางคนละบัญชี")
            return TransactionCommand(CommandKind.TRANSFER, amount, TRANSFER_CATEGORY,
                                      _local_date(now), TRANSFER_CATEGORY, "account_transfer",
                                      account_id=source_id, to_account_id=destination_id, account_explicit=True)
        if len(exact) > 1:
            return error("ชื่อบัญชีต้นทางหรือปลายทางยังไม่ชัดเจน กรุณาตรวจสอบชื่อใน Mini App")
        source, destination = next(
            (pair for pair in destinations if any(account_name_key(name) in known for name in pair)),
            destinations[0],
        )
        source_known = account_name_key(source) in known
        peer = source if source_known else destination
        choices = tuple((name, f"โอน {parts[1]} จาก{source if source_known else name}ไป{name if source_known else destination}")
                        for name in accounts.values() if account_name_key(name) != account_name_key(peer))
        return error("หาบัญชีที่ระบุไม่เจอครับ เลือกชื่อบัญชีแล้วลองอีกครั้ง", choices)

    assert suffix is not None
    base = original[:suffix.start()].rstrip()
    marker, raw_name = suffix.groups()
    key = account_name_key(raw_name)
    parsed = _parse_command_core(base, now, lexicon)
    if isinstance(parsed, SimpleCommand):
        return None
    if key not in known:
        return error("หาบัญชีที่ระบุไม่เจอครับ เลือกชื่อบัญชีแล้วลองอีกครั้ง", tuple(
            (name, f"{base} {marker}{name}") for name in accounts.values()
        ))
    if isinstance(parsed, TransactionCommand):
        return replace(parsed, account_id=known[key], account_explicit=True)
    reason = parsed.reason if isinstance(parsed, UnresolvedCommand) else "กรุณาระบุรายการและจำนวนเงินพร้อมชื่อบัญชี"
    return error(reason)


def _parse_partial_edit(remainder: str, now: datetime | date | None) -> ParsedCommand | None:
    """Parse an edit body when it carries only an amount and/or one date."""

    today = _local_date(now)
    normalized = _expand_numeric_item_aliases(_normalize(remainder))
    if intent_rejection := _transaction_intent_rejection(normalized):
        return _unresolved_edit(intent_rejection)

    has_date = _has_explicit_date(normalized)
    parsed_date, without_date, date_error = _extract_date(normalized, today)
    if date_error is not None:
        return _unresolved_edit(date_error)

    occurred_time, without_time, _ = _extract_time(without_date)
    if _UNPARSED_CLOCK.search(without_time):
        return _unresolved_edit("รูปแบบเวลาไม่ถูกต้อง")
    if invalid_reason := _invalid_amount_reason(without_time):
        return _unresolved_edit(invalid_reason)

    amount, without_amount, count = _extract_amount(without_time)
    if count > 1:
        return _unresolved_edit("พบจำนวนเงินมากกว่าหนึ่งค่า")
    if count == 1 and amount is None:
        return _unresolved_edit("จำนวนเงินต้องมากกว่า 0")
    if count == 1:
        assert amount is not None
        if len(str(int(amount))) > 9:
            return _unresolved_edit("รูปแบบจำนวนเงินไม่ถูกต้อง")

    leftover = re.sub(r"\bบาท\b", " ", without_amount).strip()
    if leftover:
        return None
    if count == 0 and not has_date and occurred_time is None:
        return None

    if has_date:
        assert parsed_date is not None
        if parsed_date > today or parsed_date < date(2000, 1, 1):
            return _unresolved_edit("วันที่ไม่ถูกต้อง")
        target_date: date | None = parsed_date
    else:
        target_date = None

    return PartialEditLatestCommand(
        CommandKind.EDIT_LATEST,
        amount if count == 1 else None,
        target_date,
        occurred_time,
    )


def _parse_edit_command(
    text: str, now: datetime | date | None, lexicon: Lexicon | None,
) -> ParsedCommand:
    """Build an ``EditLatestCommand`` or ``PartialEditLatestCommand`` from a validated edit prefix."""

    match = _EDIT_PREFIX_PATTERN.match(text)
    assert match is not None
    remainder = text[match.end() :].strip()
    if not remainder:
        return _unresolved_edit(EDIT_MISSING_DETAILS_REASON)

    partial = _parse_partial_edit(remainder, now)
    if partial is not None:
        return partial

    evidence = _parse_command_core(remainder, now, lexicon)
    if isinstance(evidence, UnresolvedCommand):
        return _unresolved_edit(evidence.reason)
    if (
        isinstance(evidence, IncompleteCommand)
        and evidence.transaction_type is None
        and evidence.amount is not None
        and evidence.description is not None
    ):
        # An edit never becomes a draft; only the direction is missing here.
        return _unresolved_edit("กรุณาระบุว่าเป็นรายรับหรือรายจ่าย")
    if not isinstance(evidence, TransactionCommand):
        return _unresolved_edit(EDIT_INCOMPLETE_REASON)

    transaction_type: TransactionType = (
        "income" if evidence.kind == CommandKind.INCOME else "expense"
    )
    return EditLatestCommand(
        CommandKind.EDIT_LATEST,
        transaction_type,
        evidence.amount,
        evidence.category,
        evidence.description,
        evidence.transaction_date,
        _has_explicit_date(remainder),
        evidence.inference_rule,
        evidence.occurred_time,
    )


def _parse_feedback(text: str) -> FeedbackCommand | InvalidFeedbackCommand:
    """Capture the original remainder without collapsing internal whitespace."""

    match = _FEEDBACK_PATTERN.fullmatch(text)
    if match is None:
        return InvalidFeedbackCommand(FeedbackError.INVALID_RATING)
    rating_token, remainder = match.groups()
    if rating_token is None:
        return InvalidFeedbackCommand(FeedbackError.INSTRUCTION)
    if re.fullmatch(r"[1-5]", rating_token) is None:
        return InvalidFeedbackCommand(FeedbackError.INVALID_RATING)
    comment = remainder.strip() if remainder is not None else None
    if comment is not None and len(comment) > 1000:
        return InvalidFeedbackCommand(FeedbackError.COMMENT_TOO_LONG)
    return FeedbackCommand(CommandKind.FEEDBACK, int(rating_token), comment or None)


def parse_problem_report(
    text: str,
) -> ProblemReportCommand | InvalidProblemReportCommand | None:
    """Recognize ``แจ้งปัญหา <ข้อความ>``; ``None`` when the intent is absent.

    The whole leading prefix is reserved: a missing whitespace separator
    (``แจ้งปัญหาใหม่``, ``แจ้งปัญหา50``) or an empty body returns the
    instruction result, never falling through to financial parsing.  The body
    keeps its internal whitespace and is measured with ``len()`` after the
    surrounding whitespace is stripped; over-limit bodies are rejected, never
    truncated.  The keyword in the middle of a message is not a trigger.
    """

    original = text.strip()
    if not original.startswith(PROBLEM_REPORT_KEYWORD):
        return None
    remainder = original[len(PROBLEM_REPORT_KEYWORD) :]
    if not remainder or not remainder[0].isspace():
        return InvalidProblemReportCommand(ProblemReportError.INSTRUCTION)
    body = remainder.strip()
    if not body:
        return InvalidProblemReportCommand(ProblemReportError.INSTRUCTION)
    if len(body) > PROBLEM_REPORT_MAX_CHARS:
        return InvalidProblemReportCommand(ProblemReportError.TOO_LONG)
    return ProblemReportCommand(CommandKind.PROBLEM_REPORT, body)


def _parse_command_core(
    text: str, now: datetime | date | None, lexicon: Lexicon | None,
) -> ParsedCommand:
    """Parse one Thai chat message into a typed command.

    ``now`` may be a date or datetime for deterministic callers/tests. Aware
    datetimes are converted to Asia/Bangkok; naive datetimes are interpreted as
    Bangkok local time.
    """

    onboarding = parse_onboarding(text)
    if onboarding is not None:
        return onboarding

    original = text.strip()
    # Even malformed syntax under this exact intent must not become a transaction.
    if original.startswith("เสนอแนะ"):
        return _parse_feedback(original)
    report = parse_problem_report(original)
    if report is not None:
        return report

    normalized = _expand_numeric_item_aliases(_normalize(text))
    display_text = _expand_numeric_item_aliases(_display_text(text))
    if not normalized:
        return _unresolved("ไม่มีข้อความให้ประมวลผล", ambiguous=False)

    # Specific commands must be checked before their shorter words (for
    # example, ลบล่าสุด contains ล่าสุด).
    if normalized == "ส่งออกข้อมูล":
        return SimpleCommand(CommandKind.EXPORT)
    if normalized in {"ลบข้อมูลทั้งหมด"}:
        return SimpleCommand(CommandKind.DELETE_ALL)
    if normalized in {"ลบล่าสุด", "ลบรายการล่าสุด"}:
        return SimpleCommand(CommandKind.DELETE_LATEST)
    if normalized in {"ล่าสุด", "รายการล่าสุด", "ดูรายการล่าสุด"}:
        return SimpleCommand(CommandKind.RECENT)
    if normalized in MONTHLY_SUMMARY_PHRASES:
        return SimpleCommand(CommandKind.MONTHLY_SUMMARY)
    if normalized.startswith("สรุป"):
        return _unresolved("คำสั่งสรุปมีคำต่อท้าย", ambiguous=False)
    if normalized in {"ช่วยเหลือ", "ช่วยด้วย", "วิธีใช้", "help", "เมนู"}:
        return SimpleCommand(CommandKind.HELP)
    if normalized in {"เป้าหมาย", "เป้าหมายการออม", "ดูเป้าหมาย"}:
        return SimpleCommand(CommandKind.SAVINGS_STATUS)

    if normalized.startswith(("ตั้งเป้า ", "ตั้งเป้าหมาย ")):
        body = re.sub(r"^ตั้งเป้า(?:หมาย)?\s+", "", normalized)
        if invalid_reason := _invalid_amount_reason(body):
            return _unresolved(invalid_reason)
        amount, remainder, count = _extract_amount(body)
        if count > 1:
            return _unresolved("พบจำนวนเงินมากกว่าหนึ่งค่า")
        if count == 0 or amount is None:
            return _unresolved("กรุณาระบุจำนวนเงินของเป้าหมาย")
        description = re.sub(r"\bบาท\b", " ", remainder).strip(" :-")
        if len(description) > 200:
            return _unresolved("ชื่อเป้าหมายยาวเกิน 200 ตัวอักษร")
        return SavingsGoalCommand(CommandKind.SET_SAVINGS_GOAL, amount, description)

    if normalized.startswith(("ออม ", "เก็บเงิน ")):
        body = re.sub(r"^(?:ออม|เก็บเงิน)\s+", "", normalized)
        if invalid_reason := _invalid_amount_reason(body):
            return _unresolved(invalid_reason)
        amount, remainder, count = _extract_amount(body)
        if count > 1:
            return _unresolved("พบจำนวนเงินมากกว่าหนึ่งค่า")
        if count == 0 or amount is None:
            return _unresolved("กรุณาระบุจำนวนเงินที่ออม")
        if re.sub(r"\bบาท\b", " ", remainder).strip(" :-"):
            return _unresolved("คำสั่งเพิ่มเงินออมมีข้อมูลที่ไม่รู้จัก")
        return SavingsProgressCommand(CommandKind.ADD_SAVINGS, amount)

    if intent_rejection := _transaction_intent_rejection(normalized):
        return _unresolved(intent_rejection)

    transaction_date, without_date, date_error = _extract_date(
        normalized, _local_date(now)
    )
    if date_error:
        return _unresolved(date_error)
    _, display_without_date, _ = _extract_date(
        display_text,
        _local_date(now),
    )

    occurred_time, without_time, has_clock = _extract_time(without_date)
    if has_clock and len(original.splitlines()) > 1:
        # A batch parses its lines separately. In the single-command fallback,
        # only a date-only header may supply context to a clock-bearing line.
        lines = [line for line in original.splitlines() if line.strip()]
        if len(lines) > 1 and not (
            len(lines) == 2 and _try_parse_date_header(lines[0], _local_date(now))[0]
        ):
            return _unresolved("กรุณาระบุเวลาและรายการในบรรทัดเดียวกัน")
    if _UNPARSED_CLOCK.search(without_time):
        return _unresolved("รูปแบบเวลาไม่ถูกต้อง")
    _, display_without_time, _ = _extract_time(display_without_date)
    if invalid_reason := _invalid_amount_reason(without_time):
        return _unresolved(invalid_reason)

    amount, _, count = _extract_amount(without_time)
    _, intent_without_amount, _ = _extract_amount(
        without_time,
        for_analysis=True,
    )
    _, display_without_amount, _ = _extract_amount(display_without_time)
    if count > 1:
        return _unresolved("พบจำนวนเงินมากกว่าหนึ่งค่า")
    if count == 1 and amount is None:
        return _unresolved("จำนวนเงินต้องมากกว่า 0")
    if intent_rejection := _transaction_intent_rejection(intent_without_amount):
        return _unresolved(intent_rejection)
    command_text = (
        intent_without_amount.strip() if count == 1 else without_time.strip()
    )
    command_text = re.sub(r"^บาท\s*", "", command_text)
    expense_word = _leading_command_word(command_text, _EXPENSE_WORDS)
    income_word = _leading_command_word(command_text, _INCOME_WORDS)
    expense = expense_word is not None
    income = income_word is not None
    if _has_linked_direction_conflict(command_text):
        return _unresolved("พบทั้งรายรับและรายจ่ายในข้อความเดียวกัน")
    if _has_unsupported_boundary_sensitive_command_prefix(command_text):
        return _unresolved("กรุณาระบุว่าเป็นรายรับหรือรายจ่าย")
    explicit_type: TransactionType | None = None
    if expense:
        explicit_type = "expense"
    elif income:
        explicit_type = "income"

    if has_clock and (
        _CLOCK_CHATTER.search(without_time.strip())
        or _CLOCK_CHATTER.search(command_text)
    ):
        return _unresolved("ข้อความนี้ไม่ชัดเจนว่าเป็นรายการที่เกิดขึ้นแล้ว")

    if count == 0:
        item_without_command = _strip_transaction_words(
            display_without_time,
            expense_word or income_word,
        )
        # No amount yet: never open a draft from a typo-corrected word alone.
        semantic = _classify_description(
            item_without_command, explicit_type, lexicon, allow_typo=False,
        )
        if expense or income or semantic is not None:
            item_label = item_without_command.strip(" :-")
            if len(item_label) > 500:
                return _unresolved("ชื่อรายการยาวเกิน 500 ตัวอักษร")
            transaction_type = (
                explicit_type if explicit_type is not None else semantic.transaction_type
            )
            category = (
                semantic.category
                if semantic is not None
                else fallback_category(transaction_type)
            )
            rule = (
                f"explicit.{expense_word or income_word}"
                if explicit_type is not None
                else semantic.rule_id
            )
            assert transaction_date is not None
            return IncompleteCommand(
                transaction_type,
                None,
                category,
                transaction_date,
                item_label or None,
                rule,
                occurred_time,
            )
        return _unresolved("ไม่รู้จักคำสั่ง", ambiguous=False)
    leading_word = expense_word or income_word
    description = _strip_transaction_words(display_without_amount, leading_word)

    semantic = _classify_description(description, explicit_type, lexicon)
    if (
        explicit_type is None
        and semantic is None
        and not _is_unsafe_draft_description(description)
    ):
        # Only with an amount: "ค่า..." chatter alone never opens a draft.
        semantic = classify_fee_expense(description)
    if (
        explicit_type is None
        and semantic is not None
        and (
            _is_unsafe_draft_description(description)
            or any(word in description for word in ("เท่าไหร่", "เท่าไร"))
        )
    ):
        # A known item alone never outweighs a command-like opening, a denial
        # or a question (e.g. "ลบ ข้าว 50", "ค่าขนมเท่าไหร่ 50"): ask, never guess.
        return _unresolved("กรุณาระบุว่าเป็นรายรับหรือรายจ่าย")
    if explicit_type is None and semantic is None:
        # Neither a verb nor the taxonomy gives a direction: keep what was typed
        # in a draft and ask, never guess.
        if description:
            if _is_unsafe_draft_description(description):
                return _unresolved("กรุณาระบุว่าเป็นรายรับหรือรายจ่าย")
            if len(description) > 500:
                return _unresolved("ชื่อรายการยาวเกิน 500 ตัวอักษร")
        assert transaction_date is not None
        return IncompleteCommand(
            None,
            amount,
            None,
            transaction_date,
            description or None,
            None,
            occurred_time,
        )

    transaction_type: TransactionType = (
        explicit_type if explicit_type is not None else semantic.transaction_type
    )
    category = (
        semantic.category
        if semantic is not None
        else fallback_category(transaction_type)
    )
    if len(category) > 100:
        return _unresolved("ชื่อหมวดยาวเกิน 100 ตัวอักษร")
    if len(description) > 500:
        return _unresolved("ชื่อรายการยาวเกิน 500 ตัวอักษร")
    kind = (
        CommandKind.EXPENSE
        if transaction_type == "expense"
        else CommandKind.INCOME
    )
    inference_rule = (
        f"explicit.{leading_word}"
        if explicit_type is not None
        else semantic.rule_id
    )
    assert transaction_date is not None
    return TransactionCommand(
        kind,
        amount,
        category,
        transaction_date,
        description or "ไม่ระบุรายการ",
        inference_rule,
        occurred_time,
    )


def parse_followup(
    draft: IncompleteCommand,
    text: str,
    *,
    now: datetime | date,
    lexicon: Lexicon | None = None,
) -> TransactionCommand | IncompleteCommand | UnresolvedCommand:
    """Safety-check and merge structured evidence into an incomplete transaction."""

    evidence = parse_command(text, now=now, lexicon=lexicon)
    if isinstance(
        evidence,
        (
            SimpleCommand, SavingsGoalCommand, SavingsProgressCommand, EditLatestCommand,
            PartialEditLatestCommand, FeedbackCommand, InvalidFeedbackCommand,
            ProblemReportCommand, InvalidProblemReportCommand,
            InvalidOnboardingCommand,
        ),
    ):
        return _unresolved("ยังไม่มีข้อมูลธุรกรรมที่ใช้เติมรายการ")
    if isinstance(evidence, UnresolvedCommand):
        # A clock alone is not a transaction, but can fill an existing draft.
        # Reuse only the independently parsed fields, never concatenate text.
        normalized = _normalize(text)
        evidence_date, remainder, date_error = _extract_date(normalized, _local_date(now))
        clock, leftover, _ = _extract_time(remainder)
        if (
            type(evidence) is not UnresolvedCommand
            or date_error is not None
            or clock is None
            or leftover.strip()
            or len(text.splitlines()) > 1
        ):
            return evidence
        assert evidence_date is not None
        evidence = IncompleteCommand(None, None, None, evidence_date, None, None, clock)

    if isinstance(evidence, TransactionCommand):
        evidence_type: TransactionType = evidence.kind.value
        evidence_amount = evidence.amount
        evidence_category: str | None = evidence.category
        evidence_description = (
            None if evidence.description == "ไม่ระบุรายการ" else evidence.description
        )
        evidence_rule: str | None = evidence.inference_rule
        evidence_date = evidence.transaction_date
    else:
        evidence_type = evidence.transaction_type
        evidence_amount = evidence.amount
        evidence_category = evidence.category
        evidence_description = evidence.description
        evidence_rule = evidence.inference_rule
        evidence_date = evidence.transaction_date

    if _has_explicit_date(text) and evidence_date != draft.transaction_date:
        return _unresolved(FOLLOWUP_CONFLICT_REASON)
    evidence_time = evidence.occurred_time
    if (
        draft.occurred_time is not None
        and evidence_time is not None
        and draft.occurred_time != evidence_time
    ):
        return _unresolved(FOLLOWUP_CONFLICT_REASON)
    draft_explicit = (draft.inference_rule or "").startswith("explicit.")
    evidence_explicit = (evidence_rule or "").startswith("explicit.")
    replaces_learned_type = (
        draft.inference_rule == _LEARNED_RULE and evidence_explicit
        and draft.transaction_type != evidence_type
    )
    if (
        draft.transaction_type is not None
        and evidence_type is not None
        and draft.transaction_type != evidence_type
        and not (draft_explicit and not evidence_explicit)
        and not replaces_learned_type
    ):
        return _unresolved(FOLLOWUP_CONFLICT_REASON)
    if (
        draft.amount is not None
        and evidence_amount is not None
        and draft.amount != evidence_amount
    ):
        return _unresolved(FOLLOWUP_CONFLICT_REASON)
    if (
        draft.description is not None
        and evidence_description is not None
        and draft.description != evidence_description
    ):
        return _unresolved(FOLLOWUP_CONFLICT_REASON)

    transaction_type = evidence_type if replaces_learned_type else draft.transaction_type or evidence_type
    amount = draft.amount or evidence_amount
    description = draft.description or evidence_description
    occurred_time = draft.occurred_time or evidence_time
    changed = (
        transaction_type != draft.transaction_type
        or amount != draft.amount
        or description != draft.description
        or occurred_time != draft.occurred_time
    )
    if not changed:
        return _unresolved("ยังไม่มีข้อมูลใหม่ที่ใช้เติมรายการ")

    # Reuse a category only if its evidence agrees with the final direction.
    # Preserve legacy merging when there was no conflicting learned evidence.
    if replaces_learned_type:
        category, inference_rule = evidence_category, evidence_rule
    elif evidence_rule == _LEARNED_RULE and evidence_type != transaction_type:
        category, inference_rule = draft.category, draft.inference_rule
    else:
        category = draft.category or evidence_category
        inference_rule = draft.inference_rule or evidence_rule
    if transaction_type is not None and description:
        classification = _classify_description(description, transaction_type, lexicon)
        if classification is not None:
            category = classification.category
            inference_rule = inference_rule or classification.rule_id
    if transaction_type is not None and category is None:
        category = fallback_category(transaction_type)

    if transaction_type is None or amount is None:
        return IncompleteCommand(
            transaction_type,
            amount,
            category,
            draft.transaction_date,
            description,
            inference_rule,
            occurred_time,
        )

    kind = (
        CommandKind.EXPENSE if transaction_type == "expense" else CommandKind.INCOME
    )
    return TransactionCommand(
        kind,
        amount,
        category or fallback_category(transaction_type),
        draft.transaction_date,
        description or "ไม่ระบุรายการ",
        inference_rule or "followup.explicit_direction",
        occurred_time,
    )


_MAX_BATCH_ITEMS = 20


def _starts_with_legacy_prefix(text: str) -> bool:
    if _EDIT_PREFIX_PATTERN.match(text) is not None or text in ("แก้", "แก้ไข"):
        return True
    if text.startswith("เสนอแนะ"):
        return True
    if parse_problem_report(text) is not None:
        return True
    return parse_onboarding(text) is not None


def _try_parse_date_header(text: str, today: date) -> tuple[bool, date | None, str | None]:
    """Return ``(is_date_only, parsed_date, error_reason)`` for the first line."""

    normalized = _expand_numeric_item_aliases(_normalize(text))
    if not _has_explicit_date(normalized):
        return False, None, None
    parsed_date, without_date, date_error = _extract_date(normalized, today)
    if date_error is not None:
        remainder = re.sub("|".join(_RELATIVE_DATES), " ", normalized)
        remainder = re.sub(_WRITTEN_DATE_PATTERN, " ", remainder).strip()
        if not remainder:
            return True, None, date_error
        return False, None, None
    if without_date.strip():
        return False, None, None
    assert parsed_date is not None
    return True, parsed_date, None


def _line_batch_evidence(text: str, today: date) -> tuple[bool, bool]:
    """Return ``(has_amount_attempt, has_both_item_and_amount)`` for batch detection."""

    normalized = _expand_numeric_item_aliases(_normalize(text))
    _, without_date, date_error = _extract_date(normalized, today)
    target = normalized if date_error is not None else without_date
    _, target, _ = _extract_time(target)

    invalid_reason = _invalid_amount_reason(target)
    _, without_amount, count = _extract_amount(target)
    has_amount = count >= 1 or invalid_reason is not None
    if not has_amount:
        return False, False

    if count >= 1:
        leftover = re.sub(r"\bบาท\b", " ", without_amount).strip()
    else:
        leftover = re.sub(r"[-−.,\d]+", " ", target)
        leftover = re.sub(r"\bบาท\b", " ", leftover).strip()
    has_item = any(ch.isalpha() for ch in leftover)
    return True, has_item


def _batch_incomplete_reason(command: IncompleteCommand) -> str:
    if command.amount is None:
        return "ไม่รู้จักคำสั่ง"
    if command.transaction_type is None:
        return "กรุณาระบุว่าเป็นรายรับหรือรายจ่าย"
    return "ไม่รู้จักคำสั่ง"


def parse_batch(
    text: str,
    now: datetime | date | None = None,
    *,
    lexicon: Lexicon | None = None,
    accounts: Mapping[int | None, str] | None = None,
) -> BatchCommand | BatchError | None:
    """Parse a multi-line message into an atomic batch, or return ``None`` for legacy handling."""

    raw_lines = re.split(r"\r\n|\r|\n", text)
    non_blank: list[tuple[int, str]] = [
        (idx, stripped)
        for idx, line in enumerate(raw_lines, start=1)
        if (stripped := line.strip())
    ]
    if len(non_blank) < 2:
        return None

    first_line_num, first_line_text = non_blank[0]
    if _starts_with_legacy_prefix(first_line_text):
        return None

    today = _local_date(now)
    is_header, header_date, header_error = _try_parse_date_header(first_line_text, today)
    body_lines = non_blank[1:] if is_header else non_blank
    if len(body_lines) < 2:
        return None

    amount_line_count = 0
    any_item_plus_amount = False
    for _, body_text in body_lines:
        has_amt, has_both = _line_batch_evidence(body_text, today)
        if has_amt:
            amount_line_count += 1
        if has_both:
            any_item_plus_amount = True

    if not (amount_line_count >= 2 or any_item_plus_amount):
        return None

    if is_header and header_error is not None:
        return BatchError(first_line_num, first_line_text, header_error)

    if len(body_lines) > _MAX_BATCH_ITEMS:
        over_num, over_text = body_lines[_MAX_BATCH_ITEMS]
        return BatchError(over_num, over_text, "ไม่รู้จักคำสั่ง")

    items: list[TransactionCommand] = []
    for line_num, line_text in body_lines:
        if is_header:
            normalized_line = _expand_numeric_item_aliases(_normalize(line_text))
            if _has_explicit_date(normalized_line):
                return BatchError(line_num, line_text, "พบวันที่มากกว่าหนึ่งค่า")

        parsed = parse_command(line_text, now=now, lexicon=lexicon, accounts=accounts)
        if isinstance(parsed, TransactionCommand):
            if len(parsed.description) > 500:
                return BatchError(line_num, line_text, "ชื่อรายการยาวเกิน 500 ตัวอักษร")
            if is_header:
                assert header_date is not None
                parsed = replace(parsed, transaction_date=header_date)
            items.append(parsed)
            continue

        if isinstance(parsed, AccountCommandError):
            choices = tuple(
                (label, "\n".join(raw_lines[:line_num - 1] + [replacement] + raw_lines[line_num:]))
                for label, replacement in parsed.choices
            )
            return BatchError(line_num, line_text, parsed.reason, choices)
        if isinstance(parsed, UnresolvedCommand):
            return BatchError(line_num, line_text, parsed.reason)
        if isinstance(parsed, IncompleteCommand):
            return BatchError(line_num, line_text, _batch_incomplete_reason(parsed))
        return BatchError(line_num, line_text, "ไม่รู้จักคำสั่ง")

    return BatchCommand(tuple(items))


__all__ = [
    "BatchCommand",
    "BatchError",
    "CommandKind",
    "EDIT_INCOMPLETE_REASON",
    "EDIT_MISSING_DETAILS_REASON",
    "EditLatestCommand",
    "FOLLOWUP_CONFLICT_REASON",
    "FeedbackCommand",
    "FeedbackError",
    "IncompleteCommand",
    "InvalidFeedbackCommand",
    "InvalidOnboardingCommand",
    "InvalidProblemReportCommand",
    "PROBLEM_REPORT_MAX_CHARS",
    "ParsedCommand",
    "PartialEditLatestCommand",
    "ProblemReportCommand",
    "ProblemReportError",
    "SavingsGoalCommand",
    "SavingsProgressCommand",
    "SimpleCommand",
    "TransactionCommand",
    "UnresolvedCommand",
    "UnresolvedEditCommand",
    "parse_batch",
    "parse_command",
    "parse_followup",
    "parse_onboarding",
    "parse_problem_report",
]
