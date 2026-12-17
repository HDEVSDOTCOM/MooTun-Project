"""Repository operations for transactions and savings goals.

User operations are scoped by ``line_user_id``. Export downloads instead use a
hashed capability joined to its owner's transactions in one SQL statement.
"""

from __future__ import annotations

import json
import re
import secrets
import unicodedata
from calendar import monthrange
from collections.abc import Collection, Mapping
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from enum import Enum
from hashlib import sha256
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import case, delete, func, insert, literal, or_, select, text, union_all, update
from sqlalchemy.dialects.postgresql import dialect as postgresql_dialect
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased, with_expression

from account_rules import (
    ACCOUNT_KINDS, ACCOUNT_OMITTED, MAIN_ACCOUNT_NAME, TRANSFER_CATEGORY, AccountSelection, account_name_key,
)

from category_style import DEFAULT_STYLE, HUE_KEYS, ICON_KEYS, CategoryStyles
from database import init_db, session_scope
from pilot_metrics import delete_events_for_user as delete_pilot_events_for_user
import sheet_store
from models import (
    Account,
    AiConsent,
    AiConsentPrompt,
    AiUsage,
    AiUsageMonthly,
    ExportToken,
    HiddenDefaultCategory,
    OnboardingProfile,
    PendingAction,
    PendingTransaction,
    ProblemReport,
    ProcessedWebhookEvent,
    SavingsGoal,
    Transaction,
    UserCategory,
    UserFeedback,
    UserKeyword,
)
from parser import MONTHLY_SUMMARY_PHRASES
from taxonomy import categories, fallback_category, hideable_categories, normalize_keyword
from typo_match import PROTECTED_WORDS

MAX_USER_KEYWORDS = 500
MAX_USER_CATEGORIES = 30
MAX_CATEGORY_KEYWORDS = 20
MAX_CATEGORY_TEXT_CHARS = 40
_DEFAULT_CATEGORY_NAMES = frozenset(map(normalize_keyword, DEFAULT_STYLE))
_RESERVED_CATEGORY_KEYWORDS = PROTECTED_WORDS | MONTHLY_SUMMARY_PHRASES | {
    "ลบรายการล่าสุด", "ดูรายการล่าสุด", "เป้าหมายการออม", "ดูเป้าหมาย",
    "ตั้งเป้าหมาย", "ส่งออก", "เลิกทำ",
}
_CATEGORY_NUMBER = re.compile(r"[+\-−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:[.,]\d+)?")
PROBLEM_REPORT_MAX_CHARS = 1000
PROBLEM_REPORT_LIST_LIMIT = 100


MoneyInput = Decimal | int | str
PENDING_TRANSACTION_TTL = timedelta(hours=1)
PENDING_ACTION_TTL = timedelta(minutes=10)
CONFIRM_DELETE_TTL = timedelta(minutes=10)
CONFIRM_DELETE_ALL_TTL = timedelta(minutes=10)
WEB_CONFIRM_DELETE_ALL_TTL = timedelta(minutes=2)
UNDO_DELETE_TTL = timedelta(minutes=10)
EXPORT_TOKEN_TTL = timedelta(minutes=10)
PROCESSED_WEBHOOK_TTL_DAYS = 14
MAX_BIGINT = 9_223_372_036_854_775_807
BANGKOK = ZoneInfo("Asia/Bangkok")

# ``PendingAction.target_transaction_id`` is a non-nullable INTEGER with no
# positive-only constraint.  Delete-all has no single target, so it uses this
# reserved sentinel.  SQLite/Postgres auto-increment IDs start at 1, leaving 0
# permanently safe and avoiding an ``ALTER COLUMN`` rebuild.
DELETE_ALL_TARGET_SENTINEL = 0

# Delete-all is confirmable only on the channel that asked for it: a chat
# "ยืนยัน" must never execute a wipe the user started (and was prompted for) in
# the Mini App.  Both types are discarded by the same unrelated mutations.
CHAT_DELETE_ALL_ACTION = "confirm_delete_all"
WEB_DELETE_ALL_ACTION = "web_delete_all"
DELETE_ALL_ACTION_TYPES = frozenset({CHAT_DELETE_ALL_ACTION, WEB_DELETE_ALL_ACTION})

# Phase 4B: an AI-read transaction waiting for the user's [บันทึก].  It lives in
# the single pending_actions slot (not pending_transactions, which is the chat
# follow-up draft parse_followup completes) and is confirmable ONLY by its own
# postback via ``confirm_ai_proposal`` -- never by the chat word "ยืนยัน".
AI_PROPOSAL_ACTION = "confirm_ai_tx"
AI_PROPOSAL_TTL = timedelta(minutes=10)
AI_PROPOSAL_TARGET_SENTINEL = 0


class PendingTransactionConflictError(RuntimeError):
    """A pending draft changed while the current operation was in progress."""


class PendingActionConflictError(RuntimeError):
    """A pending action changed while the current operation was in progress."""


class PendingActionState(str, Enum):
    ACTIVE = "active"
    EXPIRED_CLEANED = "expired_cleaned"
    ABSENT = "absent"


class RestoreOutcome(str, Enum):
    RESTORED = "restored"
    ID_COLLISION = "id_collision"


class DeleteOutcome(str, Enum):
    DELETED = "deleted"
    NOT_FOUND = "not_found"


@dataclass(frozen=True)
class PendingActionResult:
    state: PendingActionState
    action: PendingAction | None = None
    action_type: str | None = None


@dataclass(frozen=True)
class RestoreResult:
    outcome: RestoreOutcome
    transaction: Transaction | None = None


@dataclass(frozen=True)
class DeleteWithUndoResult:
    outcome: DeleteOutcome
    transaction: Transaction | None = None
    action_id: str | None = None


@dataclass(frozen=True)
class PurgeResult:
    webhook_events_deleted: int
    export_tokens_deleted: int
    webhook_caches_cleared: int


@dataclass(frozen=True)
class UserDataSummary:
    """Everything the delete-all feature must account for, per user."""

    transaction_count: int
    has_savings_goal: bool
    has_pending_transaction: bool
    has_pending_action: bool
    has_live_export_token: bool
    has_feedback: bool
    has_problem_reports: bool = False
    has_keywords: bool = False
    has_ai_data: bool = False
    has_categories: bool = False
    has_accounts: bool = False
    has_onboarding: bool = False
    has_sheet_link: bool = False

    @property
    def has_any_data(self) -> bool:
        return (
            self.transaction_count > 0
            or self.has_savings_goal
            or self.has_pending_transaction
            or self.has_pending_action
            or self.has_live_export_token
            or self.has_feedback
            or self.has_problem_reports
            or self.has_keywords
            or self.has_ai_data
            or self.has_categories
            or self.has_accounts
            or self.has_onboarding
            or self.has_sheet_link
        )


def baht_to_satang(amount: MoneyInput) -> int:
    """Convert baht to satang without any floating-point arithmetic."""

    if isinstance(amount, bool) or isinstance(amount, float):
        raise TypeError("amount must be Decimal, int, or a decimal string")
    try:
        value = Decimal(amount)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("amount must be a valid number") from exc
    if not value.is_finite() or value <= 0:
        raise ValueError("amount must be greater than zero")
    satang = value * 100
    if satang != satang.to_integral_value():
        raise ValueError("amount cannot have more than two decimal places")
    return int(satang)


def _validate_user_id(line_user_id: str) -> str:
    value = line_user_id.strip()
    if not value:
        raise ValueError("line_user_id is required")
    return value


def _session_context(session: Session | None):
    return nullcontext(session) if session is not None else session_scope()


def _lock_keyword_writes(db: Session, user_id: str) -> str:
    dialect = db.get_bind().dialect
    if isinstance(dialect, postgresql_dialect):
        # Serialize upsert + eviction for one owner, including their first keyword.
        # SQLite already serializes writers at the database level.
        key = int.from_bytes(sha256(f"user_keywords:{user_id}".encode()).digest()[:8], "big", signed=True)
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})
        return "postgresql"
    return "sqlite"


def _record_sheet_event(db: Session, user_id: str, event: str, item: Transaction) -> None:
    """Queue this change for the owner's Google Sheet, in the same DB transaction.

    Every function here that changes ``transactions`` must call this
    (``test_phase7_outbox.py`` checks each write path).
    """

    if sheet_store.has_linked_sheet(user_id, session=db):
        # Unlinking holds the same lock, so the link cannot vanish before the commit.
        _lock_keyword_writes(db, user_id)
        sheet_store.enqueue(user_id, event, item, session=db)


def lock_user_category_references(
    line_user_id: str, *, session: Session, reserve_sqlite_writer: bool = False,
) -> None:
    """Take the PostgreSQL category/keyword lock before touching references.

    Call at the entry to a write flow, before reading category metadata or taking
    action/draft/transaction row locks. Keep OCC checks even under this lock. For
    SQLite flows that read before their first write, opt in to reserving the writer.
    """
    user_id = _validate_user_id(line_user_id)
    if reserve_sqlite_writer:
        _lock_category_writes(session, user_id)
    else:
        _lock_keyword_writes(session, user_id)


def remember_keyword(
    line_user_id: str,
    description: str | None,
    transaction_type: str,
    category: str,
    *,
    now: datetime | None = None,
    session: Session | None = None,
) -> None:
    """Upsert the corrected label and evict older labels in the same transaction."""
    user_id = _validate_user_id(line_user_id)
    keyword = normalize_keyword(description or "")
    if not keyword or keyword == "ไม่ระบุรายการ" or len(keyword) > 500:
        return
    _validate_transaction_type(transaction_type)
    with _session_context(session) as db:
        dialect = _lock_keyword_writes(db, user_id)
        insert_keyword = postgresql_insert if dialect == "postgresql" else sqlite_insert
        values = {
            "transaction_type": transaction_type,
            "category": category,
            "updated_at": now or datetime.now(timezone.utc),
        }
        statement = insert_keyword(UserKeyword).values(line_user_id=user_id, keyword=keyword, **values)
        db.execute(statement.on_conflict_do_update(index_elements=["line_user_id", "keyword"], set_=values))
        overflow = (
            select(UserKeyword.keyword)
            .where(UserKeyword.line_user_id == user_id)
            .order_by(UserKeyword.updated_at.desc(), UserKeyword.keyword.desc())
            .offset(MAX_USER_KEYWORDS)
        )
        db.execute(
            delete(UserKeyword)
            .where(UserKeyword.line_user_id == user_id, UserKeyword.keyword.in_(overflow))
            .execution_options(synchronize_session=False)
        )


def load_lexicon(
    line_user_id: str, *, session: Session | None = None
) -> dict[str, tuple[str, str]]:
    """Return the owner's keyword matches when direction is unknown."""
    return load_directional_lexicons(line_user_id, session=session)[None]


def load_directional_lexicons(
    line_user_id: str, *, session: Session | None = None
) -> dict[str | None, dict[str, tuple[str, str]]]:
    """Read the owner's keywords once and keep both matches for shared words."""
    user_id = _validate_user_id(line_user_id)
    with _session_context(session) as db:
        matches = _category_keyword_matches(list_user_categories(user_id, session=db))
        rows = db.execute(
            select(UserKeyword.keyword, UserKeyword.transaction_type, UserKeyword.category)
            .where(UserKeyword.line_user_id == user_id)
        )
        for keyword, kind, category in rows:
            matches[None][keyword] = (kind, category)
            matches[kind][keyword] = (kind, category)
        return matches


def clear_keywords(line_user_id: str, *, session: Session | None = None) -> int:
    """Remove only the owner's learned words (transactions stay); return how many were removed."""
    user_id = _validate_user_id(line_user_id)
    with _session_context(session) as db:
        _lock_keyword_writes(db, user_id)
        result = db.execute(delete(UserKeyword).where(UserKeyword.line_user_id == user_id))
        return max(int(result.rowcount or 0), 0)


class UserCategoryValidationError(ValueError):
    """Field-specific validation failure suitable for the Mini App's 422 body."""

    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field = field
        self.message = message


@dataclass(frozen=True)
class DeleteUserCategoryResult:
    moved: int
    moved_to: str


def _valid_category_text(value: object) -> bool:
    return isinstance(value, str) and not any(
        ch == "\0" or "\ud800" <= ch <= "\udfff" for ch in value
    )


def _user_category_fields(
    name: str, icon: str, hue: str, keywords: list[str]
) -> tuple[str, list[str]]:
    if not _valid_category_text(name):
        raise UserCategoryValidationError("name", "ชื่อหมวดหมู่ต้องเป็นข้อความที่ถูกต้อง")
    name = unicodedata.normalize("NFC", name.strip())
    if not name or len(name) > MAX_CATEGORY_TEXT_CHARS:
        raise UserCategoryValidationError("name", "ชื่อหมวดหมู่ต้องมี 1–40 ตัวอักษร")
    if normalize_keyword(name) in _DEFAULT_CATEGORY_NAMES:
        raise UserCategoryValidationError("name", "ชื่อนี้เป็นหมวดหมู่ตั้งต้น")
    if icon not in ICON_KEYS:
        raise UserCategoryValidationError("icon", "กรุณาเลือกไอคอนที่มีในรายการ")
    if hue not in HUE_KEYS:
        raise UserCategoryValidationError("hue", "กรุณาเลือกสีที่มีในรายการ")
    if not isinstance(keywords, list) or len(keywords) > MAX_CATEGORY_KEYWORDS:
        raise UserCategoryValidationError("keywords", "กรุณาระบุคำจับคู่เป็นรายการไม่เกิน 20 คำ")
    normalized = []
    seen: set[str] = set()
    for raw in keywords:
        if not _valid_category_text(raw):
            raise UserCategoryValidationError("keywords", "คำจับคู่แต่ละคำต้องเป็นข้อความที่ถูกต้อง")
        keyword = normalize_keyword(raw)
        if not keyword or len(keyword) > MAX_CATEGORY_TEXT_CHARS:
            raise UserCategoryValidationError("keywords", "คำจับคู่แต่ละคำต้องมี 1–40 ตัวอักษร")
        if keyword in _RESERVED_CATEGORY_KEYWORDS or keyword.isnumeric() or _CATEGORY_NUMBER.fullmatch(keyword):
            raise UserCategoryValidationError("keywords", "คำจับคู่ต้องไม่ใช่คำสั่ง คำบอกรายรับรายจ่าย หรือตัวเลขล้วน")
        if keyword in seen:
            raise UserCategoryValidationError("keywords", "คำจับคู่ซ้ำกันในหมวดหมู่นี้")
        seen.add(keyword)
        normalized.append(keyword)
    return name, normalized


