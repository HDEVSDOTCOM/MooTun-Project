from __future__ import annotations

import csv
import hmac
import io
import asyncio
import json
import logging
import os
import re
import threading
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal
from functools import cached_property
from hashlib import sha256
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from dotenv import load_dotenv
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session

import ai_parser
import sheet_store
import sheet_sync
import sheets_api
import webapp_sheets
from export_rows import EXPORT_HEADER, export_row
from account_rules import MAIN_ACCOUNT_NAME
from dashboard import DashboardCategory, GoalProgress, account_card, batch_card, dashboard_carousel, recent_card
from database import init_db, session_scope
from flex import (
    NOTICE_MAX_LINES,
    MonthTotal,
    ai_proposal_card,
    compose_card,
    confirm_quick_reply,
    deleted_card,
    direction_quick_reply,
    help_quick_reply,
    notice_button,
    savings_card,
    transaction_card,
)
from insights import advice, greeting
from line_api import (
    LineAPIError,
    LineRequestError,
    reply_messages,
    start_loading,
    verify_webhook_signature,
)
from media import icon_urls, media_url
from pilot_metrics import record_event as record_pilot_event
from messages import (
    AI_CANCELLED,
    CANCEL_COMMAND,
    CONFIRM_COMMAND,
    Card,
    DOWNLOAD_BUTTON,
    EXPORT_NO_DATA_CARD,
    EXPORT_READY_CARD,
    EXPORT_UNAVAILABLE_CARD,
    HELP_COMMAND,
    UNKNOWN_EXAMPLE,
    UNKNOWN_EXAMPLE_BUTTON,
    RETRY_CARD,
    card_unknown,
    ALREADY_DELETED_CARD,
    DELETE_ALL_CANCELLED_CARD,
    DELETE_ALL_EXPIRED_CARD,
    DELETE_ALL_NO_DATA_CARD,
    DELETE_ALL_SUCCESS_CARD,
    DELETE_CANCELLED_CARD,
    DELETE_EXPIRED_CARD,
    DELETE_LATEST_COMMAND,
    DELETE_ALL_COMMAND,
    DELETE_MISSING_CARD,
    DELETE_NOT_CONFIRMED_CARD,
    INVALID_FOLLOWUP_CARD,
    NOT_DELETED_CARD,
    NOTHING_TO_DELETE_CARD,
    NOTHING_TO_EDIT_CARD,
    PENDING_CANCELLED_CARD,
    PENDING_CONFLICT_CARD,
    UNDO_BUTTON_EXPIRED_CARD,
    UNDO_COLLISION_CARD,
    UNDO_EXPIRED_CARD,
    UNDO_UNAVAILABLE_CARD,
    card_account_prompt,
    card_batch_error,
    card_delete_all_confirmation,
    card_delete_confirmation,
    card_pending_prompt,
    FEEDBACK_EXAMPLE,
    FEEDBACK_EXAMPLE_BUTTON,
    FEEDBACK_INSTRUCTION_CARD,
    FEEDBACK_INVALID_RATING_CARD,
    FEEDBACK_TOO_LONG_CARD,
    HELP_CARD,
    NO_SAVINGS_GOAL_CARD,
    PROBLEM_INSTRUCTION_CARD,
    PROBLEM_TOO_LONG_CARD,
    RECENT_EMPTY_CARD,
    SAVINGS_EXAMPLE,
    SAVINGS_EXAMPLE_BUTTON,
    SAVINGS_TITLES,
    SHEET_COMMANDS,
    SHEET_LINK_BUTTON,
    SHEET_LINK_CARD,
    SHEET_STOPPED_BUTTON,
    card_sheet_stopped,
    card_feedback_success,
    card_help_topic,
    card_problem_report_success,
    AI_CONSENT_DECLINED,
    AI_CONSENT_GRANTED,
    AI_EXPIRED,
    AI_LIMIT_NOTICE,
    AI_PROPOSAL_TITLE,
    Notice,
    HELP_TOPIC_ALT,
    format_amount,
    format_already_deleted,
    format_batch_confirmation,
    format_batch_error,
    format_compose_prompt,
    format_not_deleted,
    format_undo_button_expired,
    format_buddhist_date,
    format_buddhist_month,
    format_delete_all_cancelled,
    format_delete_all_confirmation_prompt,
    format_delete_all_expired,
    format_delete_all_no_data,
    format_delete_all_success,
    format_delete_confirmation_prompt,
    format_delete_not_confirmed_yet,
    format_delete_success,
    format_edit_confirmation,
    format_export_link,
    format_export_no_data,
    format_export_unavailable,
    format_feedback_comment_too_long,
    format_feedback_instruction,
    format_feedback_invalid_rating,
    format_feedback_success,
    format_help_message,
    format_monthly_summary,
    format_no_savings_goal,
    format_problem_report_instruction,
    format_problem_report_success,
    format_problem_report_too_long,
    format_savings_added,
    format_savings_goal_created,
    format_invalid_followup,
    format_pending_conflict,
    format_pending_transaction_prompt,
    format_recent_transactions,
    format_savings_goal,
    format_transaction_confirmation,
    format_undo_expired,
    format_undo_id_collision,
    format_undo_restored,
    format_undo_unavailable,
    format_unknown_message,
)
from parser import (
    AccountCommandError,
    BatchCommand,
    BatchError,
    CommandKind,
    EditLatestCommand,
    FOLLOWUP_CONFLICT_REASON,
    FeedbackCommand,
    FeedbackError,
    IncompleteCommand,
    InvalidFeedbackCommand,
    InvalidOnboardingCommand,
    InvalidProblemReportCommand,
    MONTHLY_SUMMARY_PHRASES,
    PartialEditLatestCommand,
    ProblemReportError,
    SavingsGoalCommand,
    SavingsProgressCommand,
    SimpleCommand,
    TransactionCommand,
    UnresolvedCommand,
    UnresolvedEditCommand,
    parse_batch,
    parse_command,
    parse_followup,
    parse_onboarding,
    parse_problem_report,
)
from postback import (
    COMPOSE_KEYBOARD_DATA,
    AiCancel,
    AiConsent,
    AiSave,
    ComposePrompt,
    DeleteTx,
    HelpTopic,
    PostbackCommand,
    Undo,
    parse_postback,
)
from replies import (
    Reply,
    ai_consent_reply,
    ai_notice_reply,
    as_reply,
    card_reply,
    onboarding_usage_reply,
    start_ready_reply,
    welcome_reply,
)
from repository import (
    ACCOUNT_OMITTED,
    AI_PROPOSAL_ACTION,
    AiProposalOutcome,
    cancel_ai_proposal,
    confirm_ai_proposal,
    create_ai_proposal,
    get_ai_consent,
    reserve_ai_call,
    set_ai_consent,
    DELETE_ALL_ACTION_TYPES,
    DELETE_ALL_TARGET_SENTINEL,
    DeleteOutcome,
    PendingActionConflictError,
    PendingActionState,
    PendingTransactionConflictError,
    RestoreOutcome,
    account_balances,
    add_savings_progress,
    add_problem_report,
    add_transaction,
    add_user_feedback,
    category_month_total,
    category_totals,
    confirm_delete_transaction,
    create_export_token,
    create_pending_action,
    create_pending_transaction,
    daily_totals,
    delete_pending_action,
    delete_pending_transaction,
    delete_transaction_with_undo,
    execute_delete_all,
    fetch_export_transactions,
    get_account,
    get_latest_transaction,
    get_pending_action,
    get_savings_goal,
    get_pending_transaction,
    get_transaction,
    get_user_data_summary,
    get_webhook_event,
    list_recent_transactions,
    list_account_names,
    list_user_categories,
    load_category_styles,
    load_directional_lexicons,
    lock_user_category_references,
    mark_webhook_processed,
    mark_webhook_replied,
    peek_undo_delete_action,
    purge_expired_records,
    monthly_summary,
    month_to_date_comparison,
    recent_edit_before,
    recording_streak,
    replace_pending_action_with_confirm,
    replace_pending_action_with_delete_all,
    restore_deleted_transaction,
    set_savings_goal,
    set_webhook_response,
    top_expense_comparison,
    invalidate_pending_action,
    update_latest_transaction,
    update_latest_transaction_fields,
    update_pending_transaction,
)
from webapp_auth import (
    BASE_URL_ENV_NAMES,
    VERIFY_TIMEOUT_SECONDS,
    WebAccessLogFilter,
    WebAppConfig,
    export_base_url,
    new_verify_cache,
)
from webapp_routes import register_webapp


