"""Mini App routes for linking a Google Sheet. Same rules as the other ``/api/me/*`` routes.

Google is only called between two short database transactions, never inside one.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Coroutine
from datetime import timezone
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

import database
import sheet_store
import sheet_sync
import sheets_api
import webapp_routes as web
from export_rows import BANGKOK, export_row
from messages import SHEET_LINK_ERRORS
from models import ProcessedWebhookEvent, SheetLink
from repository import (
    DELETE_ALL_ACTION_TYPES,
    PendingActionConflictError,
    list_export_transactions,
    lock_user_category_references,
    mark_webhook_processed,
    get_webhook_event,
)
from sheets_api import SheetsClient, SheetsError
from webapp_auth import WebAppError
from webapp_edit import (
    parse_empty_body,
    parse_sheet_link_body,
    parse_sheet_nickname_body,
    parse_sheet_request_body,
    parse_unlink_sheet_body,
)

logger = logging.getLogger("mootoon")
router = APIRouter()
# For the steps the user waits for. Well inside the function's 30 seconds.
GOOGLE_WAIT_SECONDS = 12.0

NOT_SHARED = "ระบบยังไม่มีสิทธิ์แก้ไขชีตนี้ กรุณาแชร์ชีตให้อีเมลของระบบในบทบาทผู้แก้ไข (Editor) แล้วลองอีกครั้ง"
GOOGLE_DOWN = "ระบบเชื่อมต่อ Google Sheets ไม่ได้ชั่วคราว กรุณาลองอีกครั้ง"
CODE_EXPIRED = "รหัสหมดอายุแล้ว กรุณาเริ่มขั้นตอนเชื่อมชีตใหม่"
TOO_MANY_WRONG = "รหัสไม่ตรงเกิน 5 ครั้ง กรุณาเริ่มขั้นตอนเชื่อมชีตใหม่"
VERIFY_TAB_RESTORED = 'ไม่พบแท็บ "MooTun-verify" ระบบจึงสร้างให้ใหม่แล้ว กรุณาพิมพ์รหัสลงในเซลล์ A1 แล้วตรวจสอบอีกครั้ง'


def _require_client() -> SheetsClient:
    client = sheets_api.client()
    if client is None:
        raise WebAppError(404, "NOT_FOUND")
    return client


def _google_error(exc: SheetsError, field: str) -> WebAppError:
    """The user's own problems are 422 with what to do; everything else is "try again"."""

    message = {
        sheets_api.DENIED: NOT_SHARED,
        sheets_api.MISSING: "ไม่พบชีตนี้ กรุณาตรวจสอบลิงก์และการแชร์อีกครั้ง",
        sheets_api.INVALID: "ระบบใช้งานไฟล์นี้ไม่ได้ กรุณาใช้ไฟล์ Google Sheets ที่ไม่ใช่ไฟล์ Excel",
        sheet_store.HEADER_CHANGED: SHEET_LINK_ERRORS[sheet_store.HEADER_CHANGED],
        sheet_sync.VERIFY_TAB_TAKEN:
            'ชีตนี้มีแท็บชื่อ "MooTun-verify" ที่ระบบไม่ได้สร้าง กรุณาเปลี่ยนชื่อหรือลบแท็บนั้นแล้วลองอีกครั้ง',
    }.get(exc.kind)
    if field == "link":  # an already linked sheet: say what to fix, as in Settings
        message = SHEET_LINK_ERRORS.get(
            sheet_store.WRITE_REFUSED if exc.kind == sheets_api.INVALID else exc.kind)
    if message is not None:
        return WebAppError(422, "INVALID_FIELD", field, message)
    logger.warning("Google Sheets request failed: %s", exc.kind)
    return WebAppError(503, "DATA_UNAVAILABLE", None, GOOGLE_DOWN)


async def _google(work: Coroutine[Any, Any, Any]) -> Any:
    """Run one step against Google with a time limit for the whole of it."""

    try:
        async with asyncio.timeout(GOOGLE_WAIT_SECONDS):
            return await work
    except TimeoutError:
        raise SheetsError(sheets_api.UNAVAILABLE) from None