def list_user_categories(line_user_id: str, *, session: Session | None = None) -> list[UserCategory]:
    user_id = _validate_user_id(line_user_id)
    with _session_context(session) as db:
        return list(db.scalars(
            select(UserCategory).where(UserCategory.line_user_id == user_id)
            .order_by(UserCategory.sort, UserCategory.id)
        ))


def load_category_styles(line_user_id: str, *, session: Session | None = None) -> CategoryStyles:
    """Owner styles keyed by type then name; the same custom name can occur in both types."""
    styles = {kind: {name: DEFAULT_STYLE[name] for name in categories(kind)} for kind in ("expense", "income")}
    for row in list_user_categories(line_user_id, session=session):
        styles[row.transaction_type][row.name] = (row.icon, row.hue)
    return styles


def get_user_category(
    line_user_id: str, category_id: int, *, session: Session | None = None
) -> UserCategory | None:
    user_id = _validate_user_id(line_user_id)
    if type(category_id) is not int or not 1 <= category_id <= MAX_BIGINT:
        return None
    with _session_context(session) as db:
        return db.scalar(select(UserCategory).where(
            UserCategory.line_user_id == user_id, UserCategory.id == category_id
        ))


def _lock_category_writes(db: Session, user_id: str) -> None:
    if _lock_keyword_writes(db, user_id) == "sqlite":
        # An ordinary SELECT does not reserve the writer slot in SQLite. Enter
        # a write transaction before reading the owner's count and normalized keys.
        db.execute(update(UserCategory).where(UserCategory.id == 0).values(sort=0))


def _check_user_category_conflicts(
    rows: list[UserCategory], transaction_type: str, name: str, keywords: list[str],
    *, except_id: int | None = None,
) -> None:
    same_type = [r for r in rows if r.transaction_type == transaction_type and r.id != except_id]
    name_key = normalize_keyword(name)
    if any(normalize_keyword(row.name) == name_key for row in same_type):
        raise UserCategoryValidationError("name", "มีหมวดหมู่ชื่อนี้อยู่แล้ว")
    words = set(keywords)
    if any(words.intersection(row.keywords) for row in same_type):
        raise UserCategoryValidationError("keywords", "คำจับคู่ซ้ำกับหมวดหมู่อื่นในรายรับหรือรายจ่ายประเภทเดียวกัน")


def create_user_category(
    line_user_id: str, *, transaction_type: str, name: str, icon: str, hue: str,
    keywords: list[str], session: Session | None = None,
) -> UserCategory:
    user_id = _validate_user_id(line_user_id)
    if transaction_type not in ("income", "expense"):
        raise UserCategoryValidationError("transaction_type", "กรุณาเลือกประเภทรายรับหรือรายจ่าย")
    name, keywords = _user_category_fields(name, icon, hue, keywords)
    with _session_context(session) as db:
        _lock_category_writes(db, user_id)
        rows = list_user_categories(user_id, session=db)
        _check_user_category_conflicts(rows, transaction_type, name, keywords)
        if len(rows) >= MAX_USER_CATEGORIES:
            raise UserCategoryValidationError("name", "สร้างหมวดหมู่ได้สูงสุด 30 หมวดหมู่")
        row = UserCategory(
            line_user_id=user_id, transaction_type=transaction_type, name=name,
            icon=icon, hue=hue, keywords=keywords, sort=rows[-1].sort + 1 if rows else 0,
        )
        db.add(row)
        db.flush()
        return row


def _move_category_references(db: Session, row: UserCategory, destination: str) -> int:
    # Use a consistent pending-action → draft → transaction order, as in delete-all.
    # No visibility filters: undo snapshots and any persisted transactions must move too.
    count = 0
    for model, kind, category in (
        (PendingAction, PendingAction.snapshot_transaction_type, PendingAction.snapshot_category),
        (PendingTransaction, PendingTransaction.transaction_type, PendingTransaction.category),
        (Transaction, Transaction.transaction_type, Transaction.category),
    ):
        result = db.execute(update(model).where(
            model.line_user_id == row.line_user_id, kind == row.transaction_type, category == row.name,
        ).values({category: destination}))
        if model is Transaction:
            count = max(0, result.rowcount)
    return count


def update_user_category(
    line_user_id: str, category_id: int, *, name: str, icon: str, hue: str,
    keywords: list[str], session: Session | None = None,
) -> UserCategory | None:
    user_id = _validate_user_id(line_user_id)
    with _session_context(session) as db:
        _lock_category_writes(db, user_id)
        row = get_user_category(user_id, category_id, session=db)
        if row is None:
            return None
        name, keywords = _user_category_fields(name, icon, hue, keywords)
        _check_user_category_conflicts(
            list_user_categories(user_id, session=db), row.transaction_type, name, keywords,
            except_id=row.id,
        )
        if name != row.name:
            _move_category_references(db, row, name)
            db.execute(update(UserKeyword).where(
                UserKeyword.line_user_id == user_id,
                UserKeyword.transaction_type == row.transaction_type,
                UserKeyword.category == row.name,
            ).values(category=name))
        row.name, row.icon, row.hue, row.keywords = name, icon, hue, keywords
        db.flush()
        return row


def delete_user_category(
    line_user_id: str, category_id: int, *, session: Session | None = None,
) -> DeleteUserCategoryResult | None:
    """Remove an owner's category after API confirmation; preserve all money."""
    user_id = _validate_user_id(line_user_id)
    with _session_context(session) as db:
        _lock_category_writes(db, user_id)
        row = get_user_category(user_id, category_id, session=db)
        if row is None:
            return None
        destination = fallback_category(row.transaction_type)
        moved = _move_category_references(db, row, destination)
        db.execute(delete(UserKeyword).where(
            UserKeyword.line_user_id == user_id,
            UserKeyword.transaction_type == row.transaction_type,
            UserKeyword.category == row.name,
        ))
        db.delete(row)
        db.flush()
        return DeleteUserCategoryResult(moved, destination)


def load_category_lexicon(
    line_user_id: str, *, transaction_type: str | None = None, session: Session | None = None,
) -> dict[str, tuple[str, str]]:
    """Return custom words only; omit cross-type ties unless direction is known."""
    return _category_keyword_matches(list_user_categories(line_user_id, session=session)).get(transaction_type, {})


def _category_keyword_matches(rows: list[UserCategory]) -> dict[str | None, dict[str, tuple[str, str]]]:
    expense: dict[str, tuple[str, str]] = {}
    income: dict[str, tuple[str, str]] = {}
    by_type = {"expense": expense, "income": income}
    for row in rows:
        by_type[row.transaction_type].update(
            (keyword, (row.transaction_type, row.name)) for keyword in row.keywords
        )
    shared = expense.keys() & income.keys()
    untyped = {keyword: match for keyword, match in (expense | income).items() if keyword not in shared}
    return {None: untyped, **by_type}


def hidden_default_categories(
    line_user_id: str, *, session: Session | None = None
) -> dict[str, list[str]]:
    """Default categories the owner hid from the Mini App's pickers, by type, in default order."""
    user_id = _validate_user_id(line_user_id)
    with _session_context(session) as db:
        rows = {(kind, name) for kind, name in db.execute(
            select(HiddenDefaultCategory.transaction_type, HiddenDefaultCategory.name)
            .where(HiddenDefaultCategory.line_user_id == user_id)
        )}
    return {kind: [name for name in categories(kind) if (kind, name) in rows] for kind in ("expense", "income")}


def set_hidden_default_categories(
    line_user_id: str, hidden: Mapping[str, Collection[str]], *, session: Session | None = None
) -> dict[str, list[str]]:
    """Replace the whole hidden set. Only hideable defaults of each type are accepted."""
    user_id = _validate_user_id(line_user_id)
    for kind in ("expense", "income"):
        if not set(hidden[kind]) <= set(hideable_categories(kind)):
            raise ValueError(f"not a hideable {kind} category")
    with _session_context(session) as db:
        _lock_category_writes(db, user_id)
        db.execute(delete(HiddenDefaultCategory).where(HiddenDefaultCategory.line_user_id == user_id)
                   .execution_options(synchronize_session=False))
        rows = [{"line_user_id": user_id, "transaction_type": kind, "name": name}
                for kind in ("expense", "income") for name in dict.fromkeys(hidden[kind])]
        if rows:
            db.execute(insert(HiddenDefaultCategory), rows)
        db.flush()
        return hidden_default_categories(user_id, session=db)


def get_onboarding_profile(
    line_user_id: str, *, session: Session | None = None
) -> OnboardingProfile | None:
    user_id = _validate_user_id(line_user_id)
    with _session_context(session) as db:
        return db.get(OnboardingProfile, user_id, populate_existing=True)


def complete_onboarding(
    line_user_id: str, source: str | None, *, now: datetime | None = None, session: Session | None = None
) -> None:
    """Record that the start page was finished; a repeat changes only ``source``."""
    user_id = _validate_user_id(line_user_id)
    with _session_context(session) as db:
        _lock_category_writes(db, user_id)
        statement = _dialect_insert(db)(OnboardingProfile).values(
            line_user_id=user_id, source=source, completed_at=_aware_utc(now))
        db.execute(statement.on_conflict_do_update(index_elements=["line_user_id"], set_={"source": source}))
        db.flush()


class AccountValidationError(ValueError):
    def __init__(self, field: str, message: str, *, missing: bool = False):
        super().__init__(message)
        self.field = field
        self.message = message
        self.missing = missing


@dataclass(frozen=True)
class AccountBalance:
    id: int | None
    name: str
    kind: str
    icon: str
    hue: str
    opening_balance_satang: int
    is_main: bool
    archived: bool
    sort: int
    balance_satang: int


def get_account(line_user_id: str, account_id: int, *, session: Session) -> Account | None:
    return session.scalar(select(Account).where(
        Account.line_user_id == line_user_id, Account.id == account_id,
    ))


def _ensure_main_account(db: Session, user_id: str) -> Account:
    main = db.scalar(select(Account).where(Account.line_user_id == user_id, Account.is_main))
    if main is None:
        main = Account(line_user_id=user_id, name=MAIN_ACCOUNT_NAME, kind="cash", icon="other",
                       hue="violet", opening_balance_satang=0, is_main=True, sort=0)
        db.add(main)
        db.flush()
    return main


def list_account_names(line_user_id: str, *, session: Session) -> dict[int | None, str]:
    rows = session.execute(select(Account.id, Account.name).where(
        Account.line_user_id == line_user_id, ~Account.archived, ~Account.is_main,
    ).order_by(Account.sort, Account.id))
    return {None: MAIN_ACCOUNT_NAME, **{identifier: name for identifier, name in rows}}


def account_balances(line_user_id: str, *, session: Session | None = None) -> list[AccountBalance]:
    """Read account metadata and both sides of the ledger in one database snapshot."""
    owner = _validate_user_id(line_user_id)
    accounts = select(
        Account.id, Account.name, Account.kind, Account.icon, Account.hue,
        Account.opening_balance_satang, Account.is_main, Account.archived, Account.sort,
    ).where(Account.line_user_id == owner).cte("owner_accounts")
    main = select(accounts.c.id).where(accounts.c.is_main).scalar_subquery()
    source_id = func.coalesce(Transaction.account_id, main)
    movements = union_all(
        select(source_id.label("account_id"), case(
            (Transaction.transaction_type == "income", Transaction.amount_satang),
            else_=-Transaction.amount_satang,
        ).label("delta")).where(Transaction.line_user_id == owner),
        select(Transaction.to_account_id, Transaction.amount_satang).where(
            Transaction.line_user_id == owner, Transaction.transaction_type == "transfer",
        ),
    ).subquery()
    totals = select(
        movements.c.account_id, func.sum(movements.c.delta).label("delta"),
    ).group_by(movements.c.account_id).subquery()
    balances = union_all(
        select(*accounts.c, (accounts.c.opening_balance_satang + func.coalesce(totals.c.delta, 0)).label("balance"))
        .outerjoin(totals, accounts.c.id == totals.c.account_id),
        select(literal(None), literal(MAIN_ACCOUNT_NAME), literal("cash"), literal("other"),
               literal("violet"), literal(0), literal(True), literal(False), literal(0),
               func.coalesce(select(totals.c.delta).where(totals.c.account_id.is_(None)).scalar_subquery(), 0))
        .where(main.is_(None)),
    ).subquery()
    statement = select(balances).order_by(balances.c.sort, balances.c.id)
    with _session_context(session) as db:
        return [AccountBalance(*row[:-1], int(row[-1])) for row in db.execute(statement)]