logger = logging.getLogger("mootoon")
BANGKOK = ZoneInfo("Asia/Bangkok")
PENDING_ACTION_RETRY_REPLY = "มีข้อความอื่นเข้ามาพร้อมกัน กรุณาส่งข้อความเดิมอีกครั้ง"
PENDING_ACTION_EXPIRED_REPLY = 'คำสั่งลบหมดเวลาแล้ว หากยังต้องการลบ กรุณาพิมพ์ "ลบล่าสุด" อีกครั้ง'

load_dotenv()
LOADING_MIN_SECONDS = 0.8
PURGE_INTERVAL_SECONDS = 3600.0
_purge_lock = threading.Lock()
_last_purge_at: float | None = None
LINE_CHANNEL_SECRET = os.getenv("LINE_CHANNEL_SECRET", "")
LINE_CHANNEL_ACCESS_TOKEN = os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "")


def _export_base_url() -> str | None:
    """Validate the configured HTTPS base; there is no development fallback."""

    return export_base_url()


def _on_serverless() -> bool:
    """Vercel sets ``VERCEL=1``; there a daily cron purges, not each instance."""

    return bool(os.getenv("VERCEL"))


def run_retention_purge() -> None:
    """Best-effort retention cleanup, at most once per interval; never raises."""

    global _last_purge_at
    with _purge_lock:
        started = time.monotonic()
        if _last_purge_at is not None and started - _last_purge_at < PURGE_INTERVAL_SECONDS:
            return
        # Claimed before running, so a failing database is not retried per request.
        _last_purge_at = started
    try:
        with session_scope() as session:
            purge_expired_records(session, datetime.now(timezone.utc))
    except Exception as exc:  # noqa: BLE001 - housekeeping must never break the app
        logger.warning("Retention purge failed: %s", type(exc).__name__)


@asynccontextmanager
async def lifespan(application: FastAPI):
    if os.getenv("ENVIRONMENT") == "production":
        missing = [
            name
            for name in ("LINE_CHANNEL_SECRET", "LINE_CHANNEL_ACCESS_TOKEN", "DATABASE_URL")
            if not os.getenv(name)
        ]
        if not any(os.getenv(name) for name in BASE_URL_ENV_NAMES):
            missing.append(" or ".join(BASE_URL_ENV_NAMES))
        if missing:
            raise RuntimeError(f"Missing production environment variables: {', '.join(missing)}")
    _export_base_url()
    init_db()
    if not _on_serverless():
        run_retention_purge()
    application.state.webapp_config = WebAppConfig.from_environment()
    application.state.webapp_verify_cache = new_verify_cache()
    await sheets_api.open_client()
    access_logger = logging.getLogger("uvicorn.access")
    access_filter = WebAccessLogFilter()
    access_logger.addFilter(access_filter)
    try:
        # HTTPX's default transport has no automatic retries; verified claims use a bounded 60s hashed-token LRU cache.
        async with httpx.AsyncClient(timeout=VERIFY_TIMEOUT_SECONDS) as client:
            application.state.webapp_verify_client = client
            yield
    finally:
        await sheets_api.close_client()
        application.state.webapp_verify_cache.clear()
        access_logger.removeFilter(access_filter)


app = FastAPI(title="MooToon LINE Bot", lifespan=lifespan)
register_webapp(app)
app.include_router(webapp_sheets.router)


def _account_route(owner: str, account_id: int | None, to_account_id: int | None, session: Session) -> str:
    source = get_account(owner, account_id, session=session) if account_id is not None else None
    destination = get_account(owner, to_account_id, session=session) if to_account_id is not None else None
    if destination is not None:
        return f"{source.name if source is not None else MAIN_ACCOUNT_NAME} → {destination.name}"
    return source.name if source is not None else ""


def _transaction_data(item: Any, session: Session) -> dict[str, Any]:
    return {
        "type": item.transaction_type,
        "amount": item.amount,
        "category": item.category,
        "date": item.occurred_on,
        "occurred_time": item.occurred_time,
        "note": item.description,
        "account_route": _account_route(item.line_user_id, item.account_id, item.to_account_id, session),
    }


def _liff_id() -> str | None:
    return os.getenv("MINIAPP_DEVELOPING_LIFF_ID", "").strip() or None


def _media_base_url() -> str | None:
    try:
        return _export_base_url()
    except RuntimeError:
        return None


def _card_image(pose: str) -> str | None:
    return media_url(pose, _media_base_url())


def _chat_icons() -> dict[str, str]:
    return icon_urls(_media_base_url())


def _help_chips() -> tuple[dict, ...]:
    """The 5 Help quick replies, with their icons when they can be served."""

    return help_quick_reply(_chat_icons())


def _card(
    card: Card,
    *,
    alt: str | None = None,
    buttons: tuple[dict, ...] | list[dict] = (),
    quick_reply: tuple[dict, ...] = (),
    link: tuple[str, str] | None = None,
    max_lines: int = NOTICE_MAX_LINES,
) -> Reply:
    """A ``messages.Card`` as a reply. ``alt`` keeps the plain wording for notifications and replay."""

    return card_reply(card, base_url=_media_base_url(), alt=alt, buttons=buttons, quick_reply=quick_reply,
                      link=link, max_lines=max_lines)


def _retry_reply() -> Reply:
    """Another message arrived at the same time; nothing was changed, so the user sends it again."""

    return _card(RETRY_CARD, alt=PENDING_ACTION_RETRY_REPLY)


def _unknown_reply(reason: str | None = None) -> Reply:
    """Group 1: the bot could not read the message. The example button only fills in the keyboard."""

    example = notice_button(UNKNOWN_EXAMPLE_BUTTON, data=COMPOSE_KEYBOARD_DATA, fill_in=UNKNOWN_EXAMPLE)
    help_button = notice_button(HELP_COMMAND, text=HELP_COMMAND, style="secondary")
    return _card(card_unknown(reason), alt=format_unknown_message(reason), buttons=(example, help_button))


def _sheet_link_reply() -> Reply:
    """"เชื่อมชีต": the steps themselves live in the Mini App's settings."""

    liff_id = _liff_id()
    button = (notice_button(SHEET_LINK_BUTTON, uri=f"https://liff.line.me/{liff_id}/settings?section=sheets"),
              ) if liff_id else ()
    return _card(SHEET_LINK_CARD, buttons=button)


def _with_sheet_notice(reply: Reply, line_user_id: str, session: Session) -> Reply:
    """Add one last card, once, when sending to the user's sheet has stopped."""

    reason = sheet_store.take_chat_notice(line_user_id, session=session)
    if reason is None:
        return reply
    liff_id = _liff_id()
    button = (notice_button(SHEET_STOPPED_BUTTON, uri=f"https://liff.line.me/{liff_id}/settings?section=sheets"),
              ) if liff_id else ()
    notice = _card(card_sheet_stopped(reason), buttons=button)

    def append(node: Reply) -> Reply:
        return replace(node, then=append(node.then) if node.then is not None else notice)

    return append(reply)


def _confirm_buttons() -> tuple[dict, ...]:
    """[ยืนยัน] and [ยกเลิก] send the exact words the user would type, so the text path decides."""

    return (notice_button(CONFIRM_COMMAND, text=CONFIRM_COMMAND, style="danger"),
            notice_button(CANCEL_COMMAND, text=CANCEL_COMMAND, style="secondary"))


def _cancel_buttons() -> tuple[dict, ...]:
    return (notice_button(CANCEL_COMMAND, text=CANCEL_COMMAND, style="secondary"),)


def _retry_button(command: str) -> tuple[dict, ...]:
    return (notice_button(command, text=command),)


def _delete_prompt(item: Any, session: Session) -> Reply:
    data = _transaction_data(item, session)
    return _card(card_delete_confirmation(data), alt=format_delete_confirmation_prompt(data),
                 buttons=_confirm_buttons(), quick_reply=confirm_quick_reply())


def _example_button(label: str, text: str) -> tuple[dict, ...]:
    """A button that only types ``text`` into the keyboard; nothing is sent until the user does."""

    return (notice_button(label, data=COMPOSE_KEYBOARD_DATA, fill_in=text),)


def _no_savings_goal_reply() -> Reply:
    return _card(NO_SAVINGS_GOAL_CARD, alt=format_no_savings_goal(),
                 buttons=_example_button(SAVINGS_EXAMPLE_BUTTON, SAVINGS_EXAMPLE))