def _state(link: SheetLink | None, session: Session) -> dict:
    client = sheets_api.client()
    if client is None:
        return {"enabled": False}
    payload: dict[str, Any] = {"enabled": True, "service_account_email": client.email, "link": None}
    if link is None or (link.status == sheet_store.PENDING and not sheet_store.challenge_is_live(link, web.utc_now())):
        return payload
    item: dict[str, Any] = {
        "status": link.status,
        "sheet_url": sheets_api.spreadsheet_url(link.spreadsheet_id),
        "nickname": link.nickname,
        "linked_at": web.bangkok_timestamp(link.linked_at) if link.linked_at else None,
        "error": SHEET_LINK_ERRORS[link.last_error or ""] if link.status == sheet_store.ERROR else None,
        "challenge": None,
        "queued": sheet_store.unsent_count(link.id, session=session),
    }
    if link.status == sheet_store.PENDING:
        assert link.code_expires_at is not None
        item["challenge"] = {
            "tab": sheet_sync.VERIFY_TAB,
            "code": link.verify_code,
            "expires_at": sheet_store.utc(link.code_expires_at).astimezone(timezone.utc).isoformat(),
            "tries_left": sheet_store.tries_left(link),
        }
    return {**payload, "link": item}


def _write(work) -> Any:
    """Run ``work(session)`` in one transaction with the usual error mapping."""

    try:
        with database.session_scope() as session:
            return work(session)
    except sheet_store.SheetAlreadyLinkedError:
        raise WebAppError(409, "CONFLICT", None, "เชื่อมชีตอยู่แล้ว กรุณายกเลิกการเชื่อมเดิมก่อน") from None
    except (PendingActionConflictError, StaleDataError, IntegrityError):
        raise WebAppError(409, "CONFLICT") from None
    except SQLAlchemyError:
        raise WebAppError(503, "DATA_UNAVAILABLE") from None


def _lock(owner: str, session: Session) -> None:
    lock_user_category_references(owner, session=session, reserve_sqlite_writer=True)
    web._invalidate_pending_confirmations(
        owner, types=DELETE_ALL_ACTION_TYPES, now=web.utc_now(), session=session)


def _claim(owner: str, route: str, request_id: str, session: Session) -> bool:
    """False for a repeat of a request already handled (or being handled)."""

    key = web._web_request_key(owner, route, request_id)
    if not mark_webhook_processed(key, session=session):
        return False
    claim = get_webhook_event(key, session=session)
    assert claim is not None
    claim.reply_sent = True
    return True


def _release(owner: str, route: str, request_id: str) -> None:
    """The request did nothing, so the same one may run again."""

    key = web._web_request_key(owner, route, request_id)
    _write(lambda session: session.execute(
        delete(ProcessedWebhookEvent).where(ProcessedWebhookEvent.webhook_event_id == key)))


async def _clean_verify_tab(client: SheetsClient, spreadsheet: str) -> None:
    """Best effort, after the response: a leftover tab is harmless and is reused next time."""

    def in_use() -> bool:
        with database.session_scope() as session:
            return sheet_store.other_live_challenge(spreadsheet, now=web.utc_now(), session=session)

    try:
        if not await run_in_threadpool(in_use):
            await _google(sheet_sync.remove_verify_tab(client, spreadsheet))
    except SheetsError as exc:
        logger.warning("Verify tab cleanup failed: %s", exc.kind)
    except SQLAlchemyError as exc:
        logger.warning("Verify tab cleanup failed: %s", type(exc).__name__)


@router.get("/api/me/sheet")
def sheet_state(owner: web.Owner, session: web.ReadSession):
    if sheets_api.client() is None:
        return {"enabled": False}
    return _state(sheet_store.get_link(owner, session=session), session)


LINK_ROUTE = "POST /api/me/sheet/link"
VERIFY_ROUTE = "POST /api/me/sheet/verify"