def save_account(
    line_user_id: str, *, session: Session, name: object, kind: object, icon: object,
    hue: object, opening_balance_satang: int, account_id: int | None = None,
    editing_main: bool = False, archived: bool | None = None,
) -> Account:
    user_id = _validate_user_id(line_user_id)
    _lock_category_writes(session, user_id)
    main = _ensure_main_account(session, user_id)
    row = main if editing_main else None
    if account_id is not None:
        row = get_account(user_id, account_id, session=session)
    if account_id is not None and row is None:
        raise AccountValidationError("account_id", "ไม่พบบัญชี", missing=True)
    if not isinstance(name, str) or not _valid_category_text(name):
        raise AccountValidationError("name", "กรุณากรอกชื่อบัญชีไม่เกิน 40 ตัวอักษร")
    name = unicodedata.normalize("NFC", name).strip()
    if not 1 <= len(name) <= 40 or any(unicodedata.category(char) == "Cc" for char in name):
        raise AccountValidationError("name", "กรุณากรอกชื่อบัญชีไม่เกิน 40 ตัวอักษร")
    if kind not in ACCOUNT_KINDS:
        raise AccountValidationError("kind", "กรุณาเลือกประเภทบัญชี")
    if icon not in ICON_KEYS:
        raise AccountValidationError("icon", "กรุณาเลือกไอคอนบัญชี")
    if hue not in HUE_KEYS:
        raise AccountValidationError("hue", "กรุณาเลือกสีบัญชี")
    if (kind == "debt" and opening_balance_satang > 0) or (kind != "debt" and opening_balance_satang < 0):
        message = "ยอดเริ่มต้นของบัญชีหนี้ต้องไม่เกิน 0 บาท" if kind == "debt" else "ยอดเริ่มต้นต้องไม่น้อยกว่า 0 บาท"
        raise AccountValidationError("opening_balance_baht", message)
    if row is not None and row.is_main:
        if name != MAIN_ACCOUNT_NAME or kind != "cash" or archived:
            raise AccountValidationError("name", "ไม่สามารถเปลี่ยนชื่อ ประเภท หรือเก็บถาวรบัญชีหลักได้")
    others = list(session.scalars(select(Account).where(Account.line_user_id == user_id)))
    if any(other is not row and account_name_key(other.name) == account_name_key(name) for other in others):
        raise AccountValidationError("name", "มีบัญชีชื่อนี้แล้ว")
    if row is None:
        row = Account(line_user_id=user_id, is_main=False, archived=False,
                      sort=max(other.sort for other in others) + 1)
        session.add(row)
    row.name = name
    row.kind = kind
    row.icon = icon
    row.hue = hue
    row.opening_balance_satang = opening_balance_satang
    if archived is not None:
        row.archived = archived
    session.flush()
    return row


def remove_account(line_user_id: str, account_id: int, *, now: datetime, session: Session) -> bool:
    """Return true when a ledger reference requires archiving the account."""
    user_id = _validate_user_id(line_user_id)
    _lock_category_writes(session, user_id)
    row = get_account(user_id, account_id, session=session)
    if row is None:
        raise AccountValidationError("account_id", "ไม่พบบัญชี", missing=True)
    if row.is_main:
        raise AccountValidationError("account_id", "ไม่สามารถลบบัญชีหลักได้")
    in_use = session.scalar(select(Transaction.id).where(
        Transaction.line_user_id == user_id,
        or_(Transaction.account_id == account_id, Transaction.to_account_id == account_id),
    ).limit(1)) is not None or session.scalar(select(PendingAction.action_id).where(
        PendingAction.line_user_id == user_id, PendingAction.action_type == "undo_delete",
        PendingAction.expires_at > now,
        or_(PendingAction.snapshot_account_id == account_id, PendingAction.snapshot_to_account_id == account_id),
    )) is not None
    if in_use:
        row.archived = True
    else:
        session.delete(row)
    session.flush()
    return in_use


def _transaction_accounts(
    db: Session, owner: str, kind: str, account_id: AccountSelection,
    to_account_id: AccountSelection, *, current: Transaction | None = None,
) -> tuple[int | None, int | None]:
    _lock_category_writes(db, owner)
    main = _ensure_main_account(db, owner)
    previous_source = current.account_id if current is not None else None
    previous_destination = current.to_account_id if current is not None else None

    def resolve(value: int | None, previous: int | None, field: str) -> Account:
        if value is None or (type(value) is int and value == main.id):
            return main
        row = get_account(owner, value, session=db) if type(value) is int and 0 < value <= 2**31 - 1 else None
        if row is None:
            raise AccountValidationError(field, "ไม่พบบัญชี", missing=True)
        if row.archived and value != previous:
            raise AccountValidationError(field, "บัญชีนี้ถูกเก็บถาวรแล้ว")
        return row

    source = resolve(previous_source if account_id is ACCOUNT_OMITTED else account_id,
                     previous_source, "account_id")
    if kind != "transfer":
        if to_account_id is not ACCOUNT_OMITTED and to_account_id is not None:
            raise AccountValidationError("to_account_id", "เลือกบัญชีปลายทางได้เฉพาะรายการโอน")
        return (None if source.is_main else source.id), None
    if to_account_id is ACCOUNT_OMITTED and previous_destination is None:
        raise AccountValidationError("to_account_id", "กรุณาเลือกบัญชีปลายทาง")
    destination = resolve(previous_destination if to_account_id is ACCOUNT_OMITTED else to_account_id,
                          previous_destination, "to_account_id")
    if source.id == destination.id:
        raise AccountValidationError("to_account_id", "กรุณาเลือกบัญชีต้นทางและปลายทางคนละบัญชี")
    return (None if source.is_main else source.id), destination.id


def add_transaction(
    line_user_id: str,
    transaction_type: str,
    amount: MoneyInput,
    category: str,
    *,
    description: str | None = None,
    occurred_on: date | datetime | None = None,
    occurred_time: time | None = None,
    account_id: AccountSelection = ACCOUNT_OMITTED,
    to_account_id: AccountSelection = ACCOUNT_OMITTED,
    session: Session | None = None,
) -> Transaction:
    user_id = _validate_user_id(line_user_id)
    kind = transaction_type.strip().lower()
    if kind not in {"income", "expense", "transfer"}:
        raise ValueError("invalid transaction type")
    category_value = TRANSFER_CATEGORY if kind == "transfer" else category.strip()
    if not category_value:
        raise ValueError("category is required")
    if isinstance(occurred_on, datetime):
        occurred_on = occurred_on.date()

    item = Transaction(
        line_user_id=user_id,
        transaction_type=kind,
        amount_satang=baht_to_satang(amount),
        category=category_value,
        description=description.strip() if description and description.strip() else None,
        occurred_on=occurred_on or date.today(),
        occurred_time=occurred_time,
    )
    with _session_context(session) as db:
        item.account_id, item.to_account_id = _transaction_accounts(
            db, user_id, kind, account_id, to_account_id,
        )
        db.add(item)
        db.flush()
        _record_sheet_event(db, user_id, sheet_store.CREATED, item)
    return item


def add_user_feedback(
    line_user_id: str,
    rating: int,
    *,
    comment: str | None = None,
    expected_action_id: str | None = None,
    expected_version: int | None = None,
    now: datetime | None = None,
    session: Session | None = None,
) -> UserFeedback:
    """Append feedback, atomically invalidating an observed delete-all action.

    An observation of ACTIVE confirm_delete_all must carry its exact identity
    and version. An OCC loser inserts nothing and must never retry against a
    replacement action. Other actions and drafts are deliberately untouched.
    The caller's outer transaction owns both invalidation and insertion.
    """

    user_id = _validate_user_id(line_user_id)
    if isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5:
        raise ValueError("rating must be an integer from 1 to 5")
    comment_value = comment.strip() if comment is not None else None
    if comment_value is not None and len(comment_value) > 1000:
        raise ValueError("comment cannot exceed 1000 characters")
    if (expected_action_id is None) != (expected_version is None):
        raise ValueError("expected_action_id and expected_version must be supplied together")
    current_time = now or datetime.now(timezone.utc)
    current_time = (
        current_time.replace(tzinfo=timezone.utc)
        if current_time.tzinfo is None
        else current_time.astimezone(timezone.utc)
    )
    with _session_context(session) as db:
        if expected_action_id is not None:
            consumed = db.execute(
                delete(PendingAction)
                .where(
                    PendingAction.line_user_id == user_id,
                    PendingAction.action_id == expected_action_id,
                    PendingAction.version == expected_version,
                    PendingAction.action_type.in_(DELETE_ALL_ACTION_TYPES),
                    PendingAction.expires_at > current_time,
                )
                .execution_options(synchronize_session=False)
            )
            if consumed.rowcount == 0:
                raise PendingActionConflictError(
                    "pending action changed during feedback insertion"
                )
        feedback = UserFeedback(
            line_user_id=user_id,
            rating=rating,
            comment=comment_value or None,
            created_at=current_time,
        )
        db.add(feedback)
        db.flush()
        return feedback


def add_problem_report(
    line_user_id: str,
    body: str,
    *,
    expected_action_id: str | None = None,
    expected_version: int | None = None,
    now: datetime | None = None,
    session: Session | None = None,
) -> ProblemReport:
    """Append a problem report, atomically invalidating an observed delete-all.

    Mirrors ``add_user_feedback``: the body is validated (stripped, 1-1000
    code points, never truncated) before any action mutation; an observed
    ACTIVE delete-all confirmation must carry its exact identity and version
    and is consumed with OCC guards; a zero-row result raises
    ``PendingActionConflictError`` and nothing is inserted.  Pending drafts and
    other actions are never read or touched.  The caller's outer transaction
    owns both the invalidation and the insertion.
    """

    user_id = _validate_user_id(line_user_id)
    if not isinstance(body, str):
        raise ValueError("body must be a string")
    body_value = body.strip()
    if not body_value:
        raise ValueError("body is required")
    if len(body_value) > PROBLEM_REPORT_MAX_CHARS:
        raise ValueError("body cannot exceed 1000 characters")
    if (expected_action_id is None) != (expected_version is None):
        raise ValueError("expected_action_id and expected_version must be supplied together")
    current_time = now or datetime.now(timezone.utc)
    current_time = (
        current_time.replace(tzinfo=timezone.utc)
        if current_time.tzinfo is None
        else current_time.astimezone(timezone.utc)
    )
    with _session_context(session) as db:
        if expected_action_id is not None:
            consumed = db.execute(
                delete(PendingAction)
                .where(
                    PendingAction.line_user_id == user_id,
                    PendingAction.action_id == expected_action_id,
                    PendingAction.version == expected_version,
                    PendingAction.action_type.in_(DELETE_ALL_ACTION_TYPES),
                    PendingAction.expires_at > current_time,
                )
                .execution_options(synchronize_session=False)
            )
            if consumed.rowcount == 0:
                raise PendingActionConflictError(
                    "pending action changed during problem report insertion"
                )
        report = ProblemReport(
            line_user_id=user_id,
            body=body_value,
            created_at=current_time,
        )
        db.add(report)
        db.flush()
        return report


def list_problem_reports(
    line_user_id: str,
    *,
    limit: int = PROBLEM_REPORT_LIST_LIMIT,
    session: Session | None = None,
) -> list[ProblemReport]:
    """Developer inspection: one exact user's reports, newest first, bounded."""

    user_id = _validate_user_id(line_user_id)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 1000:
        raise ValueError("limit must be an integer from 1 to 1000")
    with _session_context(session) as db:
        return list(
            db.scalars(
                select(ProblemReport)
                .where(ProblemReport.line_user_id == user_id)
                .order_by(ProblemReport.created_at.desc(), ProblemReport.id.desc())
                .limit(limit)
            )
        )


def create_export_token(
    line_user_id: str,
    *,
    now: datetime,
    session: Session | None = None,
) -> str | None:
    """Issue a ten-minute capability only when the user has transactions.

    The raw token is returned for the reply URL, which may be persisted in the
    webhook response cache. The ExportToken table stores only its hash.
    """

    user_id = _validate_user_id(line_user_id)
    current_time = (
        now.replace(tzinfo=timezone.utc)
        if now.tzinfo is None
        else now.astimezone(timezone.utc)
    )
    with _session_context(session) as db:
        count = db.scalar(
            select(func.count(Transaction.id)).where(Transaction.line_user_id == user_id)
        )
        if not count:
            return None
        raw_token = secrets.token_urlsafe(32)
        db.add(
            ExportToken(
                token_hash=sha256(raw_token.encode("utf-8")).hexdigest(),
                line_user_id=user_id,
                created_at=current_time,
                expires_at=current_time + EXPORT_TOKEN_TTL,
            )
        )
        db.flush()
        return raw_token


def _export_statement():
    """Every column an export shows, with the current account names, oldest first."""

    source = aliased(Account)
    destination = aliased(Account)
    return (
        select(Transaction)
        .outerjoin(source, (source.id == Transaction.account_id) & (source.line_user_id == Transaction.line_user_id))
        .outerjoin(destination, (destination.id == Transaction.to_account_id) & (destination.line_user_id == Transaction.line_user_id))
        .options(
            with_expression(Transaction.export_account_name, func.coalesce(source.name, MAIN_ACCOUNT_NAME)),
            with_expression(Transaction.export_to_account_name, destination.name),
        )
        .execution_options(populate_existing=True)
        .order_by(
            Transaction.occurred_on.asc(),
            Transaction.created_at.asc(),
            Transaction.id.asc(),
        )
    )


def list_export_transactions(line_user_id: str, *, session: Session) -> list[Transaction]:
    """The CSV's rows for an already verified owner (export into their Google Sheet)."""

    user_id = _validate_user_id(line_user_id)
    return list(session.scalars(_export_statement().where(Transaction.line_user_id == user_id)))


def fetch_export_transactions(
    token_hash: str,
    *,
    now: datetime,
    session: Session | None = None,
) -> list[Transaction]:
    """Authorize and read live data in ONE statement-level snapshot.

    Never split this join into token lookup followed by a transaction query:
    Delete All revocation must also protect subsequently created transactions.
    Empty data and unauthorized capabilities both return an empty list.
    """

    current_time = (
        now.replace(tzinfo=timezone.utc)
        if now.tzinfo is None
        else now.astimezone(timezone.utc)
    )
    statement = (
        _export_statement()
        .join(ExportToken, ExportToken.line_user_id == Transaction.line_user_id)
        .where(ExportToken.token_hash == token_hash, ExportToken.expires_at > current_time)
    )
    with _session_context(session) as db:
        with db.no_autoflush:
            return list(db.scalars(statement).all())