def _savings_reply(variant: str, goal: Any, alt: str) -> Reply:
    """Group 4: the goal with its progress bar; the pig celebrates once the goal is reached."""

    target = Decimal(str(goal.target_amount))
    saved = Decimal(str(goal.saved_amount))
    reached = target > 0 and saved >= target
    base_url = _media_base_url()
    pose = "celebrate" if reached else "savings"
    card = savings_card(
        SAVINGS_TITLES["reached" if reached else variant], goal.title, saved=saved, target=target,
        due=format_buddhist_date(goal.deadline) if goal.deadline else "",
        kind="info" if variant == "view" and not reached else "success",
        pose_url=media_url(pose, base_url), icons=_chat_icons(),
    )
    return Reply(alt, flex=card)


def _card_context(line_user_id: str, item: Any, session: Session) -> tuple[dict[str, Any], MonthTotal]:
    """Card fields plus this category's total for the Bangkok month of ``occurred_on``."""

    day = item.occurred_on
    category_satang, type_total = (0, 0) if item.transaction_type == "transfer" else category_month_total(
        line_user_id, item.transaction_type, item.category, day.year, day.month, session=session
    )
    fields = {**_transaction_data(item, session), "id": item.id}
    return fields, MonthTotal(category_satang, type_total)


def _transaction_reply(
    variant: str, text: str, line_user_id: str, item: Any, session: Session,
    *, before: dict[str, Any] | None = None,
) -> Reply:
    tx, total = _card_context(line_user_id, item, session)
    card = transaction_card(variant, tx, total, liff_id=_liff_id(), image_url=_card_image(variant),
                            before=before, icons=_chat_icons(),
                            styles=load_category_styles(line_user_id, session=session))
    return Reply(text, flex=card)


def _edited_reply(line_user_id: str, item: Any, session: Session) -> Reply:
    """The "แก้แล้ว" card, with the values a recent edit replaced struck through."""

    before = recent_edit_before(item, now=_utc_now())
    if before is not None:
        before["account_route"] = _account_route(
            line_user_id, before.get("account_id"), before.get("to_account_id"), session,
        )
    text = format_edit_confirmation(_transaction_data(item, session), before=before)
    return _transaction_reply("edit", text, line_user_id, item, session, before=before)


def _deleted_reply(line_user_id: str, item: Any, action_id: str | None, session: Session) -> Reply:
    text = format_delete_success(_transaction_data(item, session))
    tx, total = _card_context(line_user_id, item, session)
    return Reply(text, flex=deleted_card(tx, total, action_id=action_id, image_url=_card_image("delete"),
                                          icons=_chat_icons(),
                                          styles=load_category_styles(line_user_id, session=session)))


def _pending_prompt(*, amount: Any, description: str | None) -> Reply:
    # The chips are the answer buttons, exactly as before the prompt became a card.
    return _card(
        card_pending_prompt(amount=amount, description=description),
        alt=format_pending_transaction_prompt(amount=amount, description=description),
        quick_reply=direction_quick_reply() if amount is not None else (),
    )


def _goal_data(goal: Any) -> dict[str, Any]:
    return {
        "name": goal.title,
        "target": goal.target_amount,
        "saved": goal.saved_amount,
        "due_date": goal.deadline,
    }


def _event_datetime(timestamp_ms: object) -> datetime:
    if isinstance(timestamp_ms, (int, float)):
        try:
            return datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            pass
    return datetime.now(timezone.utc)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _thai_month_label(moment: datetime) -> str:
    local = moment.astimezone(BANGKOK)
    return format_buddhist_month(local)


def _dashboard_reply(line_user_id: str, event_time: datetime, session: Session) -> Reply:
    today = event_time.astimezone(BANGKOK).date()
    month = _thai_month_label(event_time)
    summary = monthly_summary(line_user_id, today.year, today.month, session=session)
    daily = daily_totals(line_user_id, today.year, today.month, session=session)
    categories = [
        DashboardCategory(row["category"], row["satang"], kind)
        for kind in ("expense", "income")
        for row in category_totals(line_user_id, today.year, today.month, kind, session=session)
    ]
    streak = recording_streak(line_user_id, now=event_time, session=session)
    goal = get_savings_goal(line_user_id, session=session)
    tips = advice(
        today, daily.current, streak,
        top_category=top_expense_comparison(line_user_id, today, session=session),
        remaining_satang=goal.target_satang - goal.saved_satang if goal else 0,
        deadline=goal.deadline if goal else None,
    )
    card = dashboard_carousel(
        month=month, income=int(summary["income"] * 100), expense=int(summary["expense"] * 100),
        comparison=month_to_date_comparison(daily, today), categories=categories,
        streak=streak, salutation=greeting(event_time), advice=tips,
        goal=GoalProgress(goal.title, goal.saved_satang, goal.target_satang, goal.deadline) if goal else None,
        daily=daily.current, today=today, liff_id=_liff_id(), icons=_chat_icons(),
        styles=load_category_styles(line_user_id, session=session),
        accounts=account_balances(line_user_id, session=session),
    )
    return Reply(format_monthly_summary({**summary, "month": month}), flex=card)


# Sent by the Mini App (as the user) after an edit or delete opened from a chat card, so
# the chat gets a fresh card. Nine digits at most keeps the id inside a 32-bit integer.
EDIT_RECEIPT = re.compile(r"แก้รายการ #([1-9][0-9]{0,8}) แล้ว")
DELETE_RECEIPT = re.compile(r"ลบรายการ #([1-9][0-9]{0,8}) แล้ว")
# Sent the same way when the start page (/app/start) is finished. Must match START_RECEIPT in
# frontend/src/routes/Start.tsx.
START_RECEIPT = "ตั้งค่าหมูตุ๋นเสร็จแล้ว"


def _edit_receipt_reply(line_user_id: str, transaction_id: int, session: Session) -> str | Reply:
    item = get_transaction(line_user_id, transaction_id, session=session)
    if item is None:
        return _card(ALREADY_DELETED_CARD, alt=format_already_deleted())
    return _edited_reply(line_user_id, item, session)


def _delete_receipt_reply(
    line_user_id: str,
    transaction_id: int,
    now: datetime,
    session: Session,
) -> str | Reply:
    action = peek_undo_delete_action(line_user_id, transaction_id, now=now, session=session)
    if action is not None:
        assert action.snapshot_amount_satang is not None
        snapshot = SimpleNamespace(
            id=action.snapshot_transaction_id,
            line_user_id=line_user_id,
            account_id=action.snapshot_account_id,
            to_account_id=action.snapshot_to_account_id,
            transaction_type=action.snapshot_transaction_type,
            amount=Decimal(action.snapshot_amount_satang) / Decimal(100),
            category=action.snapshot_category,
            description=action.snapshot_description,
            occurred_on=action.snapshot_occurred_on,
            occurred_time=action.snapshot_occurred_time,
            created_at=action.snapshot_created_at,
        )
        return _deleted_reply(line_user_id, snapshot, action.action_id, session)
    if get_transaction(line_user_id, transaction_id, session=session) is not None:
        return _card(NOT_DELETED_CARD, alt=format_not_deleted())
    return _card(ALREADY_DELETED_CARD, alt=format_already_deleted())


class _ChatLexicon:
    """Read once per message, only when the parser classifies an item."""

    def __init__(self, owner: str, session: Session) -> None:
        self._owner = owner
        self._session = session

    @cached_property
    def _words(self) -> dict[str | None, dict[str, tuple[str, str]]]:
        return load_directional_lexicons(self._owner, session=self._session)

    def __call__(self, transaction_type: str | None) -> dict[str, tuple[str, str]]:
        return self._words[transaction_type]


# Phase 4B: the AI layer sits OUTSIDE the parser. The rules always run first;
# the AI only proposes and nothing is saved until the user presses [บันทึก].
# Tests inject a fake here; None means ai_parser's own httpx client.
AI_CLIENT: ai_parser.HTTPClient | None = None


@dataclass(frozen=True)
class AiRequest:
    """``handle_text_message`` asks for one AI read after its transaction commits.

    The webhook claim and the usage count are committed first with NO cached
    reply, so a redelivery during the call is claimed, answers nothing and
    never calls the AI. ``fallback`` is the exact rules-only unresolved reply.
    """

    line_user_id: str
    text: str
    event_time: datetime
    fallback: Reply
    category_map: dict[str, tuple[str, ...]]
    account_names: tuple[str, ...]


def _ai_category_map(owner: str, session: Session) -> dict[str, tuple[str, ...]]:
    names = {kind: list(defaults) for kind, defaults in ai_parser.category_lists().items()}
    for category in list_user_categories(owner, session=session):
        names[category.transaction_type].append(category.name)
    return {kind: tuple(values) for kind, values in names.items()}


def _ai_consent_reply() -> Reply:
    return ai_consent_reply(base_url=_media_base_url(), liff_id=_liff_id(), free_tier=ai_parser.is_free_tier())


