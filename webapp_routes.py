"""Static web shell and the bounded, rollback-only financial reads."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

import ai_parser
from messages import AI_FREE_TIER_NOTICE
import database
from category_style import DEFAULT_STYLE
from models import UserCategory
import insights
import media
import sheet_store
import sheet_sync
from pilot_metrics import record_event as record_pilot_event
from repository import (
    AccountBalance,
    AccountValidationError,
    DELETE_ALL_ACTION_TYPES,
    DELETE_ALL_TARGET_SENTINEL,
    DailyTotal,
    DeleteOutcome,
    PendingActionConflictError,
    WEB_CONFIRM_DELETE_ALL_TTL,
    WEB_DELETE_ALL_ACTION,
    account_balances,
    add_savings_progress,
    baht_to_satang,
    add_transaction,
    add_user_feedback,
    category_totals,
    clear_keywords,
    complete_onboarding,
    create_export_token,
    create_pending_action,
    create_user_category,
    get_user_category,
    list_user_categories,
    UserCategoryValidationError,
    daily_totals,
    delete_pending_action,
    delete_transaction_with_undo,
    delete_user_category,
    execute_delete_all,
    get_ai_consent_decision,
    get_latest_transaction,
    get_live_ai_proposal,
    get_onboarding_profile,
    get_pending_action,
    get_savings_goal,
    get_transaction,
    get_user_data_summary,
    get_webhook_event,
    hidden_default_categories,
    invalidate_pending_action,
    list_month_transactions,
    list_recent_transactions,
    lock_user_category_references,
    mark_webhook_processed,
    month_to_date_comparison,
    monthly_summary,
    monthly_totals_series,
    recording_streak,
    remove_account,
    replace_pending_action_with_delete_all,
    set_ai_consent,
    set_hidden_default_categories,
    set_savings_goal,
    save_account,
    top_expense_comparison,
    update_transaction,
    update_user_category,
)
from taxonomy import categories
from webapp_edit import (
    AddTransactionFields,
    DeleteAllActionFields,
    FeedbackFields,
    MAX_BODY_BYTES,
    SavingsGoalFields,
    SavingsProgressFields,
    parse_account_body,
    parse_add_transaction_body,
    parse_ai_consent_body,
    parse_category_visibility_body,
    parse_create_category_body,
    validate_transaction_category,
    parse_delete_all_action_body,
    parse_delete_account_body,
    parse_delete_category_body,
    parse_update_category_body,
    parse_edit_body,
    parse_empty_body,
    parse_feedback_body,
    parse_onboarding_body,
    parse_request_id,
    parse_savings_goal_body,
    parse_savings_progress_body,
)
from richmenu_config import tripfund_liff_id
from webapp_auth import (
    ERROR_MESSAGES,
    OwnerQuery,
    QueryRule,
    WebAppError,
    export_base_url,
    is_web_path,
    owner_with_query,
    require_webapp,
    verified_owner,
)


# Vite build output (frontend/ -> webapp/dist/), produced on deploy and gitignored.
ROOT = Path(__file__).resolve().parent / "webapp" / "dist"
BANGKOK = ZoneInfo("Asia/Bangkok")
router = APIRouter()
# Client-side routes that return the SPA shell. Must match TABS in frontend/src/components/TabBar.tsx.
SPA_TABS = ("summary", "analysis", "transactions", "savings", "settings")
# Also the SPA shell, but a page of its own: no tab bar and no link in it.
SPA_PAGES = ("start",)
# Vite emits flat, hashed file names. No slashes, no leading dot, fixed extensions.
ASSET_NAME = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,127}\.(?:js|css|woff2?|svg|png|webp)")
ASSET_TYPES = {
    "js": "text/javascript", "css": "text/css", "woff2": "font/woff2", "woff": "font/woff",
    "svg": "image/svg+xml", "png": "image/png", "webp": "image/webp",
}
MONTH_LIMIT = 500
ANALYTICS_MONTHS = ("3", "6", "12")
MONTH = QueryRule(re.compile(r"(?:19|20)[0-9]{2}-(?:0[1-9]|1[0-2])"), required=True)
TYPE = QueryRule(re.compile(r"income|expense"))
# SDK 2.31.2's init/login use the LINE API/Access origins and its translation CDN.
# The SDK loads platform bridge extensions from static.line-scdn.net.
# No UTS/analytics origin, wildcard, inline script, or eval permission is granted.
CSP = (
    "default-src 'none'; base-uri 'none'; object-src 'none'; "
    "script-src 'self' https://static.line-scdn.net; style-src 'self'; "
    "font-src 'self'; img-src 'self' data:; "
    "connect-src 'self' https://api.line.me https://access.line.me "
    "https://liffsdk.line-scdn.net; "
    "frame-src https://access.line.me https://liff.line.me; "
    "frame-ancestors 'none'; form-action 'none'"
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def money(value: Decimal) -> str:
    return format(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), ".2f")


def bangkok_timestamp(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(BANGKOK).isoformat()


class ReadOnlyViolation(SQLAlchemyError):
    pass


class ReadOnlySession(Session):
    """Prevent an accidental explicit ORM flush/commit as well as autoflush."""

    def flush(self, objects=None) -> None:
        raise ReadOnlyViolation("Web sessions cannot flush")

    def commit(self) -> None:
        raise ReadOnlyViolation("Web sessions cannot commit")


def _only_select(state) -> None:
    if not state.is_select or state.is_insert or state.is_update or state.is_delete:
        raise ReadOnlyViolation("Web sessions only allow SELECT")


def _read_session() -> Iterator[Session]:
    session = ReadOnlySession(bind=database.engine, autoflush=False, expire_on_commit=False)
    event.listen(session, "do_orm_execute", _only_select)
    try:
        yield session
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None
    finally:
        try:
            session.rollback()
        finally:
            session.close()


def read_session(owner: Annotated[str, Depends(verified_owner)]) -> Iterator[Session]:
    # Authentication (including query validation) completes before session creation.
    yield from _read_session()


def read_session_after(authenticate):
    """A read session that opens only after ``authenticate`` (cached per request) succeeds."""

    # A default (not Annotated) because postponed annotations cannot see the closure.
    def dependency(_: OwnerQuery = Depends(authenticate)) -> Iterator[Session]:
        yield from _read_session()

    return dependency


Owner = Annotated[str, Depends(verified_owner)]
ReadSession = Annotated[Session, Depends(read_session)]

month_query = owner_with_query({"month": MONTH, "type": TYPE})
transaction_month_query = owner_with_query({"month": MONTH, "type": QueryRule(re.compile(r"income|expense|transfer"))})
months_query = owner_with_query({"months": QueryRule(re.compile("|".join(ANALYTICS_MONTHS)))})
MonthQuery = Annotated[OwnerQuery, Depends(month_query)]
MonthsQuery = Annotated[OwnerQuery, Depends(months_query)]
MonthSession = Annotated[Session, Depends(read_session_after(month_query))]
TransactionMonthQuery = Annotated[OwnerQuery, Depends(transaction_month_query)]
TransactionMonthSession = Annotated[Session, Depends(read_session_after(transaction_month_query))]
MonthsSession = Annotated[Session, Depends(read_session_after(months_query))]

daily_query = owner_with_query({
    "month": QueryRule(MONTH.pattern, invalid_message="กรุณาระบุเดือนในรูปแบบ YYYY-MM ให้ถูกต้อง"),
})
insights_query = owner_with_query({})
DailyQuery = Annotated[OwnerQuery, Depends(daily_query)]
DailySession = Annotated[Session, Depends(read_session_after(daily_query))]
InsightsQuery = Annotated[OwnerQuery, Depends(insights_query)]
InsightsSession = Annotated[Session, Depends(read_session_after(insights_query))]


def _month_param(query: OwnerQuery) -> tuple[int, int]:
    year, month = query.params["month"].split("-")
    return int(year), int(month)


def _transaction_item(item) -> dict:
    return {
        "id": item.id,
        "transaction_type": item.transaction_type,
        "amount_baht": money(item.amount),
        "category": item.category,
        "description": item.description,
        "occurred_on": item.occurred_on.isoformat(),
        "occurred_time": item.occurred_time.isoformat(timespec="minutes") if item.occurred_time else None,
        "created_at": bangkok_timestamp(item.created_at),
        **({"account_id": item.account_id, "to_account_id": item.to_account_id}
           if item.account_id is not None or item.to_account_id is not None else {}),
    }


def _satang_baht(satang: int) -> str:
    return money(Decimal(satang) / Decimal(100))


def _shell(request: Request) -> FileResponse:
    require_webapp(request)
    index = ROOT / "index.html"
    if not index.is_file():
        raise WebAppError(503, "WEBAPP_UNAVAILABLE")
    return FileResponse(index, media_type="text/html")


@router.get("/app/", include_in_schema=False)
def shell(request: Request):
    return _shell(request)


@router.get("/app/assets/{name}", include_in_schema=False)
def asset(name: str, request: Request):
    require_webapp(request)
    path = ROOT / "assets" / name
    if ASSET_NAME.fullmatch(name) is None or not path.is_file():
        raise WebAppError(404, "NOT_FOUND")
    return FileResponse(path, media_type=ASSET_TYPES[name.rsplit(".", 1)[1]])


# Card artwork for chat Flex messages; LINE fetches these (GET/HEAD), so no WEBAPP_ENABLED gate.
@router.api_route("/media/{name}", methods=["GET", "HEAD"], include_in_schema=False)
def card_media(name: str):
    path = media.MEDIA_DIR / name
    if media.MEDIA_NAME.fullmatch(name) is None or not path.is_file():
        raise WebAppError(404, "NOT_FOUND")
    return FileResponse(
        path,
        media_type="image/jpeg" if name.endswith(".jpg") else "image/png",
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


@router.get("/app/config.json", include_in_schema=False)
def frontend_config(request: Request):
    config = require_webapp(request)
    payload = {"liff_id": config.liff_id, "environment": "Developing"}
    if trip_id := tripfund_liff_id():
        payload["tripfund_liff_id"] = trip_id
    return payload


# Declared after /app/config.json so the literal path wins.
@router.get("/app/{tab}", include_in_schema=False)
def tab_shell(tab: str, request: Request):
    if tab not in SPA_TABS and tab not in SPA_PAGES:
        require_webapp(request)
        raise WebAppError(404, "NOT_FOUND")
    return _shell(request)


@router.get("/api/me/summary")
def summary(owner: Owner, session: ReadSession):
    now = utc_now()
    local = now.astimezone(BANGKOK)
    totals = monthly_summary(owner, local.year, local.month, session=session)
    return {
        "currency": "THB",
        "timezone": "Asia/Bangkok",
        "year_ce": local.year,
        "year_be": local.year + 543,
        "month": local.month,
        "income_baht": money(totals["income"]),
        "expense_baht": money(totals["expense"]),
        "balance_baht": money(totals["balance"]),
        "transaction_count": totals["transaction_count"],
        "as_of": now.isoformat(),
        # Told once: the Mini App shows a banner and marks it seen (webapp_sheets.mark_notice_seen).
        **({"sheet_stopped": True} if sheet_store.has_web_notice(owner, session=session) else {}),
    }


@router.get("/api/me/transactions/recent")
def recent(owner: Owner, session: ReadSession):
    now = utc_now()
    items = list_recent_transactions(owner, limit=5, session=session)
    return {
        "limit": 5,
        "items": [_transaction_item(item) for item in items],
        "as_of": now.isoformat(),
    }


@router.get("/api/me/transactions")
def month_transactions(query: TransactionMonthQuery, session: TransactionMonthSession):
    now = utc_now()
    year, month = _month_param(query)
    transaction_type = query.params.get("type")
    items = list_month_transactions(
        query.owner, year, month, transaction_type, limit=MONTH_LIMIT, session=session
    )
    return {
        "year_ce": year,
        "year_be": year + 543,
        "month": month,
        "type": transaction_type,
        "limit": MONTH_LIMIT,
        "truncated": len(items) > MONTH_LIMIT,
        "items": [_transaction_item(item) for item in items[:MONTH_LIMIT]],
        "as_of": now.isoformat(),
    }


def _daily_item(row: DailyTotal) -> dict:
    return {
        "date": row.day.isoformat(),
        "income_baht": _satang_baht(row.income_satang),
        "expense_baht": _satang_baht(row.expense_satang),
        "income_satang": row.income_satang,
        "expense_satang": row.expense_satang,
    }


@router.get("/api/me/analytics/daily")
def analytics_daily(query: DailyQuery, session: DailySession):
    now = utc_now()
    today = now.astimezone(BANGKOK).date()
    current_month = (today.year, today.month)
    year, month = _month_param(query) if "month" in query.params else current_month
    daily = daily_totals(query.owner, year, month, session=session)
    cutoff = today if (year, month) == current_month else daily.current[-1].day
    comparison = month_to_date_comparison(daily, cutoff)
    current = comparison.current.expense_satang
    previous = comparison.previous.expense_satang
    difference = current - previous
    return {
        "currency": "THB",
        "timezone": "Asia/Bangkok",
        "month": daily.current[0].day.isoformat()[:7],
        "previous_month": daily.previous[0].day.isoformat()[:7],
        "today": today.isoformat(),
        "days": [_daily_item(row) for row in daily.current],
        "previous_days": [_daily_item(row) for row in daily.previous],
        "comparison": {
            "as_of_day": cutoff.day,
            "current_expense_baht": _satang_baht(current),
            "previous_expense_baht": _satang_baht(previous),
            "difference_baht": _satang_baht(abs(difference)),
            "direction": "more" if difference > 0 else "less" if difference < 0 else "same",
        },
        "as_of": now.isoformat(),
    }


@router.get("/api/me/insights")
def user_insights(query: InsightsQuery, session: InsightsSession):
    now = utc_now()
    today = now.astimezone(BANGKOK).date()
    owner = query.owner
    daily = daily_totals(owner, today.year, today.month, session=session)
    streak = recording_streak(owner, now=now, session=session)
    goal = get_savings_goal(owner, session=session)
    tips = ()
    if any(day.income_satang or day.expense_satang for day in daily.current):
        tips = insights.advice(
            today, daily.current, streak,
            top_category=top_expense_comparison(owner, today, session=session),
            remaining_satang=goal.target_satang - goal.saved_satang if goal else 0,
            deadline=goal.deadline if goal else None,
        )
    # A recorded transaction may be backdated, so don't use this month's totals
    # for the checklist. A known recording date already proves one exists.
    has_transaction = (
        streak.last_recorded_on is not None
        or get_latest_transaction(owner, session=session, include_transfers=False) is not None
    )
    items = [
        {"key": "first_transaction", "done": has_transaction},
        {"key": "savings_goal", "done": goal is not None},
        {"key": "three_day_streak", "done": streak.days >= 3},
    ]
    done_count = sum(item["done"] for item in items)
    return {
        "greeting": insights.greeting(now),
        "advice": list(tips),
        "streak": {
            "days": streak.days,
            "last_recorded_on": streak.last_recorded_on.isoformat() if streak.last_recorded_on else None,
        },
        "checklist": {
            "items": items, "done_count": done_count, "total": len(items), "complete": done_count == len(items),
        },
        "as_of": now.isoformat(),
    }


@router.get("/api/me/analytics/monthly")
def analytics_monthly(query: MonthsQuery, session: MonthsSession):
    now = utc_now()
    local = now.astimezone(BANGKOK)
    months = int(query.params.get("months", "6"))
    series = monthly_totals_series(query.owner, local.year, local.month, months, session=session)
    return {
        "months": months,
        "items": [
            {
                "year_ce": row["year"],
                "year_be": row["year"] + 543,
                "month": row["month"],
                "income_baht": _satang_baht(row["income"]),
                "expense_baht": _satang_baht(row["expense"]),
                "income_satang": row["income"],
                "expense_satang": row["expense"],
            }
            for row in series
        ],
        "as_of": now.isoformat(),
    }


@router.get("/api/me/analytics/categories")
def analytics_categories(query: MonthQuery, session: MonthSession):
    now = utc_now()
    year, month = _month_param(query)
    transaction_type = query.params.get("type", "expense")
    rows = category_totals(query.owner, year, month, transaction_type, session=session)
    total = sum(row["satang"] for row in rows)
    return {
        "year_ce": year,
        "year_be": year + 543,
        "month": month,
        "type": transaction_type,
        "total_baht": _satang_baht(total),
        "total_satang": total,
        "items": [
            {
                "category": row["category"],
                "amount_baht": _satang_baht(row["satang"]),
                "amount_satang": row["satang"],
                "transaction_count": row["transaction_count"],
                "share_percent": money(Decimal(row["satang"]) * 100 / Decimal(total)),
            }
            for row in rows
        ],
        "as_of": now.isoformat(),
    }


def _savings_payload(goal, now: datetime) -> dict:
    result = None
    if goal is not None:
        progress = Decimal(goal.saved_satang) * 100 / Decimal(goal.target_satang)
        result = {
            "title": goal.title,
            "target_baht": money(goal.target_amount),
            "saved_baht": money(goal.saved_amount),
            "remaining_baht": money(goal.remaining_amount),
            "progress_percent": money(min(Decimal(100), max(Decimal(0), progress))),
            "deadline": goal.deadline.isoformat() if goal.deadline else None,
        }
    return {"goal": result, "as_of": now.isoformat()}


def _web_request_key(owner: str, route: str, request_id: str) -> str:
    digest = hashlib.sha256(f"{owner}|{route}|{request_id}".encode("utf-8")).hexdigest()
    return f"web:{digest}"


def _invalidate_pending_confirmations(
    owner: str,
    *,
    types: frozenset[str],
    now: datetime,
    session: Session,
) -> None:
    action = get_pending_action(owner, now=now, session=session).action
    if action is not None and action.action_type in types:
        if not invalidate_pending_action(
            owner,
            action.version,
            expected_action_id=action.action_id,
            now=now,
            session=session,
        ):
            raise PendingActionConflictError("pending action changed during web write")


@router.get("/api/me/savings")
def savings(owner: Owner, session: ReadSession):
    now = utc_now()
    goal = get_savings_goal(owner, session=session)
    return _savings_payload(goal, now)


# The :int path convertor keeps "recent" and other words off these routes (405, not 404).
MAX_TX_ID = 999_999_999


def _tx_id(request: Request, value: int) -> int:
    # Ids fit the INTEGER column; anything larger is simply not found. Only the
    # canonical spelling is an id, so "007" is not another name for 7.
    if not 0 < value <= MAX_TX_ID or request.url.path.rsplit("/", 1)[-1] != str(value):
        raise WebAppError(404, "NOT_FOUND")
    return value


@router.get("/api/me/transactions/{tx_id:int}")
def transaction_item(tx_id: int, owner: Owner, session: ReadSession, request: Request):
    item = get_transaction(owner, _tx_id(request, tx_id), session=session)
    if item is None:
        raise WebAppError(404, "NOT_FOUND")
    return _transaction_item(item)


def _custom_category_names(owner: str, *, session: Session) -> dict[str, set[str]]:
    names: dict[str, set[str]] = {"expense": set(), "income": set()}
    for row in list_user_categories(owner, session=session):
        names[row.transaction_type].add(row.name)
    return names


def _apply_edit(owner: str, tx_id: int, raw: bytes) -> dict:
    now = utc_now()
    today = now.astimezone(BANGKOK).date()
    try:
        with database.session_scope() as session:
            lock_user_category_references(owner, session=session, reserve_sqlite_writer=True)
            current = get_transaction(owner, tx_id, session=session)
            if current is None:
                raise WebAppError(404, "NOT_FOUND")
            fields = parse_edit_body(
                raw, today=today, current_type=current.transaction_type, current_category=current.category,
                custom_categories=_custom_category_names(owner, session=session),
            )
            # Like add/delete/savings/feedback: a Mini App edit discards a pending delete-all of
            # either channel (OCC; a concurrent change of that action is a 409, not a silent keep).
            _invalidate_pending_confirmations(
                owner, types=DELETE_ALL_ACTION_TYPES, now=now, session=session
            )
            item = update_transaction(
                owner, tx_id,
                transaction_type=fields.transaction_type, amount=fields.amount_baht,
                category=fields.category, description=fields.description,
                occurred_on=fields.occurred_on, occurred_time=fields.occurred_time,
                account_id=fields.account_id, to_account_id=fields.to_account_id,
                session=session, now=now,
            )
            if item is None:
                raise WebAppError(404, "NOT_FOUND")
            record_pilot_event(session, owner, "active", at=now)
            record_pilot_event(session, owner, "edit", at=now)
            return _transaction_item(item)
    except AccountValidationError as exc:
        raise _account_error(exc) from None
    except PendingActionConflictError:
        raise WebAppError(409, "CONFLICT") from None
    except StaleDataError:
        # Deleted by another request between our read and our write.
        raise WebAppError(404, "NOT_FOUND") from None
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None


def _apply_delete(owner: str, tx_id: int) -> None:
    now = utc_now()
    try:
        with database.session_scope() as session:
            lock_user_category_references(owner, session=session)
            result = delete_transaction_with_undo(
                owner, tx_id, now=now, session=session
            )
            if result.outcome is DeleteOutcome.NOT_FOUND:
                raise WebAppError(404, "NOT_FOUND")
            record_pilot_event(session, owner, "active", at=now)
    except PendingActionConflictError:
        raise WebAppError(409, "CONFLICT") from None
    except StaleDataError:
        raise WebAppError(404, "NOT_FOUND") from None
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None


async def _read_body(request: Request) -> bytes:
    # Count while streaming: a chunked request has no Content-Length to check up front.
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise WebAppError(422, "INVALID_FIELD", "body", "ข้อมูลที่ส่งมามีขนาดใหญ่เกินไป")
    raw = bytearray()
    async for chunk in request.stream():
        raw += chunk
        if len(raw) > MAX_BODY_BYTES:
            raise WebAppError(422, "INVALID_FIELD", "body", "ข้อมูลที่ส่งมามีขนาดใหญ่เกินไป")
    return bytes(raw)


CONFIRM_DELETE_TYPES = frozenset({"confirm_delete"}) | DELETE_ALL_ACTION_TYPES


def _apply_add_transaction(owner: str, fields: AddTransactionFields) -> tuple[int, dict]:
    key = _web_request_key(owner, "POST /api/me/transactions", fields.request_id)
    now = utc_now()
    try:
        with database.session_scope() as session:
            if not mark_webhook_processed(key, session=session):
                existing = get_webhook_event(key, session=session)
                tx_id = (
                    int(existing.response_text)
                    if existing is not None
                    and existing.response_text is not None
                    and existing.response_text.isdigit()
                    else 0
                )
                item = get_transaction(owner, tx_id, session=session) if tx_id > 0 else None
                if item is None:
                    raise WebAppError(404, "NOT_FOUND")
                return 200, _transaction_item(item)

            lock_user_category_references(owner, session=session)
            validate_transaction_category(
                fields.transaction_type, fields.category,
                custom_categories=_custom_category_names(owner, session=session),
            )
            _invalidate_pending_confirmations(
                owner, types=CONFIRM_DELETE_TYPES, now=now, session=session
            )
            item = add_transaction(
                owner,
                fields.transaction_type,
                fields.amount_baht,
                fields.category,
                description=fields.description,
                occurred_on=fields.occurred_on,
                occurred_time=fields.occurred_time,
                account_id=fields.account_id,
                to_account_id=fields.to_account_id,
                session=session,
            )
            claim = get_webhook_event(key, session=session)
            if claim is None:
                raise WebAppError(503, "DATA_UNAVAILABLE")
            claim.reply_sent = True
            claim.response_text = str(item.id)
            claim.response_messages = None
            record_pilot_event(session, owner, "active", at=now)
            record_pilot_event(session, owner, "save", at=now)
            session.flush()
            return 201, _transaction_item(item)
    except AccountValidationError as exc:
        raise _account_error(exc) from None
    except PendingActionConflictError:
        raise WebAppError(409, "CONFLICT") from None
    except StaleDataError:
        raise WebAppError(409, "CONFLICT") from None
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None


def _apply_savings_goal(owner: str, fields: SavingsGoalFields) -> dict:
    now = utc_now()
    try:
        with database.session_scope() as session:
            _invalidate_pending_confirmations(
                owner, types=DELETE_ALL_ACTION_TYPES, now=now, session=session
            )
            goal = set_savings_goal(
                owner,
                fields.title,
                fields.target_baht,
                deadline=fields.deadline,
                session=session,
            )
            record_pilot_event(session, owner, "active", at=now)
            return _savings_payload(goal, now)
    except PendingActionConflictError:
        raise WebAppError(409, "CONFLICT") from None
    except IntegrityError:
        raise WebAppError(409, "CONFLICT") from None
    except StaleDataError:
        raise WebAppError(409, "CONFLICT") from None
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None


def _replace_savings_progress(owner: str, request_id: str, goal_id: int, *, session: Session) -> int:
    """Take an earlier try out of the goal: the satang to take back, 0 if it never counted.

    The try is claimed either way, so one that is still on its way counts for nothing when it arrives.
    """
    key = _web_request_key(owner, "POST /api/me/savings/progress", request_id)
    mark_webhook_processed(key, session=session)
    claim = get_webhook_event(key, session=session)
    if claim is None:
        raise WebAppError(503, "DATA_UNAVAILABLE")
    # "<goal id>:<satang>"; a claim from before 2026-12-17 holds the goal id alone.
    saved_goal, _, satang = (claim.response_text or "").partition(":")
    claim.reply_sent = True
    claim.response_text = f"{goal_id}:0"
    return int(satang) if satang and saved_goal == str(goal_id) else 0


def _apply_savings_progress(owner: str, fields: SavingsProgressFields) -> dict:
    key = _web_request_key(owner, "POST /api/me/savings/progress", fields.request_id)
    now = utc_now()
    try:
        with database.session_scope() as session:
            if not mark_webhook_processed(key, session=session):
                goal = get_savings_goal(owner, session=session)
                if goal is None:
                    raise WebAppError(404, "NOT_FOUND")
                return _savings_payload(goal, now)

            _invalidate_pending_confirmations(
                owner, types=DELETE_ALL_ACTION_TYPES, now=now, session=session
            )
            current = get_savings_goal(owner, session=session)
            if current is None:
                raise WebAppError(404, "NOT_FOUND")
            undo_satang = sum(
                _replace_savings_progress(owner, request_id, current.id, session=session)
                for request_id in fields.replaces
            )
            try:
                goal = add_savings_progress(
                    owner, fields.amount_baht, undo_satang=undo_satang, now=now, session=session
                )
            except LookupError:
                raise WebAppError(404, "NOT_FOUND") from None
            except ValueError:
                raise WebAppError(
                    422,
                    "INVALID_FIELD",
                    "amount_baht",
                    "ยอดเงินออมรวมเกินขนาดที่ระบบรองรับ",
                ) from None
            claim = get_webhook_event(key, session=session)
            if claim is None:
                raise WebAppError(503, "DATA_UNAVAILABLE")
            claim.reply_sent = True
            claim.response_text = f"{goal.id}:{baht_to_satang(fields.amount_baht)}"
            claim.response_messages = None
            record_pilot_event(session, owner, "active", at=now)
            session.flush()
            return _savings_payload(goal, now)
    except PendingActionConflictError:
        raise WebAppError(409, "CONFLICT") from None
    except StaleDataError:
        raise WebAppError(409, "CONFLICT") from None
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None


def _apply_feedback(owner: str, fields: FeedbackFields) -> None:
    key = _web_request_key(owner, "POST /api/me/feedback", fields.request_id)
    now = utc_now()
    try:
        with database.session_scope() as session:
            if not mark_webhook_processed(key, session=session):
                return

            action = get_pending_action(owner, now=now, session=session).action
            pending_delete_all = (
                action
                if action is not None and action.action_type in DELETE_ALL_ACTION_TYPES
                else None
            )
            feedback = add_user_feedback(
                owner,
                fields.rating,
                comment=fields.comment,
                expected_action_id=(
                    pending_delete_all.action_id if pending_delete_all is not None else None
                ),
                expected_version=(
                    pending_delete_all.version if pending_delete_all is not None else None
                ),
                now=now,
                session=session,
            )
            claim = get_webhook_event(key, session=session)
            if claim is None:
                raise WebAppError(503, "DATA_UNAVAILABLE")
            claim.reply_sent = True
            claim.response_text = str(feedback.id)
            claim.response_messages = None
            record_pilot_event(session, owner, "active", at=now)
            session.flush()
    except PendingActionConflictError:
        raise WebAppError(409, "CONFLICT") from None
    except StaleDataError:
        raise WebAppError(409, "CONFLICT") from None
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None


def _apply_export(owner: str) -> dict:
    try:
        base_url = export_base_url()
    except RuntimeError:
        base_url = None
    if base_url is None:
        raise WebAppError(503, "DATA_UNAVAILABLE")
    now = utc_now()
    try:
        with database.session_scope() as session:
            token = create_export_token(owner, now=now, session=session)
            if token is None:
                raise WebAppError(404, "NOT_FOUND")
            return {"url": f"{base_url}/export/{token}"}
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None


def _apply_clear_keywords(owner: str) -> dict:
    # Naturally idempotent: a repeat finds nothing left and reports 0. Transactions are untouched.
    try:
        with database.session_scope() as session:
            return {"cleared": clear_keywords(owner, session=session)}
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None


def _apply_delete_all_start(owner: str) -> dict:
    now = utc_now()
    payload: dict | None = None
    try:
        with database.session_scope() as session:
            action = get_pending_action(owner, now=now, session=session).action
            summary = get_user_data_summary(owner, now=now, session=session)
            if not summary.has_any_data:
                # Commit any lazy expired-action cleanup before returning 404, mirroring chat DELETE_ALL.
                payload = None
            else:
                if action is not None:
                    if not replace_pending_action_with_delete_all(
                        owner,
                        action.version,
                        expected_action_id=action.action_id,
                        expected_action_type=action.action_type,
                        new_action_type=WEB_DELETE_ALL_ACTION,
                        ttl=WEB_CONFIRM_DELETE_ALL_TTL,
                        now=now,
                        session=session,
                    ):
                        raise WebAppError(409, "CONFLICT")
                    session.expire(action)
                elif not create_pending_action(
                    owner,
                    action_type=WEB_DELETE_ALL_ACTION,
                    target_transaction_id=DELETE_ALL_TARGET_SENTINEL,
                    ttl=WEB_CONFIRM_DELETE_ALL_TTL,
                    now=now,
                    session=session,
                ):
                    raise WebAppError(409, "CONFLICT")
                current = get_pending_action(owner, now=now, session=session).action
                if current is None or current.action_type != WEB_DELETE_ALL_ACTION:
                    raise WebAppError(409, "CONFLICT")
                expires_at = current.expires_at
                if expires_at.tzinfo is None:
                    expires_at = expires_at.replace(tzinfo=timezone.utc)
                payload = {
                    "action_id": current.action_id,
                    "version": current.version,
                    "transaction_count": summary.transaction_count,
                    "expires_at": expires_at.astimezone(timezone.utc).isoformat(),
                    **({"sheet_linked": True} if summary.has_sheet_link else {}),
                }
    except PendingActionConflictError:
        raise WebAppError(409, "CONFLICT") from None
    except StaleDataError:
        raise WebAppError(409, "CONFLICT") from None
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None
    if payload is None:
        raise WebAppError(404, "NOT_FOUND")
    return payload


def _apply_delete_all_confirm(owner: str, fields: DeleteAllActionFields) -> None:
    now = utc_now()
    try:
        with database.session_scope() as session:
            execute_delete_all(
                owner,
                fields.version,
                expected_action_id=fields.action_id,
                action_type=WEB_DELETE_ALL_ACTION,
                now=now,
                session=session,
            )
    except PendingActionConflictError:
        raise WebAppError(409, "CONFLICT") from None
    except StaleDataError:
        raise WebAppError(409, "CONFLICT") from None
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None


def _apply_delete_all_cancel(owner: str, fields: DeleteAllActionFields) -> None:
    now = utc_now()
    try:
        with database.session_scope() as session:
            if not delete_pending_action(
                owner,
                fields.version,
                expected_action_id=fields.action_id,
                expected_action_type=WEB_DELETE_ALL_ACTION,
                now=now,
                session=session,
            ):
                raise WebAppError(409, "CONFLICT")
    except PendingActionConflictError:
        raise WebAppError(409, "CONFLICT") from None
    except StaleDataError:
        raise WebAppError(409, "CONFLICT") from None
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None


@router.post("/api/me/transactions")
async def create_transaction(owner: Owner, request: Request, background_tasks: BackgroundTasks):
    raw = await _read_body(request)
    today = utc_now().astimezone(BANGKOK).date()
    fields = parse_add_transaction_body(raw, today=today)
    status_code, payload = await run_in_threadpool(_apply_add_transaction, owner, fields)
    background_tasks.add_task(sheet_sync.send_for, [owner])
    return JSONResponse(status_code=status_code, content=payload)


@router.put("/api/me/savings")
async def put_savings(owner: Owner, request: Request):
    raw = await _read_body(request)
    fields = parse_savings_goal_body(raw)
    return await run_in_threadpool(_apply_savings_goal, owner, fields)


@router.post("/api/me/savings/progress")
async def post_savings_progress(owner: Owner, request: Request):
    raw = await _read_body(request)
    fields = parse_savings_progress_body(raw)
    return await run_in_threadpool(_apply_savings_progress, owner, fields)


@router.post("/api/me/feedback", status_code=204)
async def post_feedback(owner: Owner, request: Request):
    raw = await _read_body(request)
    fields = parse_feedback_body(raw)
    await run_in_threadpool(_apply_feedback, owner, fields)
    return Response(status_code=204)


@router.post("/api/me/export")
async def post_export(owner: Owner, request: Request):
    raw = await _read_body(request)
    parse_empty_body(raw)
    return await run_in_threadpool(_apply_export, owner)


@router.post("/api/me/keywords/clear")
async def post_clear_keywords(owner: Owner, request: Request):
    raw = await _read_body(request)
    parse_empty_body(raw)
    return await run_in_threadpool(_apply_clear_keywords, owner)


@router.post("/api/me/delete-all")
async def post_delete_all(owner: Owner, request: Request):
    raw = await _read_body(request)
    parse_empty_body(raw)
    return await run_in_threadpool(_apply_delete_all_start, owner)


@router.post("/api/me/delete-all/confirm", status_code=204)
async def post_delete_all_confirm(owner: Owner, request: Request, background_tasks: BackgroundTasks):
    raw = await _read_body(request)
    fields = parse_delete_all_action_body(raw)
    await run_in_threadpool(_apply_delete_all_confirm, owner, fields)
    background_tasks.add_task(sheet_sync.send_for, [owner])
    return Response(status_code=204)


@router.post("/api/me/delete-all/cancel", status_code=204)
async def post_delete_all_cancel(owner: Owner, request: Request):
    raw = await _read_body(request)
    fields = parse_delete_all_action_body(raw)
    await run_in_threadpool(_apply_delete_all_cancel, owner, fields)
    return Response(status_code=204)


@router.put("/api/me/transactions/{tx_id:int}")
@router.patch("/api/me/transactions/{tx_id:int}")
async def edit_transaction(tx_id: int, owner: Owner, request: Request, background_tasks: BackgroundTasks):
    target = _tx_id(request, tx_id)
    raw = await _read_body(request)
    payload = await run_in_threadpool(_apply_edit, owner, target, raw)
    background_tasks.add_task(sheet_sync.send_for, [owner])
    return payload


@router.delete("/api/me/transactions/{tx_id:int}", status_code=204)
async def remove_transaction(tx_id: int, owner: Owner, request: Request, background_tasks: BackgroundTasks):
    await run_in_threadpool(_apply_delete, owner, _tx_id(request, tx_id))
    background_tasks.add_task(sheet_sync.send_for, [owner])
    return Response(status_code=204)


def _consent_payload(enabled: bool, decision: tuple[bool, datetime] | None) -> dict:
    return {
        **({"notice": AI_FREE_TIER_NOTICE} if ai_parser.is_free_tier() else {}),
        "enabled": enabled,
        "provider": ai_parser.provider_host(),
        "consented": decision[0] if decision is not None else None,
        "decided_at": bangkok_timestamp(decision[1]) if decision is not None else None,
    }


@router.get("/api/me/ai-consent")
def get_ai_consent_settings(owner: Owner, session: ReadSession):
    return _consent_payload(ai_parser.ai_available(), get_ai_consent_decision(
        owner, provider=ai_parser.provider_host(), session=session))


def _apply_ai_consent(owner: str, consented: bool) -> dict:
    now = utc_now()
    try:
        with database.session_scope() as session:
            set_ai_consent(
                owner, consented, provider=ai_parser.provider_host(), now=now, session=session)
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None
    return _consent_payload(ai_parser.ai_available(), (consented, now))


@router.put("/api/me/ai-consent")
async def put_ai_consent_settings(owner: Owner, request: Request):
    consented = parse_ai_consent_body(await _read_body(request))
    return await run_in_threadpool(_apply_ai_consent, owner, consented)


@router.get("/api/me/ai-proposals/{action_id}")
def get_ai_proposal_prefill(action_id: str, owner: Owner, session: ReadSession):
    parse_request_id(action_id, field="action_id")
    action = get_live_ai_proposal(owner, action_id, now=utc_now(), session=session)
    if action is None:
        raise WebAppError(404, "NOT_FOUND")
    return {
        "transaction_type": action.snapshot_transaction_type,
        "amount_baht": money(Decimal(action.snapshot_amount_satang).scaleb(-2)),
        "category": action.snapshot_category,
        "description": action.snapshot_description,
        "occurred_on": action.snapshot_occurred_on.isoformat(),
        "occurred_time": action.snapshot_occurred_time.isoformat(timespec="minutes")
        if action.snapshot_occurred_time is not None else None,
    }


def _category_item(row: UserCategory) -> dict:
    return {
        "id": row.id, "name": row.name, "transaction_type": row.transaction_type,
        "icon": row.icon, "hue": row.hue, "keywords": row.keywords, "is_default": False, "hidden": False,
    }


@router.get("/api/me/categories")
def category_list(owner: Owner, session: ReadSession):
    names = {kind: list(categories(kind)) for kind in ("expense", "income")}
    # The name lists stay whole; a picker leaves out the items marked hidden.
    hidden = hidden_default_categories(owner, session=session)
    items = [
        {"id": None, "name": name, "transaction_type": kind,
         "icon": DEFAULT_STYLE[name][0], "hue": DEFAULT_STYLE[name][1],
         "keywords": [], "is_default": True, "hidden": name in hidden[kind]}
        for kind, defaults in names.items() for name in defaults
    ]
    for row in list_user_categories(owner, session=session):
        names[row.transaction_type].append(row.name)
        items.append(_category_item(row))
    return {**names, "items": items}


def _apply_create_category(owner: str, request_id: str, fields: dict[str, object]) -> tuple[int, dict]:
    key = _web_request_key(owner, "POST /api/me/categories", request_id)
    try:
        with database.session_scope() as session:
            if not mark_webhook_processed(key, session=session):
                existing = get_webhook_event(key, session=session)
                saved_id = existing.response_text if existing is not None else None
                if not saved_id or not saved_id.isascii() or not saved_id.isdecimal():
                    raise WebAppError(404, "NOT_FOUND")
                row = get_user_category(owner, int(saved_id), session=session)
                if row is None:
                    raise WebAppError(404, "NOT_FOUND")
                return 200, _category_item(row)

            row = create_user_category(owner, session=session, **fields)
            _invalidate_pending_confirmations(owner, types=DELETE_ALL_ACTION_TYPES, now=utc_now(), session=session)
            claim = get_webhook_event(key, session=session)
            if claim is None:
                raise WebAppError(503, "DATA_UNAVAILABLE")
            claim.reply_sent = True
            claim.response_text = str(row.id)
            return 201, _category_item(row)
    except UserCategoryValidationError as exc:
        raise WebAppError(422, "INVALID_FIELD", exc.field, exc.message) from None
    except (PendingActionConflictError, StaleDataError):
        raise WebAppError(409, "CONFLICT") from None
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None


@router.post("/api/me/categories", status_code=201)
async def create_category(owner: Owner, request: Request):
    request_id, fields = parse_create_category_body(await _read_body(request))
    status_code, payload = await run_in_threadpool(_apply_create_category, owner, request_id, fields)
    return JSONResponse(status_code=status_code, content=payload)


def _apply_category_visibility(owner: str, hidden: dict[str, list[str]]) -> dict:
    try:
        with database.session_scope() as session:
            saved = set_hidden_default_categories(owner, hidden, session=session)
            _invalidate_pending_confirmations(owner, types=DELETE_ALL_ACTION_TYPES, now=utc_now(), session=session)
            return {"expense_hidden": saved["expense"], "income_hidden": saved["income"]}
    except (PendingActionConflictError, StaleDataError):
        raise WebAppError(409, "CONFLICT") from None
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None


@router.put("/api/me/category-visibility")
async def put_category_visibility(owner: Owner, request: Request):
    hidden = parse_category_visibility_body(await _read_body(request))
    return await run_in_threadpool(_apply_category_visibility, owner, hidden)


def _onboarding_payload(owner: str, session: Session) -> dict:
    profile = get_onboarding_profile(owner, session=session)
    return {
        "completed": profile is not None,
        "source": profile.source if profile is not None else None,
        "ai_available": ai_parser.ai_available(),
    }


@router.get("/api/me/onboarding")
def onboarding(owner: Owner, session: ReadSession):
    return _onboarding_payload(owner, session)


def _apply_complete_onboarding(owner: str, request_id: str, source: str | None) -> dict:
    key = _web_request_key(owner, "POST /api/me/onboarding/complete", request_id)
    now = utc_now()
    try:
        with database.session_scope() as session:
            if not mark_webhook_processed(key, session=session):
                payload = _onboarding_payload(owner, session)
                if not payload["completed"]:
                    raise WebAppError(404, "NOT_FOUND")
                return payload
            complete_onboarding(owner, source, now=now, session=session)
            _invalidate_pending_confirmations(owner, types=DELETE_ALL_ACTION_TYPES, now=now, session=session)
            claim = get_webhook_event(key, session=session)
            if claim is None:
                raise WebAppError(503, "DATA_UNAVAILABLE")
            claim.reply_sent = True
            return _onboarding_payload(owner, session)
    except (PendingActionConflictError, StaleDataError):
        raise WebAppError(409, "CONFLICT") from None
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None


@router.post("/api/me/onboarding/complete")
async def post_onboarding_complete(owner: Owner, request: Request):
    request_id, source = parse_onboarding_body(await _read_body(request))
    return await run_in_threadpool(_apply_complete_onboarding, owner, request_id, source)


def _category_path_id(raw: str) -> int:
    # Defaults have no id. Also keep unbounded integers out of database bindings.
    if len(raw) > 19 or not raw.isascii() or not raw.isdecimal():
        raise WebAppError(404, "NOT_FOUND")
    category_id = int(raw)
    if not 0 < category_id <= 2**63 - 1:
        raise WebAppError(404, "NOT_FOUND")
    return category_id


def _apply_category_mutation(owner: str, category_id: int, fields: dict[str, object] | None) -> dict:
    try:
        with database.session_scope() as session:
            if fields is None:
                result = delete_user_category(owner, category_id, session=session)
                if result is not None:
                    return {"moved": result.moved, "moved_to": result.moved_to}
            else:
                row = update_user_category(owner, category_id, session=session, **fields)
                if row is not None:
                    return _category_item(row)
            raise WebAppError(404, "NOT_FOUND")
    except UserCategoryValidationError as exc:
        raise WebAppError(422, "INVALID_FIELD", exc.field, exc.message) from None
    except (PendingActionConflictError, StaleDataError):
        raise WebAppError(409, "CONFLICT") from None
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None


@router.patch("/api/me/categories/{category_id}")
async def patch_category(owner: Owner, category_id: str, request: Request):
    identifier = _category_path_id(category_id)
    fields = parse_update_category_body(await _read_body(request))
    return await run_in_threadpool(_apply_category_mutation, owner, identifier, fields)


@router.delete("/api/me/categories/{category_id}")
async def delete_category(owner: Owner, category_id: str, request: Request):
    identifier = _category_path_id(category_id)
    parse_delete_category_body(await _read_body(request))
    return await run_in_threadpool(_apply_category_mutation, owner, identifier, None)


def _account_error(exc: AccountValidationError) -> WebAppError:
    if exc.missing:
        return WebAppError(404, "NOT_FOUND", exc.field, exc.message)
    return WebAppError(422, "INVALID_FIELD", exc.field, exc.message)


def _account_item(row: AccountBalance) -> dict:
    return {
        "id": row.id, "name": row.name, "kind": row.kind, "icon": row.icon, "hue": row.hue,
        "opening_balance_baht": _satang_baht(row.opening_balance_satang),
        "balance_baht": _satang_baht(row.balance_satang),
        "is_main": row.is_main, "archived": row.archived, "sort": row.sort,
    }


@router.get("/api/me/accounts")
def accounts(owner: Owner, session: ReadSession):
    return {"items": [_account_item(row) for row in account_balances(owner, session=session)]}


def _apply_account_save(
    owner: str, fields: dict, *, request_id: str | None = None, account_id: int | None = None,
) -> tuple[int, dict]:
    try:
        with database.session_scope() as session:
            key = _web_request_key(owner, "POST /api/me/accounts", request_id) if request_id is not None else None
            if key is not None and not mark_webhook_processed(key, session=session):
                claim = get_webhook_event(key, session=session)
                saved_id = claim.response_text if claim is not None else None
                for row in account_balances(owner, session=session):
                    if row.id is not None and str(row.id) == saved_id:
                        return 200, _account_item(row)
                raise WebAppError(404, "NOT_FOUND")
            saved = save_account(owner, session=session, account_id=account_id,
                                 editing_main=key is None and account_id is None, **fields)
            _invalidate_pending_confirmations(owner, types=DELETE_ALL_ACTION_TYPES, now=utc_now(), session=session)
            if key is not None:
                claim = get_webhook_event(key, session=session)
                if claim is None:
                    raise WebAppError(503, "DATA_UNAVAILABLE")
                claim.reply_sent = True
                claim.response_text = str(saved.id)
            row = next(row for row in account_balances(owner, session=session) if row.id == saved.id)
            return (201 if key is not None else 200), _account_item(row)
    except AccountValidationError as exc:
        raise _account_error(exc) from None
    except (PendingActionConflictError, StaleDataError):
        raise WebAppError(409, "CONFLICT") from None
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None


def _apply_account_removal(owner: str, account_id: int) -> dict:
    try:
        with database.session_scope() as session:
            now = utc_now()
            archived = remove_account(owner, account_id, now=now, session=session)
            _invalidate_pending_confirmations(owner, types=DELETE_ALL_ACTION_TYPES, now=now, session=session)
            return {"archived": archived}
    except AccountValidationError as exc:
        raise _account_error(exc) from None
    except (PendingActionConflictError, StaleDataError):
        raise WebAppError(409, "CONFLICT") from None
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None


@router.post("/api/me/accounts", status_code=201)
async def create_account(owner: Owner, request: Request):
    request_id, fields = parse_account_body(await _read_body(request), creating=True)
    status, payload = await run_in_threadpool(_apply_account_save, owner, fields, request_id=request_id)
    return JSONResponse(status_code=status, content=payload)


def _account_path_id(raw: str) -> int:
    if len(raw) > 10 or not raw.isascii() or not raw.isdecimal() or not 0 < int(raw) <= 2**31 - 1:
        raise WebAppError(404, "NOT_FOUND")
    return int(raw)


@router.patch("/api/me/accounts/{account_id}")
async def patch_account(owner: Owner, account_id: str, request: Request):
    identifier = None if account_id == "main" else _account_path_id(account_id)
    _, fields = parse_account_body(await _read_body(request), creating=False)
    _, payload = await run_in_threadpool(_apply_account_save, owner, fields, account_id=identifier)
    return payload


@router.delete("/api/me/accounts/{account_id}")
async def delete_account(owner: Owner, account_id: str, request: Request):
    identifier = _account_path_id(account_id)
    parse_delete_account_body(await _read_body(request))
    return await run_in_threadpool(_apply_account_removal, owner, identifier)


def register_webapp(app: FastAPI) -> None:
    def error_response(
        status_code: int,
        code: str,
        field: str | None = None,
        message: str | None = None,
    ) -> JSONResponse:
        content = {"code": code, "message": message if message is not None else ERROR_MESSAGES[code]}
        if field is not None:
            content["field"] = field
        return JSONResponse(status_code=status_code, content=content)

    @app.exception_handler(WebAppError)
    async def web_error(request: Request, exc: WebAppError):
        return error_response(exc.status_code, exc.code, exc.field, exc.message)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        web_path = is_web_path(request.url.path)
        try:
            response = await call_next(request)
        except Exception:
            if not web_path:
                raise
            # Unexpected web failures must also be sanitized and non-cacheable.
            # Do not format/log exceptions that could embed credentials or data.
            code = "DATA_UNAVAILABLE" if request.url.path.startswith("/api/me/") else "WEBAPP_UNAVAILABLE"
            response = error_response(503, code)
        if web_path:
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["Content-Security-Policy"] = CSP
            if request.url.path.startswith("/api/me/"):
                response.headers["Vary"] = "Authorization"
        return response

    app.include_router(router)