def list_recent_transactions(
    line_user_id: str,
    limit: int = 10,
    *,
    session: Session | None = None,
) -> list[Transaction]:
    user_id = _validate_user_id(line_user_id)
    if limit < 1 or limit > 100:
        raise ValueError("limit must be between 1 and 100")
    statement = (
        select(Transaction)
        .where(Transaction.line_user_id == user_id)
        .order_by(
            Transaction.occurred_on.desc(),
            Transaction.created_at.desc(),
            Transaction.id.desc(),
        )
        .limit(limit)
    )
    with _session_context(session) as db:
        return list(db.scalars(statement).all())


def delete_latest_transaction(
    line_user_id: str, *, session: Session | None = None
) -> Transaction | None:
    """Delete the user's most recently entered transaction.

    Entry order is used rather than ``occurred_on`` so a user can add a
    backdated item and immediately undo it with "delete latest".
    """

    user_id = _validate_user_id(line_user_id)
    statement = (
        select(Transaction)
        .where(Transaction.line_user_id == user_id)
        .order_by(
            Transaction.created_at.desc(),
            Transaction.id.desc(),
        )
        .limit(1)
    )
    with _session_context(session) as db:
        item = db.scalar(statement)
        if item is not None:
            db.delete(item)
            db.flush()
            _record_sheet_event(db, user_id, sheet_store.DELETED, item)
        return item


def update_latest_transaction(
    line_user_id: str,
    transaction_type: str,
    amount: MoneyInput,
    category: str,
    *,
    description: str | None = None,
    occurred_on: date | datetime | None = None,
    occurred_time: time | None = None,
    account_id: AccountSelection = ACCOUNT_OMITTED,
    to_account_id: AccountSelection = ACCOUNT_OMITTED,
    session: Session | None = None,
    now: datetime | None = None,
) -> Transaction | None:
    """Replace every field of the user's most recently entered transaction.

    The row is selected by entry order (``created_at DESC, id DESC``) so the
    transaction the user just recorded is the one that changes; date and time
    are only overwritten when the caller explicitly supplies them.  Returns
    ``None`` when the user has no transactions to edit.
    """

    user_id = _validate_user_id(line_user_id)
    kind = transaction_type.strip().lower()
    if kind not in {"income", "expense", "transfer"}:
        raise ValueError("invalid transaction type")
    category_value = TRANSFER_CATEGORY if kind == "transfer" else category.strip()
    if not category_value:
        raise ValueError("category is required")
    if isinstance(occurred_on, datetime):
        occurred_on = occurred_on.date()
    amount_satang = baht_to_satang(amount)

    statement = (
        select(Transaction)
        .where(Transaction.line_user_id == user_id)
        .order_by(
            Transaction.created_at.desc(),
            Transaction.id.desc(),
        )
        .limit(1)
    )
    with _session_context(session) as db:
        lock_user_category_references(user_id, session=db)
        item = db.scalar(statement)
        if item is None:
            return None
        category_changed = item.category != category_value
        source, destination = _transaction_accounts(db, user_id, kind, account_id, to_account_id, current=item)
        _remember_before_edit(item, now)
        item.transaction_type = kind
        item.account_id, item.to_account_id = source, destination
        item.amount_satang = amount_satang
        item.category = category_value
        item.description = (
            description.strip() if description and description.strip() else None
        )
        if occurred_on is not None:
            item.occurred_on = occurred_on
        if occurred_time is not None:
            item.occurred_time = occurred_time
        db.flush()
        if category_changed and kind != "transfer":
            remember_keyword(user_id, item.description, kind, category_value, now=now, session=db)
        _record_sheet_event(db, user_id, sheet_store.EDITED, item)
        return item


def update_latest_transaction_fields(
    line_user_id: str,
    *,
    amount: MoneyInput | None = None,
    occurred_on: date | datetime | None = None,
    occurred_time: time | None = None,
    session: Session | None = None,
    now: datetime | None = None,
) -> Transaction | None:
    """Update only the given fields on the user's most recently entered transaction.

    Selected by ``created_at DESC, id DESC``; preserves ``transaction_type``,
    ``category``, ``description``, and any field passed as ``None``.  Returns
    ``None`` when the user has no transactions to edit.
    """

    user_id = _validate_user_id(line_user_id)
    if amount is None and occurred_on is None and occurred_time is None:
        raise ValueError("at least one field must be provided")
    if isinstance(occurred_on, datetime):
        occurred_on = occurred_on.date()
    amount_satang = baht_to_satang(amount) if amount is not None else None

    statement = (
        select(Transaction)
        .where(Transaction.line_user_id == user_id)
        .order_by(
            Transaction.created_at.desc(),
            Transaction.id.desc(),
        )
        .limit(1)
    )
    with _session_context(session) as db:
        item = db.scalar(statement)
        if item is None:
            return None
        _remember_before_edit(item, now)
        if amount_satang is not None:
            item.amount_satang = amount_satang
        if occurred_on is not None:
            item.occurred_on = occurred_on
        if occurred_time is not None:
            item.occurred_time = occurred_time
        db.flush()
        _record_sheet_event(db, user_id, sheet_store.EDITED, item)
        return item


# A receipt arrives seconds after the save; an older snapshot no longer describes "this" edit.
EDIT_DIFF_WINDOW = timedelta(minutes=10)


def _remember_before_edit(item: Transaction, now: datetime | None) -> None:
    item.edited_from = json.dumps(
        {
            "type": item.transaction_type,
            "amount_satang": item.amount_satang,
            "category": item.category,
            "description": item.description,
            **({"account_id": item.account_id} if item.account_id is not None else {}),
            **({"to_account_id": item.to_account_id} if item.to_account_id is not None else {}),
            "occurred_on": item.occurred_on.isoformat(),
            **({"occurred_time": item.occurred_time.isoformat(timespec="minutes")}
               if item.occurred_time is not None else {}),
        },
        ensure_ascii=False,
    )
    item.edited_at = now or datetime.now(timezone.utc)


def recent_edit_before(item: Transaction, *, now: datetime) -> dict[str, Any] | None:
    """The values the latest edit replaced, shaped like card data, if that edit is recent."""

    edited_at = item.edited_at
    if not item.edited_from or edited_at is None:
        return None
    if edited_at.tzinfo is None:
        edited_at = edited_at.replace(tzinfo=timezone.utc)
    if not timedelta(0) <= now - edited_at <= EDIT_DIFF_WINDOW:
        return None
    try:
        data = json.loads(item.edited_from)
        old_time = data.get("occurred_time")
        return {
            "type": str(data["type"]),
            "amount": Decimal(int(data["amount_satang"])) / Decimal(100),
            "category": str(data["category"]),
            "note": data.get("description"),
            **{key: data[key] for key in ("account_id", "to_account_id") if key in data},
            "date": date.fromisoformat(data["occurred_on"]),
            "occurred_time": time.fromisoformat(old_time) if old_time is not None else None,
        }
    except (ValueError, TypeError, KeyError):
        return None


def _month_bounds(year: int, month: int) -> tuple[date, date]:
    try:
        start = date(year, month, 1)
    except ValueError as exc:
        raise ValueError("year and month must form a valid calendar month") from exc
    return start, date(year, month, monthrange(year, month)[1])


def _validate_transaction_type(transaction_type: str | None) -> None:
    if transaction_type is not None and transaction_type not in ("income", "expense"):
        raise ValueError("transaction_type must be income or expense")


def list_month_transactions(
    line_user_id: str,
    year: int,
    month: int,
    transaction_type: str | None = None,
    *,
    limit: int = 500,
    session: Session | None = None,
) -> list[Transaction]:
    """Return up to ``limit + 1`` rows so callers can detect truncation."""

    user_id = _validate_user_id(line_user_id)
    if transaction_type != "transfer":
        _validate_transaction_type(transaction_type)
    if limit < 1 or limit > 500:
        raise ValueError("limit must be between 1 and 500")
    start, end = _month_bounds(year, month)
    statement = select(Transaction).where(
        Transaction.line_user_id == user_id,
        Transaction.occurred_on >= start,
        Transaction.occurred_on <= end,
    )
    if transaction_type is not None:
        statement = statement.where(Transaction.transaction_type == transaction_type)
    statement = statement.order_by(
        Transaction.occurred_on.desc(),
        Transaction.created_at.desc(),
        Transaction.id.desc(),
    ).limit(limit + 1)
    with _session_context(session) as db:
        return list(db.scalars(statement).all())


