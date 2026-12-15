"""Database models for MooToon.

Money is persisted as integer satang.  This avoids the rounding errors that can
occur when a database or Python represents money as a floating-point number.
"""

from __future__ import annotations

from datetime import date, datetime, time, timezone
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, query_expression


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("amount_satang > 0", name="ck_transactions_positive_amount"),
        CheckConstraint(
            "transaction_type IN ('income', 'expense', 'transfer')",
            name="ck_transactions_valid_type",
        ),
        CheckConstraint(
            "(transaction_type = 'transfer' AND to_account_id IS NOT NULL "
            "AND (account_id IS NULL OR account_id <> to_account_id)) OR "
            "(transaction_type <> 'transfer' AND to_account_id IS NULL)",
            name="ck_transactions_account_sides",
        ),
        Index(
            "ix_transactions_user_date_created",
            "line_user_id",
            "occurred_on",
            "created_at",
        ),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    line_user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    transaction_type: Mapped[str] = mapped_column(String(16), nullable=False)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"), nullable=True)
    to_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"), nullable=True)
    amount_satang: Mapped[int] = mapped_column(BigInteger, nullable=False)
    category: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False, default=date.today)
    occurred_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    # What the latest edit replaced (JSON), so the next "แก้แล้ว" card can strike it through.
    edited_from: Mapped[str | None] = mapped_column(Text, nullable=True)
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    export_account_name: Mapped[str | None] = query_expression()
    export_to_account_name: Mapped[str | None] = query_expression()

    @property
    def amount(self) -> Decimal:
        """Amount expressed in baht as an exact Decimal."""

        return Decimal(self.amount_satang) / Decimal(100)


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("line_user_id", "name", name="uq_accounts_owner_name"),
        CheckConstraint("length(name) BETWEEN 1 AND 40", name="ck_accounts_name_length"),
        CheckConstraint("kind IN ('cash', 'savings', 'debt', 'other')", name="ck_accounts_kind"),
        CheckConstraint(
            "(kind = 'debt' AND opening_balance_satang <= 0) OR "
            "(kind <> 'debt' AND opening_balance_satang >= 0)",
            name="ck_accounts_opening_balance",
        ),
        Index("ix_accounts_one_main", "line_user_id", unique=True,
              postgresql_where=text("is_main"), sqlite_where=text("is_main")),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    line_user_id: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(String(40), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    icon: Mapped[str] = mapped_column(String(32), nullable=False)
    hue: Mapped[str] = mapped_column(String(16), nullable=False)
    opening_balance_satang: Mapped[int] = mapped_column(BigInteger, nullable=False)
    is_main: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sort: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class UserKeyword(Base):
    """An owner-scoped exact description learned from a category correction."""

    __tablename__ = "user_keywords"
    __table_args__ = (
        CheckConstraint(
            "transaction_type IN ('income', 'expense')", name="ck_user_keywords_valid_type"
        ),
    )

    line_user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    keyword: Mapped[str] = mapped_column(String(500), primary_key=True)
    transaction_type: Mapped[str] = mapped_column(String(16), nullable=False)
    category: Mapped[str] = mapped_column(String(100), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class UserCategory(Base):
    """A custom category and its explicit matching words, owned by one user."""

    __tablename__ = "user_categories"
    __table_args__ = (
        CheckConstraint(
            "transaction_type IN ('income', 'expense')", name="ck_user_categories_valid_type"
        ),
        CheckConstraint("length(name) BETWEEN 1 AND 40", name="ck_user_categories_name_length"),
        UniqueConstraint("line_user_id", "transaction_type", "name", name="uq_user_categories_owner_type_name"),
        # Prevent a deleted creation's idempotency key from resolving to a new row.
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    line_user_id: Mapped[str] = mapped_column(String(128), nullable=False)
    transaction_type: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(40), nullable=False)
    icon: Mapped[str] = mapped_column(String(32), nullable=False)
    hue: Mapped[str] = mapped_column(String(16), nullable=False)
    keywords: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    sort: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class ExportToken(Base):
    """Revocable export capability; only its SHA-256 hash is stored here."""

    __tablename__ = "export_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    line_user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PendingTransaction(Base):
    __tablename__ = "pending_transactions"
    __table_args__ = (
        CheckConstraint(
            "transaction_type IS NULL OR transaction_type IN ('income', 'expense')",
            name="ck_pending_transactions_valid_type",
        ),
        CheckConstraint(
            "amount_satang IS NULL OR amount_satang > 0",
            name="ck_pending_transactions_positive_amount",
        ),
        CheckConstraint("version > 0", name="ck_pending_transactions_positive_version"),
    )

    line_user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    draft_id: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    transaction_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    amount_satang: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    inference_rule: Mapped[str | None] = mapped_column(String(100), nullable=True)
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False)
    occurred_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    @property
    def amount(self) -> Decimal | None:
        if self.amount_satang is None:
            return None
        return Decimal(self.amount_satang) / Decimal(100)


class PendingAction(Base):
    """Temporary state for a user action that requires confirmation."""

    __tablename__ = "pending_actions"
    __table_args__ = (
        CheckConstraint("version > 0", name="ck_pending_actions_positive_version"),
    )

    line_user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    action_id: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    action_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target_transaction_id: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    # Phase 1E undo snapshot. All NULL for ``confirm_delete``; populated for
    # ``undo_delete`` so a deleted transaction can be restored byte-for-byte,
    # and for ``confirm_ai_tx`` (Phase 4B) to hold the AI-proposed values
    # (``snapshot_transaction_id`` NULL, ``target_transaction_id`` = 0).
    snapshot_transaction_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    snapshot_account_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    snapshot_to_account_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    snapshot_transaction_type: Mapped[str | None] = mapped_column(
        String(16), nullable=True
    )
    snapshot_amount_satang: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    snapshot_category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    snapshot_description: Mapped[str | None] = mapped_column(String(500), nullable=True)
    snapshot_occurred_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    snapshot_occurred_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    snapshot_created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class HiddenDefaultCategory(Base):
    """A default category the owner does not want in the Mini App's pickers.

    Pickers only: the rules, the AI and saved transactions never read this table.
    Removed by Delete All.
    """

    __tablename__ = "hidden_default_categories"

    # The primary key is the whole row, so a category can be hidden only once.
    line_user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    transaction_type: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), primary_key=True)