@router.post("/api/me/sheet/link")
async def start_link(owner: web.Owner, request: Request):
    """Step 1: prove the bot can edit the sheet, then hand out the code."""

    request_id, spreadsheet = parse_sheet_link_body(await web._read_body(request))
    client = _require_client()

    def begin(session: Session) -> dict | None:
        _lock(owner, session)
        if not _claim(owner, LINK_ROUTE, request_id, session):
            return _state(sheet_store.get_link(owner, session=session), session)
        if sheet_store.has_linked_sheet(owner, session=session):
            raise sheet_store.SheetAlreadyLinkedError
        return None

    repeated = await run_in_threadpool(_write, begin)
    if repeated is not None:
        return repeated
    try:
        await _google(sheet_sync.prepare_verify_tab(client, spreadsheet))
    except SheetsError as exc:
        await run_in_threadpool(_release, owner, LINK_ROUTE, request_id)
        raise _google_error(exc, "sheet_url") from None

    def store(session: Session) -> dict:
        _lock(owner, session)
        link = sheet_store.start_challenge(owner, spreadsheet, now=web.utc_now(), session=session)
        return _state(link, session)

    return await run_in_threadpool(_write, store)


@router.post("/api/me/sheet/verify")
async def verify_link(owner: web.Owner, request: Request, background_tasks: BackgroundTasks):
    """Step 2: the code is in the sheet, so this user can edit it."""

    request_id = parse_sheet_request_body(await web._read_body(request))
    client = _require_client()

    def begin(session: Session) -> dict | sheet_store.Challenge | None:
        _lock(owner, session)
        link = sheet_store.get_link(owner, session=session)
        if not _claim(owner, VERIFY_ROUTE, request_id, session) or (
            link is not None and link.status != sheet_store.PENDING
        ):
            return _state(link, session)
        return sheet_store.take_attempt(owner, now=web.utc_now(), session=session)

    challenge = await run_in_threadpool(_write, begin)
    if isinstance(challenge, dict):
        return challenge
    if challenge is None:
        raise WebAppError(422, "INVALID_FIELD", "code", CODE_EXPIRED)

    async def refund() -> None:
        def give_back(session: Session) -> None:
            lock_user_category_references(owner, session=session, reserve_sqlite_writer=True)
            sheet_store.refund_attempt(owner, challenge, session=session)
        await run_in_threadpool(_write, give_back)

    try:
        typed = await _google(sheet_sync.read_code(client, challenge.spreadsheet_id))
        if typed == challenge.code:
            await _google(sheet_sync.prepare_ledger(client, challenge.spreadsheet_id))
    except SheetsError as exc:
        await refund()
        raise _google_error(exc, "code") from None
    if typed is None:
        await refund()
        raise WebAppError(422, "INVALID_FIELD", "code", VERIFY_TAB_RESTORED)

    if typed != challenge.code:
        def reject(session: Session) -> int:
            lock_user_category_references(owner, session=session, reserve_sqlite_writer=True)
            return sheet_store.reject_code(owner, challenge, session=session)

        left = await run_in_threadpool(_write, reject)
        if left == 0:
            raise WebAppError(422, "INVALID_FIELD", "code", TOO_MANY_WRONG)
        found = "เซลล์ A1 ยังว่างอยู่" if not typed else "รหัสในเซลล์ A1 ไม่ตรง"
        raise WebAppError(422, "INVALID_FIELD", "code", f"{found} ตรวจสอบได้อีก {left} ครั้ง")

    def finish(session: Session) -> dict:
        lock_user_category_references(owner, session=session, reserve_sqlite_writer=True)
        link = sheet_store.activate(owner, challenge, now=web.utc_now(), session=session)
        if link is None:
            raise WebAppError(409, "CONFLICT")
        return _state(link, session)

    state = await run_in_threadpool(_write, finish)
    background_tasks.add_task(_clean_verify_tab, client, challenge.spreadsheet_id)
    return state


@router.patch("/api/me/sheet")
async def set_nickname(owner: web.Owner, request: Request):
    nickname = parse_sheet_nickname_body(await web._read_body(request))
    _require_client()

    def save(session: Session) -> dict:
        _lock(owner, session)
        link = sheet_store.get_link(owner, session=session)
        if link is None or link.status == sheet_store.PENDING:
            raise WebAppError(404, "NOT_FOUND")
        link.nickname = nickname
        session.flush()
        return _state(link, session)

    return await run_in_threadpool(_write, save)