def monthly_totals_series(
    line_user_id: str,
    end_year: int,
    end_month: int,
    months: int,
    *,
    session: Session | None = None,
) -> list[dict[str, int]]:
    """Income/expense satang per calendar month, oldest first, ending at the given month."""

    user_id = _validate_user_id(line_user_id)
    if months < 1 or months > 12:
        raise ValueError("months must be between 1 and 12")
    _, end = _month_bounds(end_year, end_month)
    index = end_year * 12 + end_month - 1 - (months - 1)
    keys = [((index + offset) // 12, (index + offset) % 12 + 1) for offset in range(months)]
    start, _ = _month_bounds(*keys[0])

    series = {key: {"year": key[0], "month": key[1], "income": 0, "expense": 0} for key in keys}
    for occurred_on, transaction_type, total_satang in _daily_amounts(user_id, start, end, session):
        series[(occurred_on.year, occurred_on.month)][transaction_type] += int(total_satang)
    return [series[key] for key in keys]


def _daily_amounts(user_id: str, start: date, end: date, session: Session | None):
    statement = (
        select(
            Transaction.occurred_on,
            Transaction.transaction_type,
            func.coalesce(func.sum(Transaction.amount_satang), 0),
        )
        .where(
            Transaction.line_user_id == user_id,
            Transaction.transaction_type.in_(("income", "expense")),
            Transaction.occurred_on >= start,
            Transaction.occurred_on <= end,
        )
        .group_by(Transaction.occurred_on, Transaction.transaction_type)
    )
    with _session_context(session) as db:
        return db.execute(statement).all()


@dataclass(frozen=True)
class DailyTotal:
    day: date
    income_satang: int = 0
    expense_satang: int = 0


@dataclass(frozen=True)
class DailyMonths:
    previous: tuple[DailyTotal, ...]
    current: tuple[DailyTotal, ...]


@dataclass(frozen=True)
class PeriodTotals:
    income_satang: int
    expense_satang: int


@dataclass(frozen=True)
class MonthComparison:
    current: PeriodTotals
    previous: PeriodTotals


@dataclass(frozen=True)
class CategoryComparison:
    category: str
    current_satang: int
    previous_satang: int


@dataclass(frozen=True)
class RecordingStreak:
    days: int
    last_recorded_on: date | None


def daily_totals(
    line_user_id: str, year: int, month: int, *, session: Session | None = None
) -> DailyMonths:
    """Every local transaction date in the requested month and its predecessor."""

    user_id = _validate_user_id(line_user_id)
    start, end = _month_bounds(year, month)
    previous_end = start - timedelta(days=1)
    previous_start = previous_end.replace(day=1)
    amounts = {
        (day, kind): int(total)
        for day, kind, total in _daily_amounts(user_id, previous_start, end, session)
    }

    def days(start: date, end: date) -> tuple[DailyTotal, ...]:
        dates = (start + timedelta(days=offset) for offset in range((end - start).days + 1))
        return tuple(DailyTotal(day, amounts.get((day, "income"), 0), amounts.get((day, "expense"), 0))
                     for day in dates)

    return DailyMonths(days(previous_start, previous_end), days(start, end))


def month_to_date_comparison(daily: DailyMonths, as_of: date) -> MonthComparison:
    """Compare matching inclusive day numbers, capped at the last day of each month."""

    def totals(month: tuple[DailyTotal, ...]) -> PeriodTotals:
        elapsed = month[:as_of.day]
        return PeriodTotals(sum(day.income_satang for day in elapsed), sum(day.expense_satang for day in elapsed))

    return MonthComparison(totals(daily.current), totals(daily.previous))


def recording_streak(
    line_user_id: str, *, now: datetime, session: Session | None = None
) -> RecordingStreak:
    """Consecutive Bangkok recording dates, with yesterday still eligible to continue."""

    user_id = _validate_user_id(line_user_id)
    now = now.replace(tzinfo=timezone.utc) if now.tzinfo is None else now.astimezone(timezone.utc)
    local = now.astimezone(BANGKOK)
    today = local.date()
    # Use the full local recording day: nearby webhook events can share a batch,
    # and their database insertion times may be newer than their event timestamps.
    next_midnight = (local.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)).astimezone(timezone.utc)
    statement = (
        select(Transaction.created_at)
        .where(Transaction.line_user_id == user_id, Transaction.created_at < next_midnight,
               Transaction.transaction_type.in_(("income", "expense")))
        .order_by(Transaction.created_at.desc())
        .execution_options(yield_per=256)
    )
    last_recorded_on = last_counted = None
    days = 0
    with _session_context(session) as db:
        timestamps = db.scalars(statement)
        try:
            for created_at in timestamps:
                if created_at.tzinfo is None:
                    created_at = created_at.replace(tzinfo=timezone.utc)
                day = created_at.astimezone(BANGKOK).date()
                if last_recorded_on is None:
                    last_recorded_on = day
                    if (today - day).days > 1:
                        break
                elif day == last_counted:
                    continue
                elif (last_counted - day).days != 1:
                    break
                last_counted = day
                days += 1
        finally:
            timestamps.close()
    return RecordingStreak(days, last_recorded_on)


def category_totals(
    line_user_id: str,
    year: int,
    month: int,
    transaction_type: str,
    *,
    session: Session | None = None,
) -> list[dict[str, Any]]:
    """Per-category satang totals for one month, largest first."""

    user_id = _validate_user_id(line_user_id)
    if transaction_type is None:
        raise ValueError("transaction_type is required")
    _validate_transaction_type(transaction_type)
    start, end = _month_bounds(year, month)
    return _category_totals(user_id, start, end, transaction_type, session)


def _category_totals(
    user_id: str, start: date, end: date, transaction_type: str, session: Session | None,
) -> list[dict[str, Any]]:
    total = func.sum(Transaction.amount_satang)
    statement = (
        select(Transaction.category, total, func.count(Transaction.id))
        .where(
            Transaction.line_user_id == user_id,
            Transaction.transaction_type == transaction_type,
            Transaction.occurred_on >= start,
            Transaction.occurred_on <= end,
        )
        .group_by(Transaction.category)
        .order_by(total.desc(), Transaction.category.asc())
    )
    with _session_context(session) as db:
        rows = db.execute(statement).all()
    return [
        {"category": category, "satang": int(satang), "transaction_count": int(count)}
        for category, satang, count in rows
    ]


def top_expense_comparison(
    line_user_id: str, as_of: date, *, session: Session | None = None
) -> CategoryComparison | None:
    """This period's top expense category and its matching prior-period total."""

    user_id = _validate_user_id(line_user_id)
    start = as_of.replace(day=1)
    previous_end = start - timedelta(days=1)
    previous_start = previous_end.replace(day=1)
    cutoff = previous_end.replace(day=min(as_of.day, previous_end.day))
    with _session_context(session) as db:
        current = _category_totals(user_id, start, as_of, "expense", db)
        if not current:
            return None
        top = current[0]
        previous = _category_totals(user_id, previous_start, cutoff, "expense", db)
    prior_amount = next((row["satang"] for row in previous if row["category"] == top["category"]), 0)
    return CategoryComparison(top["category"], top["satang"], prior_amount)


def monthly_summary(
    line_user_id: str,
    year: int,
    month: int,
    *,
    session: Session | None = None,
) -> dict[str, Any]:
    user_id = _validate_user_id(line_user_id)
    start, end = _month_bounds(year, month)

    statement = (
        select(
            Transaction.transaction_type,
            func.coalesce(func.sum(Transaction.amount_satang), 0),
            func.count(Transaction.id),
        )
        .where(
            Transaction.line_user_id == user_id,
            Transaction.transaction_type.in_(("income", "expense")),
            Transaction.occurred_on >= start,
            Transaction.occurred_on <= end,
        )
        .group_by(Transaction.transaction_type)
    )
    with _session_context(session) as db:
        rows = db.execute(statement).all()

    totals = {"income": 0, "expense": 0}
    count = 0
    for transaction_type, total_satang, row_count in rows:
        totals[transaction_type] = int(total_satang)
        count += int(row_count)
    income = Decimal(totals["income"]) / Decimal(100)
    expense = Decimal(totals["expense"]) / Decimal(100)
    return {
        "year": year,
        "month": month,
        "income": income,
        "expense": expense,
        "balance": income - expense,
        "transaction_count": count,
    }


def set_savings_goal(
    line_user_id: str,
    title: str,
    target_amount: MoneyInput,
    *,
    deadline: date | None = None,
    session: Session | None = None,
) -> SavingsGoal:
    """Create or update the user's single active goal, retaining progress."""

    user_id = _validate_user_id(line_user_id)
    title_value = title.strip()
    if not title_value:
        raise ValueError("title is required")
    target_satang = baht_to_satang(target_amount)
    if target_satang > MAX_BIGINT:
        raise ValueError("target_amount exceeds maximum supported balance")

    with _session_context(session) as db:
        goal = db.scalar(
            select(SavingsGoal).where(SavingsGoal.line_user_id == user_id)
        )
        if goal is None:
            goal = SavingsGoal(
                line_user_id=user_id,
                title=title_value,
                target_satang=target_satang,
                deadline=deadline,
            )
            db.add(goal)
        else:
            goal.title = title_value
            goal.target_satang = target_satang
            goal.deadline = deadline
        db.flush()
        return goal


def get_savings_goal(
    line_user_id: str, *, session: Session | None = None
) -> SavingsGoal | None:
    user_id = _validate_user_id(line_user_id)
    with _session_context(session) as db:
        return db.scalar(
            select(SavingsGoal).where(SavingsGoal.line_user_id == user_id)
        )


def add_savings_progress(
    line_user_id: str,
    amount: MoneyInput,
    *,
    undo_satang: int = 0,
    now: datetime | None = None,
    session: Session | None = None,
) -> SavingsGoal:
    """Add to the goal. ``undo_satang`` is what an earlier try of the same entry added."""

    user_id = _validate_user_id(line_user_id)
    amount_satang = baht_to_satang(amount)
    if amount_satang > MAX_BIGINT:
        raise ValueError("savings progress exceeds maximum supported balance")
    current_time = now or datetime.now(timezone.utc)
    current_time = (
        current_time.replace(tzinfo=timezone.utc)
        if current_time.tzinfo is None
        else current_time.astimezone(timezone.utc)
    )
    max_existing_saved = MAX_BIGINT - max(0, amount_satang - undo_satang)
    with _session_context(session) as db:
        result = db.execute(
            update(SavingsGoal)
            .where(
                SavingsGoal.line_user_id == user_id,
                SavingsGoal.saved_satang <= max_existing_saved,
                SavingsGoal.saved_satang >= undo_satang,
            )
            .values(
                saved_satang=SavingsGoal.saved_satang + (amount_satang - undo_satang),
                updated_at=current_time,
            )
            .execution_options(synchronize_session=False)
        )
        if result.rowcount == 0:
            exists = db.scalar(
                select(SavingsGoal.id).where(SavingsGoal.line_user_id == user_id)
            )
            if exists is None:
                raise LookupError("savings goal not found")
            raise ValueError("savings progress exceeds maximum supported balance")
        db.flush()
        goal = db.scalar(
            select(SavingsGoal)
            .where(SavingsGoal.line_user_id == user_id)
            .execution_options(populate_existing=True)
        )
        if goal is None:
            raise LookupError("savings goal not found")
        return goal


def get_pending_transaction(
    line_user_id: str,
    *,
    now: datetime | None = None,
    session: Session | None = None,
) -> PendingTransaction | None:
    user_id = _validate_user_id(line_user_id)
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)

    with _session_context(session) as db:
        pending = db.get(PendingTransaction, user_id)
        if pending is None:
            return None
        expires_at = pending.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at > current_time:
            return pending
        result = db.execute(
            delete(PendingTransaction).where(
                PendingTransaction.line_user_id == user_id,
                PendingTransaction.draft_id == pending.draft_id,
                PendingTransaction.version == pending.version,
                PendingTransaction.expires_at <= pending.expires_at,
            )
        )
        db.flush()
        if result.rowcount == 0:
            raise PendingTransactionConflictError(
                "pending transaction changed during expiry cleanup"
            )
        return None


def create_pending_transaction(
    line_user_id: str,
    *,
    transaction_type: str | None,
    amount: MoneyInput | None,
    category: str | None,
    description: str | None,
    occurred_on: date,
    inference_rule: str | None = None,
    occurred_time: time | None = None,
    now: datetime | None = None,
    session: Session | None = None,
) -> bool:
    user_id = _validate_user_id(line_user_id)
    if transaction_type not in {None, "income", "expense"}:
        raise ValueError("transaction_type must be 'income', 'expense', or None")
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    values = {
        "line_user_id": user_id,
        "draft_id": uuid4().hex,
        "transaction_type": transaction_type,
        "amount_satang": baht_to_satang(amount) if amount is not None else None,
        "category": category,
        "description": description,
        "inference_rule": inference_rule,
        "occurred_on": occurred_on,
        "occurred_time": occurred_time,
        "created_at": current_time,
        "expires_at": current_time + PENDING_TRANSACTION_TTL,
        "version": 1,
    }
    with _session_context(session) as db:
        try:
            with db.begin_nested():
                db.execute(insert(PendingTransaction).values(**values))
                db.flush()
        except IntegrityError:
            return False
        return True


def update_pending_transaction(
    line_user_id: str,
    expected_version: int,
    *,
    expected_draft_id: str,
    transaction_type: str | None,
    amount: MoneyInput | None,
    category: str | None,
    description: str | None,
    inference_rule: str | None = None,
    occurred_time: time | None = None,
    now: datetime | None = None,
    session: Session | None = None,
) -> bool:
    user_id = _validate_user_id(line_user_id)
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    with _session_context(session) as db:
        result = db.execute(
            update(PendingTransaction)
            .where(
                PendingTransaction.line_user_id == user_id,
                PendingTransaction.draft_id == expected_draft_id,
                PendingTransaction.version == expected_version,
                PendingTransaction.expires_at > current_time,
            )
            .execution_options(synchronize_session=False)
            .values(
                transaction_type=transaction_type,
                amount_satang=baht_to_satang(amount) if amount is not None else None,
                category=category,
                description=description,
                inference_rule=inference_rule,
                **({"occurred_time": occurred_time} if occurred_time is not None else {}),
                expires_at=current_time + PENDING_TRANSACTION_TTL,
                version=expected_version + 1,
            )
        )
        db.flush()
        return result.rowcount == 1


def delete_pending_transaction(
    line_user_id: str,
    expected_version: int,
    *,
    expected_draft_id: str,
    now: datetime | None = None,
    session: Session | None = None,
) -> bool:
    user_id = _validate_user_id(line_user_id)
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    with _session_context(session) as db:
        result = db.execute(
            delete(PendingTransaction).where(
                PendingTransaction.line_user_id == user_id,
                PendingTransaction.draft_id == expected_draft_id,
                PendingTransaction.version == expected_version,
                PendingTransaction.expires_at > current_time,
            ).execution_options(synchronize_session=False)
        )
        db.flush()
        return result.rowcount == 1


def get_pending_action(
    line_user_id: str,
    *,
    now: datetime | None = None,
    session: Session | None = None,
) -> PendingActionResult:
    """Read active action state without collapsing cleaned expiry into absence."""

    user_id = _validate_user_id(line_user_id)
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)

    with _session_context(session) as db:
        action = db.get(PendingAction, user_id)
        if action is None:
            return PendingActionResult(PendingActionState.ABSENT)
        expires_at = action.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if expires_at > current_time:
            return PendingActionResult(PendingActionState.ACTIVE, action)

        result = db.execute(
            delete(PendingAction)
            .where(
                PendingAction.line_user_id == user_id,
                PendingAction.action_id == action.action_id,
                PendingAction.version == action.version,
                PendingAction.expires_at <= action.expires_at,
            )
            .execution_options(synchronize_session=False)
        )
        db.flush()
        if result.rowcount == 0:
            raise PendingActionConflictError(
                "pending action changed during expiry cleanup"
            )
        return PendingActionResult(
            PendingActionState.EXPIRED_CLEANED,
            action_type=action.action_type,
        )


def peek_undo_delete_action(
    line_user_id: str,
    transaction_id: int,
    *,
    now: datetime | None = None,
    session: Session | None = None,
) -> PendingAction | None:
    """Strictly read-only lookup of a live ``undo_delete`` snapshot for ``transaction_id``."""

    user_id = _validate_user_id(line_user_id)
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)

    with _session_context(session) as db:
        action = db.scalar(
            select(PendingAction).where(
                PendingAction.line_user_id == user_id,
                PendingAction.action_type == "undo_delete",
                PendingAction.snapshot_transaction_id == transaction_id,
                PendingAction.expires_at > current_time,
            )
        )
        if (
            action is None
            or action.snapshot_transaction_id is None
            or action.snapshot_transaction_type is None
            or action.snapshot_amount_satang is None
            or action.snapshot_category is None
            or action.snapshot_occurred_on is None
            or action.snapshot_created_at is None
        ):
            return None
        return action


def create_pending_action(
    line_user_id: str,
    *,
    action_type: str,
    target_transaction_id: int,
    ttl: timedelta | None = None,
    now: datetime | None = None,
    session: Session | None = None,
) -> bool:
    """Create one pending action; first successful concurrent create wins."""

    user_id = _validate_user_id(line_user_id)
    if action_type == "confirm_delete":
        if target_transaction_id < 1:
            raise ValueError("target_transaction_id must be positive")
        default_ttl = PENDING_ACTION_TTL
    elif action_type in DELETE_ALL_ACTION_TYPES:
        if target_transaction_id != DELETE_ALL_TARGET_SENTINEL:
            raise ValueError(f"{action_type} requires the delete-all sentinel")
        default_ttl = (
            WEB_CONFIRM_DELETE_ALL_TTL
            if action_type == WEB_DELETE_ALL_ACTION
            else CONFIRM_DELETE_ALL_TTL
        )
    else:
        raise ValueError(
            "action_type must be 'confirm_delete', 'confirm_delete_all' "
            "or 'web_delete_all'"
        )
    effective_ttl = default_ttl if ttl is None else ttl
    if effective_ttl <= timedelta(0):
        raise ValueError("ttl must be positive")
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    values = {
        "line_user_id": user_id,
        "action_id": uuid4().hex,
        "version": 1,
        "action_type": action_type,
        "target_transaction_id": target_transaction_id,
        "created_at": current_time,
        "expires_at": current_time + effective_ttl,
    }
    with _session_context(session) as db:
        try:
            with db.begin_nested():
                db.execute(insert(PendingAction).values(**values))
                db.flush()
        except IntegrityError:
            return False
        return True


def delete_pending_action(
    line_user_id: str,
    expected_version: int,
    *,
    expected_action_id: str,
    expected_action_type: str | None = None,
    now: datetime | None = None,
    session: Session | None = None,
) -> bool:
    """Delete the exact active action using identity and version OCC guards."""

    user_id = _validate_user_id(line_user_id)
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    conditions = [
        PendingAction.line_user_id == user_id,
        PendingAction.action_id == expected_action_id,
        PendingAction.version == expected_version,
        PendingAction.expires_at > current_time,
    ]
    if expected_action_type is not None:
        conditions.append(PendingAction.action_type == expected_action_type)
    with _session_context(session) as db:
        result = db.execute(
            delete(PendingAction)
            .where(*conditions)
            .execution_options(synchronize_session=False)
        )
        db.flush()
        return result.rowcount == 1