class OnboardingProfile(Base):
    """Written when the user finishes the Mini App's start page (/app/start).

    ``completed_at`` is the first time; ``source`` is the latest answer to "where did
    you hear about MooTun", or NULL when skipped. Removed by Delete All.
    """

    __tablename__ = "onboarding_profiles"

    line_user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    source: Mapped[str | None] = mapped_column(String(32), nullable=True)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AiConsent(Base):
    """The owner's opt-in decision for AI-assisted reading (Phase 4B).

    One row per user, written only when the user presses [ยินยอม] / [ไม่ใช้]
    or toggles it in Settings.  No row means "never asked".  Removed by
    Delete All.
    """

    __tablename__ = "ai_consent"

    line_user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    consented: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # Host that the user agreed to send text to; NULL (older rows) = Anthropic.
    provider: Mapped[str | None] = mapped_column(String(255), nullable=True)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AiConsentPrompt(Base):
    """Rows from when the consent card was sent with a user's first answer.

    Nothing writes this table now; Delete All still removes a user's row.
    """

    __tablename__ = "ai_consent_prompt"

    line_user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    provider: Mapped[str] = mapped_column(String(255), nullable=False)
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AiUsage(Base):
    """Per-user AI call counter for one Bangkok day, plus the limit-notice day.

    A single row per user: when ``day`` is not today (Bangkok) the counter is
    reset before the next reservation.  Holds no message text.  Removed by
    Delete All.
    """

    __tablename__ = "ai_usage"
    __table_args__ = (
        CheckConstraint("call_count >= 0", name="ck_ai_usage_nonnegative_count"),
    )

    line_user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    call_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_limit_notice_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class AiUsageMonthly(Base):
    """System-wide AI call counter per Bangkok month ('YYYY-MM'); no user ID."""

    __tablename__ = "ai_usage_monthly"
    __table_args__ = (
        CheckConstraint("call_count >= 0", name="ck_ai_usage_monthly_nonnegative_count"),
    )

    month: Mapped[str] = mapped_column(String(7), primary_key=True)
    call_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class SheetLink(Base):
    """One user's link to a Google Sheet they own (Phase 7).

    ``pending`` holds the code the user must type into the sheet; ``active`` and ``error`` are
    proven links; ``closed`` is what Delete All leaves for a moment, without a LINE user ID, so
    one last event can be sent. Several users may link the same spreadsheet.
    """

    __tablename__ = "sheet_links"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'active', 'error', 'closed')", name="ck_sheet_links_status"),
        CheckConstraint("(line_user_id IS NULL) = (status = 'closed')", name="ck_sheet_links_owner"),
        # An outbox row or a late response must never meet a newer link with a reused id.
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    line_user_id: Mapped[str | None] = mapped_column(String(128), nullable=True, unique=True)
    spreadsheet_id: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    # Shown in the sheet only when the user chose to turn it on.
    nickname: Mapped[str | None] = mapped_column(String(40), nullable=True)
    challenge_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    verify_code: Mapped[str | None] = mapped_column(String(6), nullable=True)
    code_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    code_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    linked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # The current error was already told in chat / in the Mini App.
    chat_told: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    web_told: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class SheetOutbox(Base):
    """One transaction event waiting to become a row in the user's sheet.

    Written in the same DB transaction as the change it describes. ``payload`` is the row's
    content without any LINE ID and is emptied once sent.
    """

    __tablename__ = "sheet_outbox"
    __table_args__ = (
        CheckConstraint(
            "event IN ('created', 'edited', 'deleted', 'restored', 'deleted_all')", name="ck_sheet_outbox_event"),
        Index("ix_sheet_outbox_unsent", "link_id", "id",
              postgresql_where=text("sent_at IS NULL"), sqlite_where=text("sent_at IS NULL")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    link_id: Mapped[int] = mapped_column(ForeignKey("sheet_links.id"), nullable=False)
    # Also the first column in the sheet, so a retry can see that a row already arrived.
    event_key: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    event: Mapped[str] = mapped_column(String(16), nullable=False)
    payload: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    leased_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(32), nullable=True)


class SavingsGoal(Base):
    __tablename__ = "savings_goals"
    __table_args__ = (
        UniqueConstraint("line_user_id", name="uq_savings_goals_line_user_id"),
        CheckConstraint("target_satang > 0", name="ck_savings_goals_positive_target"),
        CheckConstraint("saved_satang >= 0", name="ck_savings_goals_nonnegative_saved"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    line_user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    target_satang: Mapped[int] = mapped_column(BigInteger, nullable=False)
    saved_satang: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    @property
    def target_amount(self) -> Decimal:
        return Decimal(self.target_satang) / Decimal(100)

    @property
    def saved_amount(self) -> Decimal:
        return Decimal(self.saved_satang) / Decimal(100)

    @property
    def remaining_amount(self) -> Decimal:
        return max(self.target_amount - self.saved_amount, Decimal("0.00"))


class UserFeedback(Base):
    __tablename__ = "user_feedback"
    __table_args__ = (
        CheckConstraint(
            "rating >= 1 AND rating <= 5", name="ck_user_feedback_valid_rating"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    line_user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    comment: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


def _new_problem_report_id() -> str:
    return uuid4().hex


class ProblemReport(Base):
    """User-owned, append-only problem report (Phase 1J).

    Stores only the body the user volunteered, its owner and the UTC receipt
    time.  The public reference ``PR-<id>`` is the opaque uuid4 hex id and
    encodes no user identity.  Excluded from CSV export; removed by Delete All.
    """

    __tablename__ = "problem_reports"
    __table_args__ = (
        CheckConstraint(
            "length(body) >= 1 AND length(body) <= 1000",
            name="ck_problem_reports_body_length",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(32), primary_key=True, default=_new_problem_report_id
    )
    line_user_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    body: Mapped[str] = mapped_column(String(1000), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


PILOT_EVENT_KINDS = (
    "active",
    "save",
    "save_from_draft",
    "draft",
    "unresolved",
    "edit",
    "delete_latest",
)


class PilotEvent(Base):
    """Pseudonymous pilot telemetry (goal #3), written only when PILOT_SALT is set.

    Holds a one-way HMAC-SHA256 cohort id, an event kind and a Bangkok-day
    bucket.  Deliberately has no LINE user ID, name, message text, amount,
    category or timestamp finer than a day.  Removed by Delete All.
    """

    __tablename__ = "pilot_events"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('active', 'save', 'save_from_draft', 'draft', "
            "'unresolved', 'edit', 'delete_latest')",
            name="ck_pilot_events_valid_kind",
        ),
        Index("ix_pilot_events_cohort_day", "cohort_id", "day"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cohort_id: Mapped[str] = mapped_column(String(64), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False)


class ProcessedWebhookEvent(Base):
    """Durable idempotency record for a LINE webhook event."""

    __tablename__ = "processed_webhook_events"

    webhook_event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    response_text: Mapped[str | None] = mapped_column(String(5000), nullable=True)
    # JSON list of the exact LINE messages sent, so redelivery replays cards too.
    response_messages: Mapped[str | None] = mapped_column(Text, nullable=True)
    reply_sent: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