@router.post("/api/me/sheet/resume")
async def resume_link(owner: web.Owner, request: Request, background_tasks: BackgroundTasks):
    """[ตรวจสอบอีกครั้ง] after the user fixed the sharing or the header."""

    parse_empty_body(await web._read_body(request))
    client = _require_client()

    def read(session: Session) -> tuple[int, str]:
        link = sheet_store.get_link(owner, session=session)
        if link is None or link.status == sheet_store.PENDING:
            raise WebAppError(404, "NOT_FOUND")
        return link.id, link.spreadsheet_id

    link_id, spreadsheet = await run_in_threadpool(_write, read)
    try:
        await _google(sheet_sync.check_ledger(client, spreadsheet))
    except SheetsError as exc:
        raise _google_error(exc, "link") from None

    def save(session: Session) -> dict:
        _lock(owner, session)
        link = sheet_store.get_link(owner, session=session)
        if link is None or link.id != link_id or sheet_store.resume(owner, session=session) is None:
            raise WebAppError(409, "CONFLICT")
        return _state(link, session)

    state = await run_in_threadpool(_write, save)
    background_tasks.add_task(sheet_sync.send_for, [owner])
    return state


@router.post("/api/me/sheet/notice-seen", status_code=204)
async def mark_notice_seen(owner: web.Owner, request: Request):
    """The banner about a stopped link was shown; Settings keeps showing the state."""

    parse_empty_body(await web._read_body(request))
    _require_client()
    await run_in_threadpool(_write, lambda session: sheet_store.mark_web_told(owner, session=session))
    return Response(status_code=204)


EXPORT_ROUTE = "POST /api/me/sheet/export"


@router.post("/api/me/sheet/export")
async def export_to_sheet(owner: web.Owner, request: Request):
    """Write every transaction (the CSV's columns and rows) into a new tab of the linked sheet."""

    request_id = parse_sheet_request_body(await web._read_body(request))
    client = _require_client()
    key = web._web_request_key(owner, EXPORT_ROUTE, request_id)

    def begin(session: Session) -> dict | tuple[str, list]:
        link = sheet_store.get_link(owner, session=session)
        if link is None or link.status == sheet_store.PENDING:
            raise WebAppError(404, "NOT_FOUND", None, "ยังไม่ได้เชื่อมชีต")
        if not _claim(owner, EXPORT_ROUTE, request_id, session):
            earlier = get_webhook_event(key, session=session)
            if earlier is None or not earlier.response_text:
                raise WebAppError(409, "CONFLICT", None, "ระบบกำลังส่งออกอยู่ กรุณารอสักครู่")
            return json.loads(earlier.response_text)
        rows = [export_row(item) for item in list_export_transactions(owner, session=session)]
        if not rows:
            raise WebAppError(404, "NOT_FOUND", None, "ยังไม่มีรายการสำหรับส่งออก")
        return link.spreadsheet_id, rows

    started = await run_in_threadpool(_write, begin)
    if isinstance(started, dict):
        return started
    spreadsheet, rows = started
    try:
        tab = await sheet_sync.export(client, spreadsheet, rows, web.utc_now().astimezone(BANGKOK).date())
    except SheetsError as exc:
        await run_in_threadpool(_release, owner, EXPORT_ROUTE, request_id)
        raise _google_error(exc, "link") from None
    result = {"tab": tab, "rows": len(rows)}

    def remember(session: Session) -> None:
        claim = get_webhook_event(key, session=session)
        if claim is not None:
            claim.response_text = json.dumps(result, ensure_ascii=False)

    await run_in_threadpool(_write, remember)
    return result


@router.delete("/api/me/sheet", status_code=204)
async def unlink(owner: web.Owner, request: Request, background_tasks: BackgroundTasks):
    """Stop sending and forget the link (or an unfinished challenge). The sheet keeps its rows."""

    parse_unlink_sheet_body(await web._read_body(request))
    client = _require_client()

    def remove(session: Session) -> SheetLink | None:
        _lock(owner, session)
        return sheet_store.remove_link(owner, session=session)

    link = await run_in_threadpool(_write, remove)
    if link is None:
        raise WebAppError(404, "NOT_FOUND")
    if link.status == sheet_store.PENDING:
        background_tasks.add_task(_clean_verify_tab, client, link.spreadsheet_id)
    return Response(status_code=204)
