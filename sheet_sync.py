"""What MooTun does inside a user's Google Sheet: the verify tab, the "MooTun" ledger tab, sending
queued events and the export tab. No database transaction is open while Google is being called."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Sequence
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Final

from fastapi.concurrency import run_in_threadpool

import database
import sheet_store
import sheets_api
from export_rows import BANGKOK, EXPORT_HEADER, TYPE_LABELS
from sheet_store import HEADER_CHANGED, Batch, OutboxRow
from sheets_api import Cell, SheetsClient, SheetsError

logger = logging.getLogger("mootoon")

VERIFY_TAB: Final = "MooTun-verify"
LEDGER_TAB: Final = "MooTun"
# In A3 of the verify tab. It also marks the tab as ours: a tab without it is never touched.
VERIFY_HELP: Final = "แท็บชั่วคราวของหมูตุ๋น กรุณาพิมพ์รหัส 6 ตัวจากหน้าตั้งค่าลงในเซลล์ A1 ของแท็บนี้ แล้วกลับไปกดตรวจสอบรหัส"
LEDGER_HEADER: Final = (
    "รหัสเหตุการณ์", "เหตุการณ์", "เลขรายการ", "วันที่", "เวลา", "ประเภท", "หมวดหมู่", "บัญชี", "บัญชีปลายทาง",
    "ยอดเงิน (บาท)", "รายละเอียด", "ชื่อเล่น", "บันทึกเมื่อ",
)
_LAST_COLUMN: Final = chr(ord("A") + len(LEDGER_HEADER) - 1)
LEDGER_TOP: Final = f"'{LEDGER_TAB}'!A1:{_LAST_COLUMN}1"
_LEDGER_BODY: Final = f"'{LEDGER_TAB}'!A1:Z200"
_MONEY_COLUMN: Final = LEDGER_HEADER.index("ยอดเงิน (บาท)")

VERIFY_TAB_TAKEN: Final = "verify_tab_taken"


def _cell(rows: list[list[str]], row: int, column: int = 0) -> str:
    return rows[row][column] if len(rows) > row and len(rows[row]) > column else ""


async def prepare_verify_tab(client: SheetsClient, spreadsheet: str) -> None:
    """Make sure the verify tab exists. Fails unless the bot can edit the sheet."""

    if VERIFY_TAB not in await client.tabs(spreadsheet):
        try:
            await client.add_tab(spreadsheet, VERIFY_TAB, (("",), ("",), (VERIFY_HELP,)))
            return
        except SheetsError as exc:
            # Someone linking the same sheet may have created it a moment ago.
            if exc.kind != sheets_api.INVALID or VERIFY_TAB not in await client.tabs(spreadsheet):
                raise
    (rows,) = await client.read(spreadsheet, f"'{VERIFY_TAB}'!A3")
    if _cell(rows, 0) != VERIFY_HELP:
        raise SheetsError(VERIFY_TAB_TAKEN)
    # Reading works with view access too; this write is the proof that the bot may edit.
    await client.write(spreadsheet, f"'{VERIFY_TAB}'!A3:A3", ((VERIFY_HELP,),))


async def read_code(client: SheetsClient, spreadsheet: str) -> str | None:
    """What the user typed in A1, or None when the verify tab is gone (it is created again)."""

    try:
        (rows,) = await client.read(spreadsheet, f"'{VERIFY_TAB}'!A1")
    except SheetsError as exc:
        if exc.kind != sheets_api.INVALID:
            raise
        await prepare_verify_tab(client, spreadsheet)
        return None
    return "".join(_cell(rows, 0).split()).upper()


async def remove_verify_tab(client: SheetsClient, spreadsheet: str) -> None:
    """Delete the tab only while it holds nothing but our text and a code."""

    tab_id = (await client.tabs(spreadsheet)).get(VERIFY_TAB)
    if tab_id is None:
        return
    (rows,) = await client.read(spreadsheet, f"'{VERIFY_TAB}'!A1:Z200")
    extra = [cell for row, cells in enumerate(rows) for column, cell in enumerate(cells)
             if cell and (row, column) not in {(0, 0), (2, 0)}]
    if _cell(rows, 2) == VERIFY_HELP and not extra:
        await client.delete_tab(spreadsheet, tab_id)


async def check_ledger(client: SheetsClient, spreadsheet: str) -> None:
    """``prepare_ledger`` plus proof of edit access, which reading alone does not give."""

    await prepare_ledger(client, spreadsheet)
    await client.touch_tab(spreadsheet, LEDGER_TAB, (await client.tabs(spreadsheet))[LEDGER_TAB])


async def prepare_ledger(client: SheetsClient, spreadsheet: str, *also_read: str) -> list[list[list[str]]]:
    """Make sure "MooTun" has our header, without ever writing over anything else.

    Returns the cells of ``also_read``, fetched in the same request.
    """

    try:
        top, *rest = await client.read(spreadsheet, LEDGER_TOP, *also_read)
    except SheetsError as exc:
        if exc.kind != sheets_api.INVALID or LEDGER_TAB in await client.tabs(spreadsheet):
            raise
        try:
            await client.add_tab(spreadsheet, LEDGER_TAB, (LEDGER_HEADER,), frozen=1, money_column=_MONEY_COLUMN)
            return [[] for _ in also_read]
        except SheetsError as taken:
            if taken.kind != sheets_api.INVALID:
                raise
            top, *rest = await client.read(spreadsheet, LEDGER_TOP, *also_read)
    if tuple(top[0] if top else ()) == LEDGER_HEADER:
        return rest
    (body,) = await client.read(spreadsheet, _LEDGER_BODY)
    if any(cell for row in body for cell in row):
        raise SheetsError(HEADER_CHANGED)
    await client.write(spreadsheet, LEDGER_TOP, (LEDGER_HEADER,))
    return rest


# -- sending queued events ---------------------------------------------------------------------

EVENT_LABELS: Final = {
    sheet_store.CREATED: "บันทึก", sheet_store.EDITED: "แก้ไข", sheet_store.DELETED: "ลบ",
    sheet_store.RESTORED: "กู้คืน", sheet_store.DELETED_ALL: "ลบข้อมูลทั้งหมด",
}
_KEYS: Final = f"'{LEDGER_TAB}'!A:A"
# The whole budget after a reply, and the part of it that Google may use; the rest is for the database.
SEND_BUDGET_SECONDS: Final = 1.5
GOOGLE_BUDGET_SECONDS: Final = 1.3
# Another batch only starts with this much time left, so it is rarely cut off half-way.
_NEXT_BATCH_SECONDS: Final = 0.6
# The cron has the rest of the function's 30 seconds for the purge and its ping.
CRON_BUDGET_SECONDS: Final = 12.0
CRON_LINK_SECONDS: Final = 5.0


def _baht(amount: Decimal) -> float:
    """A number cell, so the sheet can add it up. Storage and arithmetic stay in integer satang."""

    return float(amount)


def ledger_row(row: OutboxRow, nickname: str | None) -> list[Cell]:
    data = row.payload
    return [
        row.key,
        EVENT_LABELS[row.event],
        data.get("id", ""),
        data.get("date", ""),
        data.get("time", ""),
        TYPE_LABELS.get(data.get("type", ""), ""),
        data.get("category", ""),
        data.get("account", ""),
        data.get("to_account", ""),
        _baht(Decimal(data["amount_satang"]).scaleb(-2)) if "amount_satang" in data else "",
        data.get("note", ""),
        nickname or "",
        row.created_at.astimezone(BANGKOK).strftime("%Y-%m-%d %H:%M:%S"),
    ]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _links(line_user_ids: list[str] | None) -> list[int]:
    with database.session_scope() as session:
        return sheet_store.links_to_send(line_user_ids, session=session)


def _claim(link_id: int, ignore_backoff: bool) -> Batch | None:
    with database.session_scope() as session:
        return sheet_store.claim_batch(link_id, now=_now(), ignore_backoff=ignore_backoff, session=session)


def _settle(batch: Batch, failure: str | None, uncertain: bool) -> None:
    with database.session_scope() as session:
        if failure is None:
            sheet_store.finish_batch(batch, now=_now(), session=session)
        else:
            sheet_store.fail_batch(batch, failure, uncertain=uncertain, now=_now(), session=session)


async def _send_batch(client: SheetsClient, link_id: int, deadline: float, *, ignore_backoff: bool) -> str | None:
    """Send one batch. Returns "sent", "idle" or what went wrong."""

    batch = await run_in_threadpool(_claim, link_id, ignore_backoff)
    if batch is None:
        return "idle"
    failure, appending = None, False
    try:
        async with asyncio.timeout_at(deadline):
            # A batch that failed half-way may already be there; a first try cannot be, and reading
            # every key of a big shared sheet takes long.
            also_read = (_KEYS,) if batch.maybe_in_sheet else ()
            keys = await prepare_ledger(client, batch.spreadsheet_id, *also_read)
            present = {row[0] for column in keys for row in column if row}
            rows = [ledger_row(row, batch.nickname) for row in batch.rows if row.key not in present]
            if rows:
                appending = True
                await client.append(batch.spreadsheet_id, LEDGER_TOP, rows)
    except TimeoutError:
        failure = sheets_api.UNAVAILABLE
    except SheetsError as exc:
        failure = exc.kind
    if failure is not None:
        # The link's number only: never the sheet, the rows or the user.
        logger.warning("Sheet link %d: sending failed (%s)", link_id, failure)
    await run_in_threadpool(_settle, batch, failure, appending and failure == sheets_api.UNAVAILABLE)
    return failure or "sent"


async def send_for(line_user_ids: list[str]) -> None:
    """After a reply: send these users' queues within the budget. Never raises."""

    client = sheets_api.client()
    if client is None:
        return
    loop = asyncio.get_running_loop()
    deadline = loop.time() + GOOGLE_BUDGET_SECONDS
    try:
        for link_id in await run_in_threadpool(_links, line_user_ids):
            while loop.time() < deadline - _NEXT_BATCH_SECONDS:
                if await _send_batch(client, link_id, deadline, ignore_backoff=False) != "sent":
                    break
    except Exception as exc:  # noqa: BLE001 - the recording is saved; a later run sends the rest
        logger.warning("Sending to sheets failed: %s", type(exc).__name__)