def _ai_notice(notice: Notice) -> Reply:
    return ai_notice_reply(notice, base_url=_media_base_url())


def _ai_proposal_reply(proposal: ai_parser.Proposal, action_id: str, owner: str, session: Session) -> Reply:
    kind = "รายรับ" if proposal.transaction_type == "income" else "รายจ่าย"
    text = f"{AI_PROPOSAL_TITLE}\n{kind} {format_amount(proposal.amount)} บาท · {proposal.category}"
    card = ai_proposal_card(proposal, action_id=action_id, liff_id=_liff_id(), pose_url=_card_image("ai"),
                            icons=_chat_icons(),
                            styles=load_category_styles(owner, session=session))
    return Reply(text, flex=card)


def _unresolved_reply(
    line_user_id: str,
    text: str,
    event_time: datetime,
    action: Any,
    fallback: Reply,
    session: Session,
) -> str | Reply | AiRequest:
    """The existing unresolved reply, or the AI path when every condition holds.

    The two env checks and the pure money check come first, so with the kill
    switch off (or no key) nothing extra is read and the reply is unchanged.
    """

    if not ai_parser.ai_available() or not ai_parser.is_candidate(text):
        return fallback
    if action is not None and action.action_type != AI_PROPOSAL_ACTION:
        # Never displace a delete confirmation or an undo window with a proposal.
        return fallback
    consent = get_ai_consent(line_user_id, provider=ai_parser.provider_host(), session=session)
    if consent is None:
        return _ai_consent_reply()
    if not consent:
        return fallback
    reservation = reserve_ai_call(
        line_user_id,
        daily_limit=ai_parser.daily_limit_per_user(),
        monthly_limit=ai_parser.monthly_limit_global(),
        now=_utc_now(),
        session=session,
    )
    if not reservation.allowed:
        return replace(fallback, then=_ai_notice(AI_LIMIT_NOTICE)) if reservation.notify_limit else fallback
    return AiRequest(line_user_id, text, event_time, fallback, _ai_category_map(line_user_id, session),
                     tuple(list_account_names(line_user_id, session=session).values()))


def _account_choices(pairs: tuple[tuple[str, str], ...]) -> tuple[dict, ...]:
    """Quick replies that resend the whole message with one account name filled in."""

    choices = []
    for name, text in pairs:
        if len(text.encode("utf-16-le")) // 2 > 300:
            continue
        label = name.encode("utf-16-le")[:40].decode("utf-16-le", errors="ignore")
        choices.append({"type": "action", "action": {"type": "message", "label": label, "text": text}})
        if len(choices) == 13:
            break
    return tuple(choices)


def _account_prompt(command: AccountCommandError) -> Reply:
    return _card(card_account_prompt(command.reason), alt=command.reason,
                 quick_reply=_account_choices(command.choices))


