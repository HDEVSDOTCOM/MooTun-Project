"""What MooTun does inside a user's Google Sheet: the verify tab and the "MooTun" ledger tab."""

from __future__ import annotations

from typing import Final

import sheets_api
from sheet_store import HEADER_CHANGED
from sheets_api import SheetsClient, SheetsError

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