async def send_everything() -> None:
    """The daily cron: every queue that is left, whatever its backoff. Never raises."""

    client = sheets_api.client()
    if client is None:
        return
    loop = asyncio.get_running_loop()
    end = loop.time() + CRON_BUDGET_SECONDS
    try:
        for link_id in await run_in_threadpool(_links, None):
            outcome = "sent"
            while outcome == "sent" and loop.time() < end:
                deadline = min(end, loop.time() + CRON_LINK_SECONDS)
                outcome = await _send_batch(client, link_id, deadline, ignore_backoff=True)
            if loop.time() >= end or outcome in (sheets_api.RATE, sheets_api.SERVER):
                return  # the quota and our key are shared by every link
    except Exception as exc:  # noqa: BLE001 - the purge after this must still run
        logger.warning("Sending to sheets failed: %s", type(exc).__name__)


# -- export ------------------------------------------------------------------------------------

EXPORT_SECONDS: Final = 20.0
EXPORT_CHUNK: Final = 2000
_EXPORT_LAST: Final = chr(ord("A") + len(EXPORT_HEADER) - 1)


async def export(client: SheetsClient, spreadsheet: str, rows: Sequence[Sequence[str | Decimal]], day: date) -> str:
    """Write all rows into a new tab and return its name. A failed export leaves no half tab."""

    created: int | None = None
    try:
        async with asyncio.timeout(EXPORT_SECONDS):
            taken = await client.tabs(spreadsheet)
            base = f"MooTun export {day.isoformat()}"
            title = next(name for name in (base, *(f"{base} ({number})" for number in range(2, 1000)))
                         if name not in taken)
            created = await client.add_tab(
                spreadsheet, title, (EXPORT_HEADER,), frozen=1, money_column=EXPORT_HEADER.index("จำนวนเงิน"),
                size=(len(rows) + 1, len(EXPORT_HEADER)))
            for start in range(0, len(rows), EXPORT_CHUNK):
                chunk = [[_baht(cell) if isinstance(cell, Decimal) else cell for cell in row]
                         for row in rows[start:start + EXPORT_CHUNK]]
                await client.write(
                    spreadsheet, f"'{title}'!A{start + 2}:{_EXPORT_LAST}{start + 1 + len(chunk)}", chunk)
            return title
    except (TimeoutError, SheetsError) as exc:
        if created is not None:
            try:
                async with asyncio.timeout(4):
                    await client.delete_tab(spreadsheet, created)
            except (TimeoutError, SheetsError):
                logger.warning("An unfinished export tab could not be removed")
        raise exc if isinstance(exc, SheetsError) else SheetsError(sheets_api.UNAVAILABLE) from None