def invalidate_pending_action(
    line_user_id: str,
    expected_version: int,
    *,
    expected_action_id: str,
    now: datetime | None = None,
    session: Session | None = None,
) -> bool:
    """Discard an unrelated deletion confirmation action.

    ``confirm_delete`` and both delete-all types are dropped by unrelated
    state mutations; a ``confirm_ai_tx`` proposal may also be dropped this way
    when a caller chooses to.  An active ``undo_delete`` snapshot is intentionally
    preserved: unrelated transactions, edits, draft completions, and stateless
    commands must not consume the user's pending undo opportunity.
    """

    user_id = _validate_user_id(line_user_id)
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    with _session_context(session) as db:
        result = db.execute(
            delete(PendingAction)
            .where(
                PendingAction.line_user_id == user_id,
                PendingAction.action_id == expected_action_id,
                PendingAction.version == expected_version,
                PendingAction.action_type.in_(
                    ["confirm_delete", *DELETE_ALL_ACTION_TYPES, AI_PROPOSAL_ACTION]
                ),
                PendingAction.expires_at > current_time,
            )
            .execution_options(synchronize_session=False)
        )
        db.flush()
        return result.rowcount == 1


def confirm_delete_transaction(
    line_user_id: str,
    expected_version: int,
    *,
    expected_action_id: str,
    target_transaction_id: int,
    now: datetime | None = None,
    session: Session | None = None,
) -> Transaction | None:
    """Consume an exact confirmation, delete its target, and open an undo window.

    The whole confirm -> undo transition runs in one outer transaction: the
    ``confirm_delete`` row is replaced by an ``undo_delete`` snapshot and the
    target ``Transaction`` is deleted.  A missing target consumes the
    confirmation without creating an undo snapshot and returns ``None``.
    """

    user_id = _validate_user_id(line_user_id)
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)

    with _session_context(session) as db:
        action = db.scalar(
            select(PendingAction).where(
                PendingAction.line_user_id == user_id,
                PendingAction.action_id == expected_action_id,
                PendingAction.version == expected_version,
                PendingAction.action_type == "confirm_delete",
                PendingAction.target_transaction_id == target_transaction_id,
                PendingAction.expires_at > current_time,
            )
        )
        if action is None:
            raise PendingActionConflictError(
                "pending action changed during confirmation"
            )

        item = db.scalar(
            select(Transaction).where(
                Transaction.id == target_transaction_id,
                Transaction.line_user_id == user_id,
            )
        )
        if item is None:
            result = db.execute(
                delete(PendingAction)
                .where(
                    PendingAction.line_user_id == user_id,
                    PendingAction.action_id == expected_action_id,
                    PendingAction.version == expected_version,
                    PendingAction.action_type == "confirm_delete",
                    PendingAction.target_transaction_id == target_transaction_id,
                    PendingAction.expires_at > current_time,
                )
                .execution_options(synchronize_session=False)
            )
            db.flush()
            if result.rowcount == 0:
                raise PendingActionConflictError(
                    "pending action changed during confirmation"
                )
            db.expunge(action)
            return None

        result = db.execute(
            update(PendingAction)
            .where(
                PendingAction.line_user_id == user_id,
                PendingAction.action_id == expected_action_id,
                PendingAction.version == expected_version,
                PendingAction.action_type == "confirm_delete",
                PendingAction.target_transaction_id == target_transaction_id,
                PendingAction.expires_at > current_time,
            )
            .execution_options(synchronize_session=False)
            .values(
                action_type="undo_delete",
                version=expected_version + 1,
                snapshot_transaction_id=item.id,
                snapshot_account_id=item.account_id,
                snapshot_to_account_id=item.to_account_id,
                snapshot_transaction_type=item.transaction_type,
                snapshot_amount_satang=item.amount_satang,
                snapshot_category=item.category,
                snapshot_description=item.description,
                snapshot_occurred_on=item.occurred_on,
                snapshot_occurred_time=item.occurred_time,
                snapshot_created_at=item.created_at,
                expires_at=current_time + UNDO_DELETE_TTL,
            )
        )
        if result.rowcount == 0:
            raise PendingActionConflictError(
                "pending action changed during confirmation"
            )

        db.expire(action)
        db.delete(item)
        db.flush()
        _record_sheet_event(db, user_id, sheet_store.DELETED, item)
        return item


def replace_pending_action_with_confirm(
    line_user_id: str,
    expected_version: int,
    *,
    expected_action_id: str,
    expected_action_type: str,
    target_transaction_id: int,
    now: datetime | None = None,
    session: Session | None = None,
) -> bool:
    """OCC-safely replace the current action with a fresh ``confirm_delete``.

    Used when ``ลบล่าสุด`` arrives while an ``undo_delete`` snapshot is active:
    the stale undo opportunity is intentionally discarded and re-pointed at the
    current latest transaction.
    """

    user_id = _validate_user_id(line_user_id)
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    with _session_context(session) as db:
        result = db.execute(
            update(PendingAction)
            .where(
                PendingAction.line_user_id == user_id,
                PendingAction.action_id == expected_action_id,
                PendingAction.version == expected_version,
                PendingAction.action_type == expected_action_type,
                PendingAction.expires_at > current_time,
            )
            .execution_options(synchronize_session=False)
            .values(
                action_id=uuid4().hex,
                version=expected_version + 1,
                action_type="confirm_delete",
                target_transaction_id=target_transaction_id,
                snapshot_transaction_id=None,
                snapshot_account_id=None,
                snapshot_to_account_id=None,
                snapshot_transaction_type=None,
                snapshot_amount_satang=None,
                snapshot_category=None,
                snapshot_description=None,
                snapshot_occurred_on=None,
                snapshot_occurred_time=None,
                snapshot_created_at=None,
                created_at=current_time,
                expires_at=current_time + CONFIRM_DELETE_TTL,
            )
        )
        db.flush()
        return result.rowcount == 1


def replace_pending_action_with_delete_all(
    line_user_id: str,
    expected_version: int,
    *,
    expected_action_id: str,
    expected_action_type: str,
    new_action_type: str = CHAT_DELETE_ALL_ACTION,
    ttl: timedelta | None = None,
    now: datetime | None = None,
    session: Session | None = None,
) -> bool:
    """OCC-safely replace the current action with a fresh delete-all confirmation.

    Used when delete-all is requested (chat or Mini App) while any other action
    (a single-delete confirmation, an undo snapshot, or a previous delete-all)
    is active: the stale action is intentionally discarded because a total wipe
    abandons it.  ``new_action_type`` records which channel may confirm it.
    """

    user_id = _validate_user_id(line_user_id)
    if new_action_type not in DELETE_ALL_ACTION_TYPES:
        raise ValueError("new_action_type must be a delete-all action type")
    effective_ttl = CONFIRM_DELETE_ALL_TTL if ttl is None else ttl
    if effective_ttl <= timedelta(0):
        raise ValueError("ttl must be positive")
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    with _session_context(session) as db:
        result = db.execute(
            update(PendingAction)
            .where(
                PendingAction.line_user_id == user_id,
                PendingAction.action_id == expected_action_id,
                PendingAction.version == expected_version,
                PendingAction.action_type == expected_action_type,
                PendingAction.expires_at > current_time,
            )
            .execution_options(synchronize_session=False)
            .values(
                action_id=uuid4().hex,
                version=expected_version + 1,
                action_type=new_action_type,
                target_transaction_id=DELETE_ALL_TARGET_SENTINEL,
                snapshot_transaction_id=None,
                snapshot_account_id=None,
                snapshot_to_account_id=None,
                snapshot_transaction_type=None,
                snapshot_amount_satang=None,
                snapshot_category=None,
                snapshot_description=None,
                snapshot_occurred_on=None,
                snapshot_occurred_time=None,
                snapshot_created_at=None,
                created_at=current_time,
                expires_at=current_time + effective_ttl,
            )
        )
        db.flush()
        return result.rowcount == 1


# ---------------------------------------------------------------------------
# Phase 4B: AI consent, usage limits and the ``confirm_ai_tx`` proposal.
#
# None of these functions sees message text or AI output text beyond the
# already-validated proposal fields; they never log.


class AiReserveStatus(str, Enum):
    ALLOWED = "allowed"
    USER_LIMIT = "user_limit"
    GLOBAL_LIMIT = "global_limit"


@dataclass(frozen=True)
class AiReservation:
    status: AiReserveStatus
    # True at most once per Bangkok day per user, on the first refused reservation.
    notify_limit: bool = False

    @property
    def allowed(self) -> bool:
        return self.status == AiReserveStatus.ALLOWED


class AiProposalOutcome(str, Enum):
    SAVED = "saved"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    NOT_FOUND = "not_found"


@dataclass(frozen=True)
class AiProposalResult:
    outcome: AiProposalOutcome
    transaction: Transaction | None = None


def _aware_utc(now: datetime | None) -> datetime:
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    return current_time


def _dialect_insert(db: Session):
    return postgresql_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert


ANTHROPIC_HOST = "api.anthropic.com"


def get_ai_consent(
    line_user_id: str, *, provider: str = ANTHROPIC_HOST, session: Session | None = None
) -> bool | None:
    """True/False for a recorded decision, ``None`` when the user was never asked."""

    decision = get_ai_consent_decision(line_user_id, provider=provider, session=session)
    return decision[0] if decision is not None else None


def get_ai_consent_decision(
    line_user_id: str, *, provider: str = ANTHROPIC_HOST, session: Session | None = None
) -> tuple[bool, datetime] | None:
    """A yes counts only for the recipient it was given to; a no stays a no."""

    user_id = _validate_user_id(line_user_id)
    with _session_context(session) as db:
        row = db.get(AiConsent, user_id, populate_existing=True)
        if row is None or (row.consented and (row.provider or ANTHROPIC_HOST) != provider):
            return None
        return bool(row.consented), row.decided_at


def set_ai_consent(
    line_user_id: str,
    consented: bool,
    *,
    provider: str = ANTHROPIC_HOST,
    now: datetime | None = None,
    session: Session | None = None,
) -> None:
    """Record (or change) the user's AI decision with its timestamp; latest wins."""

    user_id = _validate_user_id(line_user_id)
    if not isinstance(consented, bool):
        raise TypeError("consented must be a bool")
    current_time = _aware_utc(now)
    with _session_context(session) as db:
        values = {"consented": consented, "provider": provider,
                  "decided_at": current_time, "updated_at": current_time}
        statement = _dialect_insert(db)(AiConsent).values(line_user_id=user_id, **values)
        db.execute(statement.on_conflict_do_update(index_elements=["line_user_id"], set_=values))
        db.flush()