def handle_text_message(
    line_user_id: str,
    text: str,
    event_time: datetime,
    session: Session,
) -> str | Reply | AiRequest:
    """Run one verified user's command and return a Thai LINE reply.

    ``AiRequest`` is returned only on the opt-in AI path (see ``_unresolved_reply``).
    """

    processing_time = _utc_now()
    normalized_text = text.strip().lower()

    # Stateless, so it runs before anything that reads or refreshes pending state.
    receipt = EDIT_RECEIPT.fullmatch(text.strip())
    if receipt is not None:
        return _edit_receipt_reply(line_user_id, int(receipt.group(1)), session)
    delete_receipt = DELETE_RECEIPT.fullmatch(text.strip())
    if delete_receipt is not None:
        return _delete_receipt_reply(
            line_user_id, int(delete_receipt.group(1)), processing_time, session
        )
    if text.strip() == START_RECEIPT:
        return start_ready_reply(base_url=_media_base_url())

    if normalized_text in MONTHLY_SUMMARY_PHRASES:
        return _dashboard_reply(line_user_id, event_time, session)
    if normalized_text == "ยอดบัญชี":
        return Reply("ยอดบัญชี", flex=account_card(account_balances(line_user_id, session=session), _liff_id()))

    # Unknown text, as before, while the feature is not configured.
    if normalized_text in SHEET_COMMANDS and sheets_api.client() is not None:
        return _sheet_link_reply()

    # Export must not touch draft/action reads that can perform expiry cleanup.
    if normalized_text == "ส่งออกข้อมูล":
        command = parse_command(text, now=event_time)
        if isinstance(command, SimpleCommand) and command.kind == CommandKind.EXPORT:
            base_url = _export_base_url()
            if base_url is None:
                return _card(EXPORT_UNAVAILABLE_CARD, alt=format_export_unavailable())
            token = create_export_token(line_user_id, now=processing_time, session=session)
            if token is None:
                return _card(EXPORT_NO_DATA_CARD, alt=format_export_no_data())
            # The address lives only in the button; the card and its altText never show it.
            download = notice_button(DOWNLOAD_BUTTON, uri=f"{base_url}/export/{token}")
            return _card(EXPORT_READY_CARD, alt=format_export_link(), buttons=(download,))

    # Onboarding must avoid financial parsing and even lazy pending expiry reads.
    onboarding = parse_onboarding(text)
    if isinstance(onboarding, InvalidOnboardingCommand):
        return onboarding_usage_reply(base_url=_media_base_url())
    if onboarding is not None:
        return welcome_reply(base_url=_media_base_url(), liff_id=_liff_id())

    # Problem reports never become financial evidence.  Invalid forms return
    # before any pending-state read (so no lazy expiry cleanup); valid ones
    # read only the pending action, never the transaction draft.
    report = parse_problem_report(text)
    if isinstance(report, InvalidProblemReportCommand):
        if report.error == ProblemReportError.TOO_LONG:
            return _card(PROBLEM_TOO_LONG_CARD, alt=format_problem_report_too_long())
        return _card(PROBLEM_INSTRUCTION_CARD, alt=format_problem_report_instruction())
    if report is not None:
        try:
            report_action = get_pending_action(
                line_user_id,
                now=processing_time,
                session=session,
            ).action
            observed_delete_all = (
                report_action
                if report_action is not None
                and report_action.action_type in DELETE_ALL_ACTION_TYPES
                else None
            )
            saved_report = add_problem_report(
                line_user_id,
                report.body,
                expected_action_id=(
                    observed_delete_all.action_id
                    if observed_delete_all is not None
                    else None
                ),
                expected_version=(
                    observed_delete_all.version
                    if observed_delete_all is not None
                    else None
                ),
                now=_utc_now(),
                session=session,
            )
        except PendingActionConflictError:
            return _retry_reply()
        return _card(card_problem_report_success(saved_report.id),
                     alt=format_problem_report_success(saved_report.id))

    # Serialize category cascades with financial commands before any pending mutation.
    lock_user_category_references(line_user_id, session=session)
    try:
        action_result = get_pending_action(
            line_user_id,
            now=processing_time,
            session=session,
        )
    except PendingActionConflictError:
        return _retry_reply()

    action = action_result.action
    action_type = (
        action.action_type if action is not None else action_result.action_type
    )
    # Includes the Mini App's delete-all and an AI proposal: chat writes discard
    # them, but only the chat-created types below can be confirmed by a chat
    # "ยืนยัน" (an AI proposal is saved only by its own [บันทึก] postback).
    pending_delete_confirmation = (
        action
        if action is not None
        and action.action_type in {"confirm_delete", *DELETE_ALL_ACTION_TYPES, AI_PROPOSAL_ACTION}
        else None
    )
    pending_delete_all = (
        action
        if action is not None and action.action_type in DELETE_ALL_ACTION_TYPES
        else None
    )

    if action_result.state == PendingActionState.EXPIRED_CLEANED:
        if normalized_text in {"ยืนยัน", "ยกเลิก"} and action_type == "confirm_delete":
            return _card(DELETE_EXPIRED_CARD, alt=PENDING_ACTION_EXPIRED_REPLY,
                         buttons=_retry_button(DELETE_LATEST_COMMAND))
        if (
            normalized_text in {"ยืนยัน", "ยกเลิก"}
            and action_type == "confirm_delete_all"
        ):
            return _card(DELETE_ALL_EXPIRED_CARD, alt=format_delete_all_expired(),
                         buttons=_retry_button(DELETE_ALL_COMMAND))
        if normalized_text == "เลิกทำ":
            if action_type == "undo_delete":
                return _card(UNDO_EXPIRED_CARD, alt=format_undo_expired())
            return _card(UNDO_UNAVAILABLE_CARD, alt=format_undo_unavailable())

    if action is not None and action.action_type == "confirm_delete":
        if normalized_text == "ยืนยัน":
            try:
                item = confirm_delete_transaction(
                    line_user_id,
                    action.version,
                    expected_action_id=action.action_id,
                    target_transaction_id=action.target_transaction_id,
                    now=_utc_now(),
                    session=session,
                )
            except PendingActionConflictError:
                return _retry_reply()
            if item is None:
                return _card(DELETE_MISSING_CARD, alt="ไม่พบรายการที่ต้องการลบ รายการอาจถูกลบไปแล้ว")
            undo = get_pending_action(line_user_id, now=_utc_now(), session=session).action
            return _deleted_reply(line_user_id, item, undo.action_id if undo is not None else None, session)
        if normalized_text == "ยกเลิก":
            if not delete_pending_action(
                line_user_id,
                action.version,
                expected_action_id=action.action_id,
                now=_utc_now(),
                session=session,
            ):
                return _retry_reply()
            return _card(DELETE_CANCELLED_CARD, alt="ยกเลิกการลบแล้ว")
        if normalized_text == "เลิกทำ":
            return _card(DELETE_NOT_CONFIRMED_CARD, alt=format_delete_not_confirmed_yet(),
                         buttons=_confirm_buttons())

    if action is not None and action.action_type == "confirm_delete_all":
        if normalized_text == "ยืนยัน":
            try:
                execute_delete_all(
                    line_user_id,
                    action.version,
                    expected_action_id=action.action_id,
                    now=_utc_now(),
                    session=session,
                )
            except PendingActionConflictError:
                return _retry_reply()
            return _card(DELETE_ALL_SUCCESS_CARD, alt=format_delete_all_success())
        if normalized_text == "ยกเลิก":
            if not delete_pending_action(
                line_user_id,
                action.version,
                expected_action_id=action.action_id,
                now=_utc_now(),
                session=session,
            ):
                return _retry_reply()
            return _card(DELETE_ALL_CANCELLED_CARD, alt=format_delete_all_cancelled())
        if normalized_text == "เลิกทำ":
            return _card(UNDO_UNAVAILABLE_CARD, alt=format_undo_unavailable())

    if action is not None and action.action_type == "undo_delete":
        if normalized_text == "เลิกทำ":
            try:
                outcome = restore_deleted_transaction(
                    line_user_id,
                    action.version,
                    expected_action_id=action.action_id,
                    now=_utc_now(),
                    session=session,
                )
            except PendingActionConflictError:
                return _retry_reply()
            if outcome.outcome == RestoreOutcome.ID_COLLISION:
                return _card(UNDO_COLLISION_CARD, alt=format_undo_id_collision())
            assert outcome.transaction is not None
            return _transaction_reply(
                "restore",
                format_undo_restored(_transaction_data(outcome.transaction, session)),
                line_user_id,
                outcome.transaction,
                session,
            )
        if normalized_text == "ยืนยัน":
            return _unknown_reply()

    if normalized_text == "เลิกทำ":
        return _card(UNDO_UNAVAILABLE_CARD, alt=format_undo_unavailable())

    try:
        pending = get_pending_transaction(
            line_user_id,
            now=processing_time,
            session=session,
        )
    except PendingTransactionConflictError:
        return _retry_reply()
    if pending is not None and normalized_text == "ยกเลิก":
        if not delete_pending_transaction(
            line_user_id,
            pending.version,
            expected_draft_id=pending.draft_id,
            now=_utc_now(),
            session=session,
        ):
            return _retry_reply()
        return _card(PENDING_CANCELLED_CARD, alt="ยกเลิกรายการที่ค้างอยู่แล้ว")

    lexicon = _ChatLexicon(line_user_id, session)
    accounts = list_account_names(line_user_id, session=session)
    batch = parse_batch(text, now=event_time, lexicon=lexicon, accounts=accounts)
    if isinstance(batch, BatchError):
        # The card's title names the offending line; the chips only appear for an unknown account.
        return _card(
            card_batch_error(batch.line_number, batch.line_text, batch.reason),
            alt=format_batch_error(batch.line_number, batch.line_text, batch.reason),
            quick_reply=_account_choices(batch.account_choices),
        )
    if isinstance(batch, BatchCommand):
        if pending_delete_confirmation is not None and not invalidate_pending_action(
            line_user_id,
            pending_delete_confirmation.version,
            expected_action_id=pending_delete_confirmation.action_id,
            now=_utc_now(),
            session=session,
        ):
            return _retry_reply()
        if pending is not None and not delete_pending_transaction(
            line_user_id,
            pending.version,
            expected_draft_id=pending.draft_id,
            now=_utc_now(),
            session=session,
        ):
            return _retry_reply()
        saved_items = [
            add_transaction(
                line_user_id,
                entry.kind.value,
                entry.amount,
                entry.category,
                description=entry.description,
                occurred_on=entry.transaction_date,
                occurred_time=entry.occurred_time,
                account_id=entry.account_id,
                to_account_id=entry.to_account_id if entry.kind == CommandKind.TRANSFER else ACCOUNT_OMITTED,
                session=session,
            )
            for entry in batch.items
        ]
        for _ in saved_items:
            record_pilot_event(session, line_user_id, "save", at=event_time)
        data = [_transaction_data(item, session) for item in saved_items]
        return Reply(format_batch_confirmation(data), flex=batch_card(
            data, _liff_id(), _chat_icons(), load_category_styles(line_user_id, session=session)))

    command = parse_command(text, now=event_time, lexicon=lexicon, accounts=accounts)
    if isinstance(command, AccountCommandError):
        return _account_prompt(command)

    # Recognized feedback, including errors, never enters draft follow-up logic.
    if isinstance(command, InvalidFeedbackCommand):
        if command.error == FeedbackError.INSTRUCTION:
            return _card(FEEDBACK_INSTRUCTION_CARD, alt=format_feedback_instruction(),
                         buttons=_example_button(FEEDBACK_EXAMPLE_BUTTON, FEEDBACK_EXAMPLE))
        if command.error == FeedbackError.COMMENT_TOO_LONG:
            return _card(FEEDBACK_TOO_LONG_CARD, alt=format_feedback_comment_too_long())
        return _card(FEEDBACK_INVALID_RATING_CARD, alt=format_feedback_invalid_rating(),
                     buttons=_example_button(FEEDBACK_EXAMPLE_BUTTON, FEEDBACK_EXAMPLE))

    if isinstance(command, FeedbackCommand):
        try:
            add_user_feedback(
                line_user_id,
                command.rating,
                comment=command.comment,
                expected_action_id=(
                    pending_delete_all.action_id if pending_delete_all is not None else None
                ),
                expected_version=(
                    pending_delete_all.version if pending_delete_all is not None else None
                ),
                now=_utc_now(),
                session=session,
            )
        except PendingActionConflictError:
            return _retry_reply()
        return _card(card_feedback_success(command.rating), alt=format_feedback_success(command.rating))

    if isinstance(command, UnresolvedEditCommand):
        return _unknown_reply(command.reason)

    if isinstance(command, PartialEditLatestCommand):
        if pending_delete_confirmation is not None and not invalidate_pending_action(
            line_user_id,
            pending_delete_confirmation.version,
            expected_action_id=pending_delete_confirmation.action_id,
            now=_utc_now(),
            session=session,
        ):
            return _retry_reply()
        item = update_latest_transaction_fields(
            line_user_id,
            amount=command.amount,
            occurred_on=command.transaction_date,
            occurred_time=command.occurred_time,
            session=session,
            now=_utc_now(),
        )
        if item is None:
            return _card(NOTHING_TO_EDIT_CARD, alt="ไม่มีรายการให้แก้ไข")
        record_pilot_event(session, line_user_id, "edit", at=event_time)
        return _edited_reply(line_user_id, item, session)

    if isinstance(command, EditLatestCommand):
        if pending_delete_confirmation is not None and not invalidate_pending_action(
            line_user_id,
            pending_delete_confirmation.version,
            expected_action_id=pending_delete_confirmation.action_id,
            now=_utc_now(),
            session=session,
        ):
            return _retry_reply()
        item = update_latest_transaction(
            line_user_id,
            command.transaction_type,
            command.amount,
            command.category,
            description=(
                None
                if command.description == "ไม่ระบุรายการ"
                else command.description
            ),
            occurred_on=(
                command.transaction_date if command.explicit_occurred_on else None
            ),
            occurred_time=command.occurred_time,
            account_id=command.account_id if command.account_explicit else ACCOUNT_OMITTED,
            to_account_id=command.to_account_id if command.transaction_type == "transfer" else ACCOUNT_OMITTED,
            session=session,
            now=_utc_now(),
        )
        if item is None:
            return _card(NOTHING_TO_EDIT_CARD, alt="ไม่มีรายการให้แก้ไข")
        record_pilot_event(session, line_user_id, "edit", at=event_time)
        return _edited_reply(line_user_id, item, session)

    from_draft = False
    if pending is not None and isinstance(command, TransactionCommand):
        if pending_delete_confirmation is not None:
            if not invalidate_pending_action(
                line_user_id,
                pending_delete_confirmation.version,
                expected_action_id=pending_delete_confirmation.action_id,
                now=_utc_now(),
                session=session,
            ):
                return _retry_reply()
            pending_delete_confirmation = None
        if not delete_pending_transaction(
            line_user_id,
            pending.version,
            expected_draft_id=pending.draft_id,
            now=_utc_now(),
            session=session,
        ):
            return _retry_reply()

    if pending is not None and isinstance(
        command,
        (IncompleteCommand, UnresolvedCommand),
    ):
        draft = IncompleteCommand(
            pending.transaction_type,
            pending.amount,
            pending.category,
            pending.occurred_on,
            pending.description,
            pending.inference_rule,
            occurred_time=pending.occurred_time,
        )
        followup = parse_followup(draft, text, now=event_time, lexicon=lexicon)
        if isinstance(followup, TransactionCommand):
            if pending_delete_confirmation is not None:
                if not invalidate_pending_action(
                    line_user_id,
                    pending_delete_confirmation.version,
                    expected_action_id=pending_delete_confirmation.action_id,
                    now=_utc_now(),
                    session=session,
                ):
                    return _retry_reply()
                pending_delete_confirmation = None
            if not delete_pending_transaction(
                line_user_id,
                pending.version,
                expected_draft_id=pending.draft_id,
                now=_utc_now(),
                session=session,
            ):
                return _retry_reply()
            command = followup
            from_draft = True
        elif isinstance(followup, IncompleteCommand):
            if not update_pending_transaction(
                line_user_id,
                pending.version,
                expected_draft_id=pending.draft_id,
                transaction_type=followup.transaction_type,
                amount=followup.amount,
                category=followup.category,
                description=followup.description,
                inference_rule=followup.inference_rule,
                occurred_time=followup.occurred_time,
                now=_utc_now(),
                session=session,
            ):
                return _retry_reply()
            return _pending_prompt(
                amount=followup.amount,
                description=followup.description,
            )
        elif followup.reason == FOLLOWUP_CONFLICT_REASON:
            return _card(PENDING_CONFLICT_CARD, alt=format_pending_conflict(), buttons=_cancel_buttons())
        else:
            return _card(INVALID_FOLLOWUP_CARD, alt=format_invalid_followup(), buttons=_cancel_buttons())

    if isinstance(command, IncompleteCommand):
        if not create_pending_transaction(
            line_user_id,
            transaction_type=command.transaction_type,
            amount=command.amount,
            category=command.category,
            description=command.description,
            occurred_on=command.transaction_date,
            occurred_time=command.occurred_time,
            inference_rule=command.inference_rule,
            now=processing_time,
            session=session,
        ):
            return _retry_reply()
        record_pilot_event(session, line_user_id, "draft", at=event_time)
        return _pending_prompt(
            amount=command.amount,
            description=command.description,
        )

    if isinstance(command, TransactionCommand):
        if pending_delete_confirmation is not None and not invalidate_pending_action(
            line_user_id,
            pending_delete_confirmation.version,
            expected_action_id=pending_delete_confirmation.action_id,
            now=_utc_now(),
            session=session,
        ):
            return _retry_reply()
        item = add_transaction(
            line_user_id,
            command.kind.value,
            command.amount,
            command.category,
            description=command.description,
            occurred_on=command.transaction_date,
            occurred_time=command.occurred_time,
            account_id=command.account_id,
            to_account_id=command.to_account_id if command.kind == CommandKind.TRANSFER else ACCOUNT_OMITTED,
            session=session,
        )
        record_pilot_event(
            session,
            line_user_id,
            "save_from_draft" if from_draft else "save",
            at=event_time,
        )
        return _transaction_reply(
            "record", format_transaction_confirmation(_transaction_data(item, session)), line_user_id, item, session
        )

    if isinstance(command, SavingsGoalCommand):
        if pending_delete_all is not None and not invalidate_pending_action(
            line_user_id,
            pending_delete_all.version,
            expected_action_id=pending_delete_all.action_id,
            now=_utc_now(),
            session=session,
        ):
            return _retry_reply()
        goal = set_savings_goal(
            line_user_id,
            command.description or "เป้าหมายการออม",
            command.amount,
            session=session,
        )
        return _savings_reply("created", goal, format_savings_goal_created(_goal_data(goal)))

    if isinstance(command, SavingsProgressCommand):
        if pending_delete_all is not None and not invalidate_pending_action(
            line_user_id,
            pending_delete_all.version,
            expected_action_id=pending_delete_all.action_id,
            now=_utc_now(),
            session=session,
        ):
            return _retry_reply()
        try:
            goal = add_savings_progress(
                line_user_id,
                command.amount,
                session=session,
            )
        except LookupError:
            return _no_savings_goal_reply()
        return _savings_reply("added", goal, format_savings_added(_goal_data(goal)))

    if isinstance(command, UnresolvedCommand):
        if command.kind == CommandKind.AMBIGUOUS:
            record_pilot_event(session, line_user_id, "unresolved", at=event_time)
            unresolved = _unknown_reply(command.reason)
        else:
            unresolved = _unknown_reply()
        return _unresolved_reply(line_user_id, text, event_time, action, unresolved, session)

    if not isinstance(command, SimpleCommand):
        return _unknown_reply()

    if command.kind == CommandKind.HELP:
        return _card(HELP_CARD, alt=format_help_message(), quick_reply=_help_chips())

    if command.kind == CommandKind.RECENT:
        items = list_recent_transactions(line_user_id, limit=10, session=session)
        data = [_transaction_data(item, session) for item in items]
        if not data:
            return _card(RECENT_EMPTY_CARD, alt=format_recent_transactions(data),
                         buttons=_example_button(UNKNOWN_EXAMPLE_BUTTON, UNKNOWN_EXAMPLE))
        return Reply(format_recent_transactions(data), flex=recent_card(
            data, _liff_id(), _chat_icons(), load_category_styles(line_user_id, session=session)))

    if command.kind == CommandKind.DELETE_ALL:
        summary = get_user_data_summary(line_user_id, now=processing_time, session=session)
        if not summary.has_any_data:
            return _card(DELETE_ALL_NO_DATA_CARD, alt=format_delete_all_no_data())
        if action is not None:
            if not replace_pending_action_with_delete_all(
                line_user_id,
                action.version,
                expected_action_id=action.action_id,
                expected_action_type=action.action_type,
                now=_utc_now(),
                session=session,
            ):
                return _retry_reply()
        elif not create_pending_action(
            line_user_id,
            action_type="confirm_delete_all",
            target_transaction_id=DELETE_ALL_TARGET_SENTINEL,
            now=_utc_now(),
            session=session,
        ):
            return _retry_reply()
        return _card(
            card_delete_all_confirmation(summary.transaction_count, sheet_linked=summary.has_sheet_link),
            alt=format_delete_all_confirmation_prompt(
                summary.transaction_count, sheet_linked=summary.has_sheet_link),
            buttons=_confirm_buttons(),
            quick_reply=confirm_quick_reply(),
        )

    if command.kind == CommandKind.DELETE_LATEST:
        item = get_latest_transaction(line_user_id, session=session)
        if action is not None and action.action_type == "undo_delete":
            if item is None:
                return _card(NOTHING_TO_DELETE_CARD, alt="ไม่มีรายการให้ลบ")
            if not replace_pending_action_with_confirm(
                line_user_id,
                action.version,
                expected_action_id=action.action_id,
                expected_action_type="undo_delete",
                target_transaction_id=item.id,
                now=_utc_now(),
                session=session,
            ):
                return _retry_reply()
            record_pilot_event(session, line_user_id, "delete_latest", at=event_time)
            return _delete_prompt(item, session)
        if pending_delete_confirmation is not None and not invalidate_pending_action(
            line_user_id,
            pending_delete_confirmation.version,
            expected_action_id=pending_delete_confirmation.action_id,
            now=_utc_now(),
            session=session,
        ):
            return _retry_reply()
        if item is None:
            return _card(NOTHING_TO_DELETE_CARD, alt="ไม่มีรายการให้ลบ")
        if not create_pending_action(
            line_user_id,
            action_type="confirm_delete",
            target_transaction_id=item.id,
            now=_utc_now(),
            session=session,
        ):
            return _retry_reply()
        record_pilot_event(session, line_user_id, "delete_latest", at=event_time)
        return _delete_prompt(item, session)

    if command.kind == CommandKind.SAVINGS_STATUS:
        goal = get_savings_goal(line_user_id, session=session)
        if goal is None:
            return _no_savings_goal_reply()
        return _savings_reply("view", goal, format_savings_goal(_goal_data(goal)))

    return _unknown_reply()


def _safe_csv_text(value: str | None) -> str:
    text = value or ""
    if text.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + text
    return text


# The fallback also sends slash-containing malformed tokens through the same
# fixed 404 response, including its no-store/nosniff headers.
@app.get("/export/{token:path}", include_in_schema=False)
@app.get("/export/{token}")
def download_export(token: str) -> Response:
    headers = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}

    def not_found() -> Response:
        return Response(
            content=b'{"detail":"Not Found"}',
            status_code=404,
            media_type="application/json",
            headers=headers,
        )

    # token_urlsafe(32) produces 43 unpadded URL-safe base64 characters.
    if re.fullmatch(r"[A-Za-z0-9_-]{43}", token) is None:
        return not_found()

    token_hash = sha256(token.encode("utf-8")).hexdigest()
    with session_scope() as session:
        items = fetch_export_transactions(token_hash, now=_utc_now(), session=session)
        if not items:
            return not_found()
        output = io.StringIO(newline="")
        writer = csv.writer(output, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(EXPORT_HEADER)
        for item in items:
            writer.writerow([
                f"{cell:.2f}" if isinstance(cell, Decimal) else _safe_csv_text(cell) for cell in export_row(item)
            ])
        content = output.getvalue().encode("utf-8-sig")

    headers["Content-Disposition"] = 'attachment; filename="mootoon_export.csv"'
    return Response(content=content, media_type="text/csv; charset=utf-8", headers=headers)


@app.get("/")
async def health_check() -> dict[str, object]:
    return {
        "status": "ok",
        "service": "mootoon-line-bot",
        "line_configured": bool(LINE_CHANNEL_SECRET and LINE_CHANNEL_ACCESS_TOKEN),
    }


@app.get("/ready")
async def readiness_check() -> dict[str, str]:
    if not LINE_CHANNEL_SECRET or not LINE_CHANNEL_ACCESS_TOKEN:
        raise HTTPException(status_code=503, detail="LINE credentials are not configured")
    try:
        with session_scope() as session:
            session.execute(sql_text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database is not ready") from exc
    return {"status": "ready"}


def _with_help_chips(messages: list[dict]) -> list[dict]:
    """Keep Help topics one tap away: add them unless the reply has its own chips.

    Applied at send time, so cached replies (including pre-chip rows) get them too.
    """

    if any("quickReply" in message for message in messages):
        return messages
    if messages[-1].get("altText") == format_compose_prompt():
        # As in the ref, the "จดเลย" card stands alone; its button opens the keyboard next.
        return messages
    *head, last = messages
    return [*head, {**last, "quickReply": {"items": list(_help_chips())}}]


async def _send_reply(reply_token: str, messages: list[dict]) -> None:
    await reply_messages(reply_token, messages, LINE_CHANNEL_ACCESS_TOKEN)


def handle_postback(
    line_user_id: str,
    command: PostbackCommand,
    event_time: datetime,
    session: Session,
) -> str | Reply:
    """Run one of MooTun's own card/quick-reply postbacks for this user only."""

    if isinstance(command, HelpTopic):
        return _card(card_help_topic(command.topic), alt=HELP_TOPIC_ALT[command.topic], max_lines=3)

    if isinstance(command, ComposePrompt):
        return Reply(format_compose_prompt(), flex=compose_card())

    if isinstance(command, (DeleteTx, Undo, AiSave)):
        # Serialize with category rename/delete before copying or restoring a
        # category name between transactions and pending snapshots.
        lock_user_category_references(line_user_id, session=session)

    if isinstance(command, DeleteTx):
        try:
            result = delete_transaction_with_undo(
                line_user_id, command.transaction_id, now=_utc_now(), session=session
            )
        except PendingActionConflictError:
            return _retry_reply()
        if result.outcome is DeleteOutcome.NOT_FOUND:
            return _card(ALREADY_DELETED_CARD, alt=format_already_deleted())
        return _deleted_reply(line_user_id, result.transaction, result.action_id, session)

    if isinstance(command, Undo):
        try:
            state = get_pending_action(line_user_id, now=_utc_now(), session=session)
        except PendingActionConflictError:
            return _retry_reply()
        action = state.action
        if (
            action is None
            or action.action_type != "undo_delete"
            or action.action_id != command.action_id
        ):
            return _card(UNDO_BUTTON_EXPIRED_CARD, alt=format_undo_button_expired())
        try:
            outcome = restore_deleted_transaction(
                line_user_id,
                action.version,
                expected_action_id=action.action_id,
                now=_utc_now(),
                session=session,
            )
        except PendingActionConflictError:
            return _retry_reply()
        if outcome.outcome == RestoreOutcome.ID_COLLISION:
            return _card(UNDO_COLLISION_CARD, alt=format_undo_id_collision())
        assert outcome.transaction is not None
        return _transaction_reply(
            "restore",
            format_undo_restored(_transaction_data(outcome.transaction, session)),
            line_user_id,
            outcome.transaction,
            session,
        )

    if isinstance(command, AiConsent):
        # Only the decision is stored; the message that led here was not kept,
        # so the user sends it again.
        set_ai_consent(
            line_user_id, command.consented,
            provider=ai_parser.provider_host(), now=_utc_now(), session=session,
        )
        return _ai_notice(AI_CONSENT_GRANTED if command.consented else AI_CONSENT_DECLINED)

    if isinstance(command, AiSave):
        # The only way a proposal becomes a transaction. OCC: a second press,
        # another card's id, a cancelled or expired proposal all find nothing.
        try:
            saved = confirm_ai_proposal(line_user_id, command.action_id, now=_utc_now(), session=session)
        except PendingActionConflictError:
            return _retry_reply()
        if saved.outcome is not AiProposalOutcome.SAVED or saved.transaction is None:
            return _ai_notice(AI_EXPIRED)
        record_pilot_event(session, line_user_id, "save", at=event_time)
        return _transaction_reply(
            "record",
            format_transaction_confirmation(_transaction_data(saved.transaction, session)),
            line_user_id,
            saved.transaction,
            session,
        )

    if isinstance(command, AiCancel):
        try:
            cancelled = cancel_ai_proposal(line_user_id, command.action_id, now=_utc_now(), session=session)
        except PendingActionConflictError:
            return _retry_reply()
        return _ai_notice(AI_CANCELLED if cancelled is AiProposalOutcome.CANCELLED else AI_EXPIRED)

    raise TypeError(f"unsupported postback command: {command!r}")


def _webhook_event_seen(event_id: str) -> bool:
    with session_scope() as session:
        return get_webhook_event(event_id, session=session) is not None


def _process_webhook_event(
    event_id: str,
    event_type: str,
    user_id: str,
    text: str,
    event_time: datetime,
    postback_command: PostbackCommand | None,
) -> list[dict] | None:
    with session_scope() as session:
        processed = get_webhook_event(event_id, session=session)
        if processed is not None:
            if processed.reply_sent or not processed.response_text:
                return None
            return (
                json.loads(processed.response_messages)
                if processed.response_messages
                else [{"type": "text", "text": processed.response_text}]
            )
        if not mark_webhook_processed(event_id, session=session):
            return None
        # Before handling, so a confirmed Delete All also removes this row.
        record_pilot_event(session, user_id, "active", at=event_time)
        if event_type == "follow":
            result: str | Reply | None = welcome_reply(base_url=_media_base_url(), liff_id=_liff_id())
        elif event_type == "postback":
            result = (
                None
                if postback_command is None
                else handle_postback(user_id, postback_command, event_time, session)
            )
        else:
            result = handle_text_message(user_id, text, event_time, session)
        if result is None:
            # Not one of our postbacks (e.g. the rich menu's): claimed, no reply.
            return None
        if not isinstance(result, AiRequest):
            return _store_webhook_reply(event_id, result, user_id, session)
        ai_request = result
    # The claim and the AI usage count are committed now. The network call
    # runs with no DB transaction open.
    return _finish_ai_request(event_id, ai_request)


def _store_webhook_reply(event_id: str, result: str | Reply, user_id: str, session: Session) -> list[dict]:
    reply = _with_sheet_notice(as_reply(result), user_id, session)
    messages = reply.to_messages()
    rich = reply.flex is not None or bool(reply.quick_reply) or reply.then is not None
    # Plain text replays from response_text as before; cards need the full list.
    set_webhook_response(
        event_id,
        reply.text,
        messages_json=json.dumps(messages, ensure_ascii=False) if rich else None,
        session=session,
    )
    return messages


def _finish_ai_request(event_id: str, request: AiRequest) -> list[dict] | None:
    """Ask the AI once, then store exactly one reply: the proposal card or the fallback.

    A timeout, error or rejected result gives the existing unresolved reply.
    ai_parser logs only a counter, the duration and pass/fail.
    """

    proposal: ai_parser.Proposal | None = None
    try:
        proposal = ai_parser.propose(
            request.text, request.event_time, client=AI_CLIENT, category_map=request.category_map,
            account_names=request.account_names,
        )
    except Exception as exc:  # noqa: BLE001 - any failure = the existing unresolved reply
        logger.warning("ai_parser failed: %s", type(exc).__name__)
    with session_scope() as session:
        if proposal is not None:
            # A category can be renamed/deleted during the external call. Lock
            # before checking it again and writing the pending snapshot.
            lock_user_category_references(
                request.line_user_id, session=session, reserve_sqlite_writer=True,
            )
        processed = get_webhook_event(event_id, session=session)
        if processed is None or processed.reply_sent or processed.response_text:
            return None
        result: str | Reply = request.fallback
        # Consent is re-read: the user may have switched AI off during the call.
        if (
            proposal is not None
            and get_ai_consent(
                request.line_user_id, provider=ai_parser.provider_host(), session=session
            ) is True
            and proposal.category in _ai_category_map(request.line_user_id, session)[proposal.transaction_type]
        ):
            try:
                stored = create_ai_proposal(
                    request.line_user_id, proposal, now=_utc_now(), session=session
                )
            except PendingActionConflictError:
                stored = None
            if stored is not None:
                result = _ai_proposal_reply(proposal, stored.action_id, request.line_user_id, session)
        return _store_webhook_reply(event_id, result, request.line_user_id, session)


def _finalize_webhook_replied(event_id: str) -> None:
    with session_scope() as session:
        mark_webhook_replied(event_id, session=session)


@app.post("/webhook")
async def line_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_line_signature: str = Header(default=""),
) -> dict[str, str]:
    body = await request.body()

    if not LINE_CHANNEL_SECRET:
        raise HTTPException(status_code=503, detail="LINE channel secret is not configured")

    if not verify_webhook_signature(body, x_line_signature, LINE_CHANNEL_SECRET):
        raise HTTPException(status_code=400, detail="Invalid LINE signature")

    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON payload") from exc

    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    retryable_reply_error: LineAPIError | None = None
    senders: set[str] = set()

    for event in payload.get("events", []):
        if not isinstance(event, dict):
            continue

        event_id = event.get("webhookEventId")
        reply_token = event.get("replyToken")
        source = event.get("source", {})
        message = event.get("message", {})
        event_type = event.get("type")

        if (
            not isinstance(event_id, str)
            or event_type not in ("message", "follow", "postback")
            or not isinstance(source, dict)
            or source.get("type") != "user"
            or not isinstance(source.get("userId"), str)
        ):
            continue
        if event_type == "message" and (
            not isinstance(message, dict) or message.get("type") != "text"
        ):
            continue
        postback_command: PostbackCommand | None = None
        loading_started: float | None = None
        if event_type == "postback":
            postback = event.get("postback")
            postback_data = postback.get("data") if isinstance(postback, dict) else None
            if not isinstance(postback_data, str):
                continue
            postback_command = parse_postback(postback_data)

        # "..." only for events we will answer for the first time (not the rich
        # menu's own postbacks, not redeliveries); a failure never blocks the reply.
        if event_type in ("message", "follow") or postback_command is not None:
            already_seen = await run_in_threadpool(_webhook_event_seen, event_id)
            if not already_seen:
                try:
                    await start_loading(source["userId"], LINE_CHANNEL_ACCESS_TOKEN)
                    loading_started = asyncio.get_running_loop().time()
                except Exception as exc:  # noqa: BLE001 - cosmetic call, never fatal
                    logger.warning("LINE loading indicator failed: %s", type(exc).__name__)

        messages = await run_in_threadpool(
            _process_webhook_event,
            event_id,
            event_type,
            source["userId"],
            str(message.get("text", "")) if event_type == "message" else "",
            _event_datetime(event.get("timestamp")),
            postback_command,
        )
        senders.add(source["userId"])
        if messages is None:
            continue

        if isinstance(reply_token, str) and reply_token:
            try:
                if loading_started is not None:
                    # Let "..." be seen even when the answer is instant.
                    remaining = LOADING_MIN_SECONDS - (asyncio.get_running_loop().time() - loading_started)
                    if remaining > 0:
                        await asyncio.sleep(remaining)
                await _send_reply(reply_token, _with_help_chips(messages))
            except LineRequestError as exc:
                if exc.status_code == 400:
                    # Expired or invalid one-time replyToken: never sendable on redelivery.
                    logger.warning(
                        "LINE reply token rejected for event %s: %s",
                        event_id,
                        type(exc).__name__,
                    )
                    await run_in_threadpool(_finalize_webhook_replied, event_id)
                    continue
                logger.error("LINE reply failed for event %s: %s", event_id, type(exc).__name__)
                if retryable_reply_error is None:
                    retryable_reply_error = exc
                continue
            except LineAPIError as exc:
                logger.error("LINE reply failed for event %s: %s", event_id, type(exc).__name__)
                if retryable_reply_error is None:
                    retryable_reply_error = exc
                continue
            await run_in_threadpool(_finalize_webhook_replied, event_id)

    if retryable_reply_error is not None:
        raise HTTPException(status_code=502, detail="LINE reply failed") from retryable_reply_error

    # Runs after the response is sent, so it adds nothing to reply latency.
    # A serverless instance may be frozen once the response is out: cron purges there.
    if not _on_serverless():
        background_tasks.add_task(run_retention_purge)
    if senders and sheets_api.client() is not None:
        # Also after the response, but Vercel keeps the request open until it ends (about 1.5 s at most).
        background_tasks.add_task(sheet_sync.send_for, sorted(senders))
    return {"status": "ok"}


def _purge_now() -> None:
    with session_scope() as session:
        purge_expired_records(session, datetime.now(timezone.utc))


PURGE_PING_TIMEOUT_SECONDS = 10.0


class _HidePurgePingUrl(logging.Filter):
    """Drop httpx's INFO request line for the ping: anyone holding the URL can fake a success."""

    def filter(self, record: logging.LogRecord) -> bool:
        url = os.getenv("PURGE_PING_URL", "").strip().rstrip("/")
        return not url or url not in record.getMessage()


logging.getLogger("httpx").addFilter(_HidePurgePingUrl())


async def _ping_purge_monitor(*, failed: bool) -> None:
    """Report the cron purge to a dead-man switch such as healthchecks.io (``PURGE_PING_URL``).

    The monitor alerts when a success ping is late, so a cron that never runs is caught too.
    Best effort: a ping error never changes the purge response. The URL is never logged.
    """

    url = os.getenv("PURGE_PING_URL", "").strip()
    if not url.startswith("https://"):
        return
    if failed:
        url = url.rstrip("/") + "/fail"
    try:
        async with httpx.AsyncClient(timeout=PURGE_PING_TIMEOUT_SECONDS) as client:
            await client.get(url)
    except httpx.HTTPError as exc:
        logger.warning("Purge monitor ping failed: %s", type(exc).__name__)


@app.get("/internal/purge", include_in_schema=False)
async def scheduled_purge(authorization: str = Header(default="")) -> Response:
    """Daily Vercel cron (``Authorization: Bearer $CRON_SECRET``): send what is left for linked
    sheets (never raises, limited time), then the retention purge."""

    secret = os.getenv("CRON_SECRET", "")
    if not secret:
        raise HTTPException(status_code=404, detail="Not Found")
    if not hmac.compare_digest(authorization.encode(), f"Bearer {secret}".encode()):
        raise HTTPException(status_code=401, detail="Unauthorized")
    await sheet_sync.send_everything()
    try:
        await run_in_threadpool(_purge_now)
    except Exception as exc:  # noqa: BLE001 - report failure without details
        logger.warning("Scheduled retention purge failed: %s", type(exc).__name__)
        await _ping_purge_monitor(failed=True)
        raise HTTPException(status_code=503, detail="Purge failed") from exc
    await _ping_purge_monitor(failed=False)
    return Response(status_code=204)