def _validate_limit(value: int, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative int")
    return value


def reserve_ai_call(
    line_user_id: str,
    *,
    daily_limit: int,
    monthly_limit: int,
    now: datetime | None = None,
    session: Session | None = None,
) -> AiReservation:
    """Atomically count one AI call BEFORE it is made, or refuse it.

    The per-user counter covers one Bangkok calendar day and the system-wide
    counter one Bangkok calendar month.  Each increment is a single guarded
    ``UPDATE ... SET call_count = call_count + 1 WHERE call_count < limit`` so
    concurrent webhooks can never exceed a limit.  If the user is under their
    limit but the global one is hit, the user's increment is undone in the
    same transaction.  A refusal sets ``notify_limit`` only the first time per
    Bangkok day (``last_limit_notice_on``).
    """

    user_id = _validate_user_id(line_user_id)
    _validate_limit(daily_limit, "daily_limit")
    _validate_limit(monthly_limit, "monthly_limit")
    day = _aware_utc(now).astimezone(BANGKOK).date()
    month = f"{day.year:04d}-{day.month:02d}"
    with _session_context(session) as db:
        insert_row = _dialect_insert(db)
        db.execute(
            insert_row(AiUsage)
            .values(line_user_id=user_id, day=day, call_count=0, last_limit_notice_on=None)
            .on_conflict_do_nothing(index_elements=["line_user_id"])
        )
        # A new Bangkok day starts a fresh per-user count.
        db.execute(
            update(AiUsage)
            .where(AiUsage.line_user_id == user_id, AiUsage.day != day)
            .values(day=day, call_count=0)
            .execution_options(synchronize_session=False)
        )
        user_ok = db.execute(
            update(AiUsage)
            .where(
                AiUsage.line_user_id == user_id,
                AiUsage.day == day,
                AiUsage.call_count < daily_limit,
            )
            .values(call_count=AiUsage.call_count + 1)
            .execution_options(synchronize_session=False)
        ).rowcount == 1
        if not user_ok:
            status = AiReserveStatus.USER_LIMIT
        else:
            db.execute(
                insert_row(AiUsageMonthly)
                .values(month=month, call_count=0)
                .on_conflict_do_nothing(index_elements=["month"])
            )
            global_ok = db.execute(
                update(AiUsageMonthly)
                .where(AiUsageMonthly.month == month, AiUsageMonthly.call_count < monthly_limit)
                .values(call_count=AiUsageMonthly.call_count + 1)
                .execution_options(synchronize_session=False)
            ).rowcount == 1
            if global_ok:
                db.flush()
                return AiReservation(AiReserveStatus.ALLOWED)
            db.execute(
                update(AiUsage)
                .where(
                    AiUsage.line_user_id == user_id,
                    AiUsage.day == day,
                    AiUsage.call_count > 0,
                )
                .values(call_count=AiUsage.call_count - 1)
                .execution_options(synchronize_session=False)
            )
            status = AiReserveStatus.GLOBAL_LIMIT
        notify = db.execute(
            update(AiUsage)
            .where(
                AiUsage.line_user_id == user_id,
                or_(AiUsage.last_limit_notice_on.is_(None), AiUsage.last_limit_notice_on != day),
            )
            .values(last_limit_notice_on=day)
            .execution_options(synchronize_session=False)
        ).rowcount == 1
        db.flush()
        return AiReservation(status, notify_limit=notify)


def _proposal_snapshot(proposal: Any) -> dict[str, Any]:
    """Re-check a validated proposal before it is stored (defence in depth)."""

    kind = proposal.transaction_type
    if kind not in ("income", "expense"):
        raise ValueError("transaction_type must be 'income' or 'expense'")
    satang = proposal.amount_satang
    if isinstance(satang, bool) or not isinstance(satang, int) or not 0 < satang <= 99_999_999_999:
        raise ValueError("amount_satang out of range")
    if baht_to_satang(proposal.amount) != satang:
        raise ValueError("amount and amount_satang disagree")
    category = proposal.category
    if not isinstance(category, str) or not category.strip():
        raise ValueError("category is required")
    description = proposal.description
    if description is not None and (not isinstance(description, str) or len(description) > 500):
        raise ValueError("description is invalid")
    occurred_on = proposal.occurred_on
    if isinstance(occurred_on, datetime) or not isinstance(occurred_on, date):
        raise ValueError("occurred_on must be a date")
    occurred_time = proposal.occurred_time
    if occurred_time is not None and not isinstance(occurred_time, time):
        raise ValueError("occurred_time must be a time or None")
    return {
        "snapshot_transaction_id": None,
        "snapshot_transaction_type": kind,
        "snapshot_amount_satang": satang,
        "snapshot_category": category.strip(),
        "snapshot_description": description,
        "snapshot_occurred_on": occurred_on,
        "snapshot_occurred_time": occurred_time,
    }


def _load_action(db: Session, user_id: str) -> PendingAction | None:
    return db.scalar(
        select(PendingAction)
        .where(PendingAction.line_user_id == user_id)
        .execution_options(populate_existing=True)
    )


def create_ai_proposal(
    line_user_id: str,
    proposal: Any,
    *,
    now: datetime | None = None,
    session: Session | None = None,
) -> PendingAction | None:
    """Store a validated AI proposal as a ``confirm_ai_tx`` action (10-minute TTL).

    Same slot rules as ``create_pending_action``: an expired action is cleaned
    first; another ACTIVE action (confirm_delete, undo_delete, delete-all) is
    never displaced and ``None`` is returned.  An active earlier
    ``confirm_ai_tx`` is replaced in place under its id/version guard with a
    fresh ``action_id`` and ``version + 1``, so the old card's buttons stop
    working.  Returns the stored action (its ``action_id`` goes on the card).
    """

    user_id = _validate_user_id(line_user_id)
    snapshot = _proposal_snapshot(proposal)
    current_time = _aware_utc(now)
    new_values = {
        "action_id": uuid4().hex,
        "action_type": AI_PROPOSAL_ACTION,
        "target_transaction_id": AI_PROPOSAL_TARGET_SENTINEL,
        "created_at": current_time,
        "expires_at": current_time + AI_PROPOSAL_TTL,
        "snapshot_created_at": current_time,
        **snapshot,
    }
    with _session_context(session) as db:
        existing = _load_action(db, user_id)
        if existing is not None:
            expires_at = existing.expires_at
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if expires_at <= current_time:
                cleaned = db.execute(
                    delete(PendingAction)
                    .where(
                        PendingAction.line_user_id == user_id,
                        PendingAction.action_id == existing.action_id,
                        PendingAction.version == existing.version,
                        PendingAction.expires_at <= existing.expires_at,
                    )
                    .execution_options(synchronize_session=False)
                )
                db.flush()
                if cleaned.rowcount == 0:
                    raise PendingActionConflictError("pending action changed during expiry cleanup")
                db.expunge(existing)
            elif existing.action_type == AI_PROPOSAL_ACTION:
                replaced = db.execute(
                    update(PendingAction)
                    .where(
                        PendingAction.line_user_id == user_id,
                        PendingAction.action_id == existing.action_id,
                        PendingAction.version == existing.version,
                        PendingAction.action_type == AI_PROPOSAL_ACTION,
                        PendingAction.expires_at > current_time,
                    )
                    .values(version=existing.version + 1, **new_values)
                    .execution_options(synchronize_session=False)
                )
                db.flush()
                if replaced.rowcount != 1:
                    raise PendingActionConflictError("pending action changed during AI proposal")
                return _load_action(db, user_id)
            else:
                return None
        try:
            with db.begin_nested():
                db.execute(insert(PendingAction).values(line_user_id=user_id, version=1, **new_values))
                db.flush()
        except IntegrityError:
            return None
        return _load_action(db, user_id)


def _find_ai_proposal(
    db: Session, user_id: str, action_id: str, version: int | None
) -> PendingAction | None:
    action = db.scalar(
        select(PendingAction)
        .where(
            PendingAction.line_user_id == user_id,
            PendingAction.action_id == action_id,
            PendingAction.action_type == AI_PROPOSAL_ACTION,
        )
        .execution_options(populate_existing=True)
    )
    if action is None or (version is not None and action.version != version):
        return None
    return action


def get_live_ai_proposal(
    line_user_id: str, action_id: str, *, now: datetime, session: Session
) -> PendingAction | None:
    """Read an owner-scoped proposal without consuming it or cleaning up expired rows."""
    action = _find_ai_proposal(session, _validate_user_id(line_user_id), action_id, None)
    if action is None or _aware_utc(action.expires_at) <= _aware_utc(now):
        return None
    return action


def _consume_ai_proposal(
    db: Session, user_id: str, action: PendingAction, current_time: datetime
) -> AiProposalOutcome | None:
    """Delete the proposal under OCC; ``None`` means it was consumed now."""

    expires_at = action.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    guard = [
        PendingAction.line_user_id == user_id,
        PendingAction.action_id == action.action_id,
        PendingAction.version == action.version,
        PendingAction.action_type == AI_PROPOSAL_ACTION,
    ]
    if expires_at <= current_time:
        db.execute(
            delete(PendingAction)
            .where(*guard, PendingAction.expires_at <= action.expires_at)
            .execution_options(synchronize_session=False)
        )
        db.flush()
        db.expunge(action)
        return AiProposalOutcome.EXPIRED
    consumed = db.execute(
        delete(PendingAction)
        .where(*guard, PendingAction.expires_at > current_time)
        .execution_options(synchronize_session=False)
    )
    db.flush()
    db.expunge(action)
    return None if consumed.rowcount == 1 else AiProposalOutcome.NOT_FOUND


def confirm_ai_proposal(
    line_user_id: str,
    expected_action_id: str,
    expected_version: int | None = None,
    *,
    now: datetime | None = None,
    session: Session | None = None,
) -> AiProposalResult:
    """[บันทึก]: consume the exact proposal and write its Transaction atomically.

    The action row is deleted first under its id/version/type/expiry guard and
    only then is the transaction inserted through ``add_transaction`` in the
    SAME session transaction, so a second (or concurrent) press finds nothing
    and writes nothing.  ``action_id`` is rotated on every replacement, so it
    alone identifies one proposal; ``expected_version`` is checked when given.
    """

    user_id = _validate_user_id(line_user_id)
    current_time = _aware_utc(now)
    with _session_context(session) as db:
        lock_user_category_references(user_id, session=db)
        action = _find_ai_proposal(db, user_id, expected_action_id, expected_version)
        if action is None:
            return AiProposalResult(AiProposalOutcome.NOT_FOUND)
        kind = action.snapshot_transaction_type
        satang = action.snapshot_amount_satang
        category = action.snapshot_category
        description = action.snapshot_description
        occurred_on = action.snapshot_occurred_on
        occurred_time = action.snapshot_occurred_time
        outcome = _consume_ai_proposal(db, user_id, action, current_time)
        if outcome is not None:
            return AiProposalResult(outcome)
        if kind is None or satang is None or category is None or occurred_on is None:
            return AiProposalResult(AiProposalOutcome.NOT_FOUND)
        item = add_transaction(
            user_id,
            kind,
            Decimal(int(satang)).scaleb(-2),
            category,
            description=description,
            occurred_on=occurred_on,
            occurred_time=occurred_time,
            session=db,
        )
        return AiProposalResult(AiProposalOutcome.SAVED, item)


def cancel_ai_proposal(
    line_user_id: str,
    expected_action_id: str,
    expected_version: int | None = None,
    *,
    now: datetime | None = None,
    session: Session | None = None,
) -> AiProposalOutcome:
    """[ยกเลิก]: drop the exact proposal; nothing is written."""

    user_id = _validate_user_id(line_user_id)
    current_time = _aware_utc(now)
    with _session_context(session) as db:
        action = _find_ai_proposal(db, user_id, expected_action_id, expected_version)
        if action is None:
            return AiProposalOutcome.NOT_FOUND
        outcome = _consume_ai_proposal(db, user_id, action, current_time)
        return AiProposalOutcome.CANCELLED if outcome is None else outcome


def execute_delete_all(
    line_user_id: str,
    expected_version: int,
    *,
    expected_action_id: str,
    action_type: str = CHAT_DELETE_ALL_ACTION,
    now: datetime | None = None,
    session: Session | None = None,
) -> None:
    """Atomically consume an exact delete-all confirmation and wipe user data.

    ``action_type`` is the confirming channel's own type, so one channel can
    never consume the other's confirmation.  The confirmation row is deleted
    with identity/version/type/expiry OCC guards.  Only when that succeeds are
    the user's transactions, savings goal, pending draft, export capabilities,
    feedback, learned keywords, custom categories, hidden default categories, the
    start-page answers, AI consent and per-user AI usage removed, in the same
    transaction and every statement scoped
    by ``line_user_id``.  Global webhook-idempotency records are deliberately
    never touched.
    """

    user_id = _validate_user_id(line_user_id)
    if action_type not in DELETE_ALL_ACTION_TYPES:
        raise ValueError("action_type must be a delete-all action type")
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    with _session_context(session) as db:
        lock_user_category_references(user_id, session=db)
        consumed = db.execute(
            delete(PendingAction)
            .where(
                PendingAction.line_user_id == user_id,
                PendingAction.action_id == expected_action_id,
                PendingAction.version == expected_version,
                PendingAction.action_type == action_type,
                PendingAction.expires_at > current_time,
            )
            .execution_options(synchronize_session=False)
        )
        db.flush()
        if consumed.rowcount == 0:
            raise PendingActionConflictError(
                "pending action changed during delete-all"
            )
        for model in (
            PendingTransaction,
            SavingsGoal,
            Transaction,
            Account,
            ExportToken,
            UserFeedback,
            ProblemReport,
            UserCategory,
            HiddenDefaultCategory,
            OnboardingProfile,
            AiConsent,
            AiConsentPrompt,
            AiUsage,
        ):
            db.execute(
                delete(model)
                .where(model.line_user_id == user_id)
                .execution_options(synchronize_session=False)
            )
        # The rows already in the user's Google Sheet are theirs and stay.
        sheet_store.close_for_delete_all(user_id, now=current_time, session=db)
        # The system-wide AiUsageMonthly counter holds no user ID and stays.
        clear_keywords(user_id, session=db)
        # Pseudonymous pilot telemetry (no-op when PILOT_SALT is unset).
        delete_pilot_events_for_user(db, user_id)
        db.flush()


def get_user_data_summary(
    line_user_id: str,
    *,
    now: datetime | None = None,
    session: Session | None = None,
) -> UserDataSummary:
    """Report whether a user still has anything delete-all would remove."""

    user_id = _validate_user_id(line_user_id)
    current_time = now or datetime.now(timezone.utc)
    current_time = (
        current_time.replace(tzinfo=timezone.utc)
        if current_time.tzinfo is None
        else current_time.astimezone(timezone.utc)
    )
    with _session_context(session) as db:
        transaction_count = int(
            db.scalar(
                select(func.count(Transaction.id)).where(
                    Transaction.line_user_id == user_id
                )
            )
            or 0
        )
        has_goal = (
            db.scalar(
                select(SavingsGoal.id).where(SavingsGoal.line_user_id == user_id)
            )
            is not None
        )
        has_draft = db.get(PendingTransaction, user_id) is not None
        has_action = db.get(PendingAction, user_id) is not None
        has_live_export_token = db.scalar(
            select(ExportToken.id).where(
                ExportToken.line_user_id == user_id,
                ExportToken.expires_at > current_time,
            ).limit(1)
        ) is not None
        has_feedback = db.scalar(
            select(UserFeedback.id).where(UserFeedback.line_user_id == user_id).limit(1)
        ) is not None
        has_problem_reports = db.scalar(
            select(ProblemReport.id)
            .where(ProblemReport.line_user_id == user_id)
            .limit(1)
        ) is not None
        has_keywords = db.scalar(
            select(UserKeyword.keyword).where(UserKeyword.line_user_id == user_id).limit(1)
        ) is not None
        has_categories = db.scalar(
            select(UserCategory.id).where(UserCategory.line_user_id == user_id).limit(1)
        ) is not None
        has_accounts = db.scalar(select(Account.id).where(Account.line_user_id == user_id).limit(1)) is not None
        has_onboarding = (
            db.get(OnboardingProfile, user_id) is not None
            or db.scalar(select(HiddenDefaultCategory.name).where(
                HiddenDefaultCategory.line_user_id == user_id).limit(1)) is not None
        )
        has_sheet_link = sheet_store.has_linked_sheet(user_id, session=db)
        has_ai_data = (
            db.get(AiConsent, user_id) is not None
            or db.get(AiUsage, user_id) is not None
            or db.get(AiConsentPrompt, user_id) is not None
        )
    return UserDataSummary(
        transaction_count=transaction_count,
        has_savings_goal=has_goal,
        has_pending_transaction=has_draft,
        has_pending_action=has_action,
        has_live_export_token=has_live_export_token,
        has_feedback=has_feedback,
        has_problem_reports=has_problem_reports,
        has_keywords=has_keywords,
        has_ai_data=has_ai_data,
        has_categories=has_categories,
        has_accounts=has_accounts,
        has_onboarding=has_onboarding,
        has_sheet_link=has_sheet_link,
    )


def restore_deleted_transaction(
    line_user_id: str,
    expected_version: int,
    *,
    expected_action_id: str,
    now: datetime | None = None,
    session: Session | None = None,
) -> RestoreResult:
    """Consume an exact ``undo_delete`` and restore its snapshot verbatim.

    The action is consumed conditionally; the row is reinserted under its exact
    original id inside a nested savepoint.  An id collision rolls back only the
    insert while leaving the action consumed, yielding a deterministic
    ``ID_COLLISION`` outcome.
    """

    user_id = _validate_user_id(line_user_id)
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)

    with _session_context(session) as db:
        lock_user_category_references(user_id, session=db)
        action = db.scalar(
            select(PendingAction).where(
                PendingAction.line_user_id == user_id,
                PendingAction.action_id == expected_action_id,
                PendingAction.version == expected_version,
                PendingAction.action_type == "undo_delete",
                PendingAction.expires_at > current_time,
            )
        )
        if action is None:
            raise PendingActionConflictError(
                "pending action changed during undo"
            )
        if (
            action.snapshot_transaction_id is None
            or action.snapshot_transaction_type is None
            or action.snapshot_amount_satang is None
            or action.snapshot_category is None
            or action.snapshot_occurred_on is None
            or action.snapshot_created_at is None
        ):
            raise PendingActionConflictError("undo snapshot is incomplete")

        consumed = db.execute(
            delete(PendingAction)
            .where(
                PendingAction.line_user_id == user_id,
                PendingAction.action_id == expected_action_id,
                PendingAction.version == expected_version,
                PendingAction.action_type == "undo_delete",
                PendingAction.expires_at > current_time,
            )
            .execution_options(synchronize_session=False)
        )
        db.flush()
        if consumed.rowcount == 0:
            raise PendingActionConflictError(
                "pending action changed during undo"
            )
        db.expunge(action)

        values = {
            "id": action.snapshot_transaction_id,
            "line_user_id": user_id,
            "transaction_type": action.snapshot_transaction_type,
            "account_id": action.snapshot_account_id,
            "to_account_id": action.snapshot_to_account_id,
            "amount_satang": action.snapshot_amount_satang,
            "category": action.snapshot_category,
            "description": action.snapshot_description,
            "occurred_on": action.snapshot_occurred_on,
            "occurred_time": action.snapshot_occurred_time,
            "created_at": action.snapshot_created_at,
        }
        restored = Transaction(**values)
        try:
            with db.begin_nested():
                db.add(restored)
                db.flush()
        except IntegrityError:
            return RestoreResult(RestoreOutcome.ID_COLLISION)
        _record_sheet_event(db, user_id, sheet_store.RESTORED, restored)
        return RestoreResult(RestoreOutcome.RESTORED, restored)


def get_transaction(
    line_user_id: str,
    transaction_id: int,
    *,
    session: Session | None = None,
) -> Transaction | None:
    user_id = _validate_user_id(line_user_id)
    with _session_context(session) as db:
        return db.scalar(
            select(Transaction).where(
                Transaction.id == transaction_id,
                Transaction.line_user_id == user_id,
            )
        )


def _drop_confirm_delete_for(user_id: str, transaction_id: int, db: Session) -> None:
    """A pending "ลบล่าสุด" must not act on a row that changed or no longer exists."""

    action = db.get(PendingAction, user_id)
    if (
        action is not None
        and action.action_type == "confirm_delete"
        and action.target_transaction_id == transaction_id
    ):
        db.delete(action)


def update_transaction(
    line_user_id: str,
    transaction_id: int,
    *,
    transaction_type: str,
    amount: MoneyInput,
    category: str,
    description: str | None,
    occurred_on: date,
    occurred_time: time | None = None,
    account_id: AccountSelection = ACCOUNT_OMITTED,
    to_account_id: AccountSelection = ACCOUNT_OMITTED,
    session: Session | None = None,
    now: datetime | None = None,
) -> Transaction | None:
    """Replace every editable field of one of the user's transactions by id."""

    user_id = _validate_user_id(line_user_id)
    kind = transaction_type.strip().lower()
    if kind not in {"income", "expense", "transfer"}:
        raise ValueError("invalid transaction type")
    amount_satang = baht_to_satang(amount)
    category_value = TRANSFER_CATEGORY if kind == "transfer" else category.strip()
    if not category_value:
        raise ValueError("category is required")
    with _session_context(session) as db:
        lock_user_category_references(user_id, session=db)
        item = get_transaction(user_id, transaction_id, session=db)
        if item is None:
            return None
        category_changed = item.category != category_value
        source, destination = _transaction_accounts(db, user_id, kind, account_id, to_account_id, current=item)
        _remember_before_edit(item, now)
        item.transaction_type = kind
        item.account_id, item.to_account_id = source, destination
        item.amount_satang = amount_satang
        item.category = category_value
        item.description = description.strip() if description and description.strip() else None
        item.occurred_on = occurred_on
        item.occurred_time = occurred_time
        _drop_confirm_delete_for(user_id, transaction_id, db)
        db.flush()
        if category_changed and kind != "transfer":
            remember_keyword(user_id, item.description, kind, category_value, now=now, session=db)
        _record_sheet_event(db, user_id, sheet_store.EDITED, item)
        return item


def delete_transaction_by_id(
    line_user_id: str,
    transaction_id: int,
    *,
    session: Session | None = None,
) -> bool:
    """Delete one of the user's transactions by id; False when it is not theirs or gone."""

    user_id = _validate_user_id(line_user_id)
    with _session_context(session) as db:
        item = get_transaction(user_id, transaction_id, session=db)
        if item is None:
            return False
        db.delete(item)
        _drop_confirm_delete_for(user_id, transaction_id, db)
        db.flush()
        _record_sheet_event(db, user_id, sheet_store.DELETED, item)
        return True


def category_month_total(
    line_user_id: str,
    transaction_type: str,
    category: str,
    year: int,
    month: int,
    *,
    session: Session | None = None,
) -> tuple[int, int]:
    """Return (this category's satang, all satang of this type) for one month."""

    user_id = _validate_user_id(line_user_id)
    _validate_transaction_type(transaction_type)
    start, end = _month_bounds(year, month)
    with _session_context(session) as db:
        rows = db.execute(
            select(Transaction.category, func.coalesce(func.sum(Transaction.amount_satang), 0))
            .where(
                Transaction.line_user_id == user_id,
                Transaction.transaction_type == transaction_type,
                Transaction.occurred_on >= start,
                Transaction.occurred_on <= end,
            )
            .group_by(Transaction.category)
        ).all()
    totals = {row[0]: int(row[1]) for row in rows}
    return totals.get(category, 0), sum(totals.values())


def _read_any_pending_action(user_id: str, session: Session) -> PendingAction | None:
    """Current pending action regardless of expiry (seam for concurrency tests)."""

    return session.get(PendingAction, user_id)


def delete_transaction_with_undo(
    line_user_id: str,
    transaction_id: int,
    *,
    now: datetime | None = None,
    session: Session | None = None,
) -> DeleteWithUndoResult:
    """Delete one exact transaction and open a fresh undo window in one transaction.

    Any existing pending action is superseded (removed by its exact identity and
    version); the pending transaction draft is left untouched.
    """

    user_id = _validate_user_id(line_user_id)
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)

    with _session_context(session) as db:
        lock_user_category_references(user_id, session=db)
        item = db.scalar(
            select(Transaction).where(
                Transaction.id == transaction_id,
                Transaction.line_user_id == user_id,
            )
        )
        if item is None:
            return DeleteWithUndoResult(DeleteOutcome.NOT_FOUND)

        existing = _read_any_pending_action(user_id, db)
        if existing is not None:
            result = db.execute(
                delete(PendingAction)
                .where(
                    PendingAction.line_user_id == user_id,
                    PendingAction.action_id == existing.action_id,
                    PendingAction.version == existing.version,
                )
                .execution_options(synchronize_session=False)
            )
            db.flush()
            if result.rowcount == 0:
                raise PendingActionConflictError("pending action changed during delete")
            db.expunge(existing)

        action_id = uuid4().hex
        try:
            with db.begin_nested():
                db.execute(
                    insert(PendingAction).values(
                        line_user_id=user_id,
                        action_id=action_id,
                        version=1,
                        action_type="undo_delete",
                        target_transaction_id=item.id,
                        created_at=current_time,
                        expires_at=current_time + UNDO_DELETE_TTL,
                        snapshot_transaction_id=item.id,
                        snapshot_account_id=item.account_id,
                        snapshot_to_account_id=item.to_account_id,
                        snapshot_transaction_type=item.transaction_type,
                        snapshot_amount_satang=item.amount_satang,
                        snapshot_category=item.category,
                        snapshot_description=item.description,
                        snapshot_occurred_on=item.occurred_on,
                        snapshot_occurred_time=item.occurred_time,
                        snapshot_created_at=item.created_at,
                    )
                )
                db.flush()
        except IntegrityError as exc:
            raise PendingActionConflictError("pending action created concurrently") from exc

        db.delete(item)
        db.flush()
        _record_sheet_event(db, user_id, sheet_store.DELETED, item)
        return DeleteWithUndoResult(DeleteOutcome.DELETED, item, action_id)


def get_latest_transaction(
    line_user_id: str, *, session: Session | None = None, include_transfers: bool = True,
) -> Transaction | None:
    user_id = _validate_user_id(line_user_id)
    statement = (
        select(Transaction)
        .where(Transaction.line_user_id == user_id)
        .order_by(Transaction.created_at.desc(), Transaction.id.desc())
        .limit(1)
    )
    if not include_transfers:
        statement = statement.where(Transaction.transaction_type.in_(("income", "expense")))
    with _session_context(session) as db:
        return db.scalar(statement)


def mark_webhook_processed(
    webhook_event_id: str, *, session: Session | None = None
) -> bool:
    """Atomically claim an event, returning False when it was claimed before.

    The unique primary key makes this safe when LINE retries the same webhook or
    two workers receive it at nearly the same time.
    """

    event_id = webhook_event_id.strip()
    if not event_id:
        raise ValueError("webhook_event_id is required")

    with _session_context(session) as db:
        dialect_name = db.get_bind().dialect.name
        if dialect_name == "sqlite":
            statement = sqlite_insert(ProcessedWebhookEvent).values(
                webhook_event_id=event_id
            ).on_conflict_do_nothing(index_elements=["webhook_event_id"])
            result = db.execute(statement)
            db.flush()
            return result.rowcount == 1
        if dialect_name == "postgresql":
            statement = (
                postgresql_insert(ProcessedWebhookEvent)
                .values(webhook_event_id=event_id)
                .on_conflict_do_nothing(index_elements=["webhook_event_id"])
                .returning(ProcessedWebhookEvent.webhook_event_id)
            )
            result = db.execute(statement)
            db.flush()
            return result.scalar_one_or_none() is not None
        try:
            # A SAVEPOINT contains the uniqueness error when the caller supplied
            # a session that is doing other work in the same transaction.
            with db.begin_nested():
                db.add(ProcessedWebhookEvent(webhook_event_id=event_id))
                db.flush()
        except IntegrityError:
            return False
        return True


def get_webhook_event(
    webhook_event_id: str, *, session: Session | None = None
) -> ProcessedWebhookEvent | None:
    event_id = webhook_event_id.strip()
    if not event_id:
        raise ValueError("webhook_event_id is required")
    with _session_context(session) as db:
        return db.get(ProcessedWebhookEvent, event_id)


def set_webhook_response(
    webhook_event_id: str,
    response_text: str,
    *,
    messages_json: str | None = None,
    session: Session | None = None,
) -> ProcessedWebhookEvent:
    text = response_text.strip()
    if not text:
        raise ValueError("response_text is required")
    with _session_context(session) as db:
        event = db.get(ProcessedWebhookEvent, webhook_event_id.strip())
        if event is None:
            raise LookupError("webhook event not found")
        event.response_text = text
        event.response_messages = messages_json
        db.flush()
        return event


def mark_webhook_replied(
    webhook_event_id: str, *, session: Session | None = None
) -> ProcessedWebhookEvent:
    with _session_context(session) as db:
        event = db.get(ProcessedWebhookEvent, webhook_event_id.strip())
        if event is None:
            raise LookupError("webhook event not found")
        event.reply_sent = True
        # The cache exists only to retry an unsent reply. Once sent, drop it so
        # transaction text, cards and export links do not linger; the row itself
        # stays as the dedupe record.
        event.response_text = None
        event.response_messages = None
        db.flush()
        return event


def purge_expired_records(
    session: Session,
    now: datetime,
    webhook_ttl_days: int = PROCESSED_WEBHOOK_TTL_DAYS,
) -> PurgeResult:
    """Delete data past its retention window, for every user.

    Only successfully answered webhook events older than the TTL are deleted:
    they are dedupe records, so the TTL must stay far beyond LINE's redelivery
    window. Unsent events are never deleted. Export tokens go once expired.
    Reply caches left on sent events (rows written before they were cleared on
    send) are emptied whatever their age. The caller owns the transaction.
    """

    if webhook_ttl_days < 1:
        raise ValueError("webhook_ttl_days must be at least 1")
    current_time = (
        now.replace(tzinfo=timezone.utc)
        if now.tzinfo is None
        else now.astimezone(timezone.utc)
    )
    cutoff = current_time - timedelta(days=webhook_ttl_days)
    # SQLite returns naive datetimes, so criteria must not be re-evaluated in
    # Python against objects already loaded in the session.
    options = {"synchronize_session": False}
    events = session.execute(
        delete(ProcessedWebhookEvent).where(
            ProcessedWebhookEvent.reply_sent.is_(True),
            ProcessedWebhookEvent.processed_at < cutoff,
        ),
        execution_options=options,
    )
    tokens = session.execute(
        delete(ExportToken).where(ExportToken.expires_at <= current_time),
        execution_options=options,
    )
    caches = session.execute(
        update(ProcessedWebhookEvent)
        .where(
            ProcessedWebhookEvent.reply_sent.is_(True),
            ~ProcessedWebhookEvent.webhook_event_id.startswith("web:"),
            or_(
                ProcessedWebhookEvent.response_text.is_not(None),
                ProcessedWebhookEvent.response_messages.is_not(None),
            ),
        )
        .values(response_text=None, response_messages=None),
        execution_options=options,
    )
    sheet_store.purge(current_time, session=session)
    return PurgeResult(
        webhook_events_deleted=events.rowcount,
        export_tokens_deleted=tokens.rowcount,
        webhook_caches_cleared=caches.rowcount,
    )
