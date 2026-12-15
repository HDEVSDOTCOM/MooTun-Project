"""Test double for Google (not imported by the app): the token endpoint and the Sheets REST API,
behind an httpx transport, so tests run the real ``sheets_api.SheetsClient``."""

from __future__ import annotations

import asyncio
import base64
import json
import re
from dataclasses import dataclass, field
from urllib.parse import parse_qs, unquote

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

import sheets_api

EMAIL = "mootun-test@example-project.iam.gserviceaccount.com"
ACCESS_TOKEN = "fake-access-token"
SHEET = "1FakeSpreadsheetId_AbCdEfGhIjKlMnOpQrStUvWx"
OTHER_SHEET = "1OtherSpreadsheetId_AbCdEfGhIjKlMnOpQrStUv"
SHEET_URL = f"https://docs.google.com/spreadsheets/d/{SHEET}/edit?gid=0#gid=0"
OTHER_URL = f"https://docs.google.com/spreadsheets/d/{OTHER_SHEET}/edit"

_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
CREDENTIALS = json.dumps({
    "type": "service_account", "client_email": EMAIL,
    "private_key": _KEY.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode(),
    "token_uri": "https://evil.example/token",
})
_RANGE = re.compile(r"'(?P<tab>[^']+)'!(?P<c1>[A-Z])(?P<r1>\d*)(?::(?P<c2>[A-Z])(?P<r2>\d*))?")


@dataclass
class Book:
    access: str = "editor"  # editor, viewer, none or gone
    tabs: dict[str, list[list]] = field(default_factory=lambda: {"Sheet1": [["ของผู้ใช้"]]})
    ids: dict[str, int] = field(default_factory=lambda: {"Sheet1": 0})


def _decode(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def _padded(rows: list[list], row: int, column: int) -> None:
    while len(rows) <= row:
        rows.append([])
    rows[row].extend([""] * (column + 1 - len(rows[row])))


class FakeGoogle:
    def __init__(self) -> None:
        self.books: dict[str, Book] = {SHEET: Book(), OTHER_SHEET: Book()}
        self.calls: list[str] = []
        self.token_requests = 0
        # status: every Sheets call fails with it. reason: Google's reason for that failure.
        self.status: int | None = None
        self.reason: str | None = None
        self.hang = False
        # "before": an append fails without writing. "after": it writes, then the answer is lost.
        self.lose_append: str | None = None

    # -- what a person does in the sheet
    def type(self, tab: str, cell: str, text: str, sheet: str = SHEET) -> None:
        column, row = ord(cell[0]) - 65, int(cell[1:]) - 1
        rows = self.books[sheet].tabs[tab]
        _padded(rows, row, column)
        rows[row][column] = text

    def rows(self, tab: str = "MooTun", sheet: str = SHEET) -> list[list]:
        return self.books[sheet].tabs[tab]

    def add_user_tab(self, title: str, rows: list[list], sheet: str = SHEET) -> None:
        book = self.books[sheet]
        book.tabs[title] = rows
        book.ids[title] = 900 + len(book.ids)

    def rename(self, old: str, new: str, sheet: str = SHEET) -> None:
        book = self.books[sheet]
        book.tabs[new], book.ids[new] = book.tabs.pop(old), book.ids.pop(old)

    # -- what Google answers
    def client(self) -> sheets_api.SheetsClient:
        account = sheets_api._parse_account(CREDENTIALS)
        assert account is not None
        http = httpx.AsyncClient(transport=httpx.MockTransport(self.handle))
        return sheets_api.SheetsClient(http, account)

    def install(self, monkeypatch) -> "FakeGoogle":
        client = self.client()
        monkeypatch.setattr(sheets_api, "client", lambda: client)
        return self

    def _error(self, status: int, reason: str | None = None) -> httpx.Response:
        details = [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": reason}] if reason else []
        return httpx.Response(status, json={"error": {"code": status, "message": "no", "details": details}})

    def _token(self, request: httpx.Request) -> httpx.Response:
        self.token_requests += 1
        head, claims, signature = parse_qs(request.content.decode())["assertion"][0].split(".")
        _KEY.public_key().verify(
            _decode(signature), f"{head}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())
        assert json.loads(_decode(claims))["iss"] == EMAIL
        return httpx.Response(200, json={"access_token": ACCESS_TOKEN, "expires_in": 3599})

    async def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            return self._token(request)
        assert request.url.host == "sheets.googleapis.com"
        assert request.headers["authorization"] == f"Bearer {ACCESS_TOKEN}"
        path = unquote(request.url.raw_path.decode().split("?")[0]).removeprefix("/v4/spreadsheets/")
        self.calls.append(f"{request.method} {path}")
        if self.hang:
            await asyncio.sleep(60)
        if self.status is not None:
            return self._error(self.status, self.reason)
        book = self.books.get(re.split(r"[:/]", path, maxsplit=1)[0])
        if book is None or book.access == "gone":
            return self._error(404)
        writing = request.method != "GET"
        if book.access == "none" or (writing and book.access != "editor"):
            return self._error(403)
        if path.endswith(":batchUpdate"):
            return self._batch_update(book, json.loads(request.content)["requests"])
        if "/values" not in path:
            return httpx.Response(200, json={"sheets": [
                {"properties": {"sheetId": book.ids[title], "title": title}} for title in book.tabs]})
        if not writing:
            return self._read(book, request.url.params.get_list("ranges"))
        return self._write(book, path, request)

    def _write(self, book: Book, path: str, request: httpx.Request) -> httpx.Response:
        assert request.url.params["valueInputOption"] == "RAW"
        values = json.loads(request.content)["values"]
        match = _RANGE.fullmatch(path.split("/values/")[1].removesuffix(":append"))
        assert match is not None
        if match["tab"] not in book.tabs:
            return self._error(400)
        rows = book.tabs[match["tab"]]
        if path.endswith(":append"):
            assert request.url.params["insertDataOption"] == "INSERT_ROWS"
            if self.lose_append == "before":
                raise httpx.ConnectError("down")
            rows.extend(values)
            if self.lose_append == "after":
                raise httpx.ReadTimeout("lost")
            return httpx.Response(200, json={"updates": {"updatedRows": len(values)}})
        top, left = int(match["r1"]) - 1, ord(match["c1"]) - 65
        assert len(values) <= int(match["r2"] or match["r1"]) - top, "Google refuses rows outside the range"
        for offset, cells in enumerate(values):
            _padded(rows, top + offset, left + len(cells) - 1)
            rows[top + offset][left:left + len(cells)] = cells
        return httpx.Response(200, json={"updatedRows": len(values)})

    def _read(self, book: Book, ranges: list[str]) -> httpx.Response:
        found = []
        for item in ranges:
            match = _RANGE.fullmatch(item)
            assert match is not None, item
            if match["tab"] not in book.tabs:
                return self._error(400)
            first = int(match["r1"] or 1) - 1
            if match["r2"]:
                last = int(match["r2"])
            else:
                last = first + 1 if match["r1"] else None
            left, right = ord(match["c1"]) - 65, ord(match["c2"] or match["c1"]) - 64
            rows = []
            for cells in book.tabs[match["tab"]][first:last]:
                shown = [f"{cell:,.2f}" if isinstance(cell, float) else str(cell) for cell in cells[left:right]]
                while shown and shown[-1] == "":
                    shown.pop()
                rows.append(shown)
            while rows and not rows[-1]:
                rows.pop()
            found.append({"range": item, **({"values": rows} if rows else {})})
        return httpx.Response(200, json={"valueRanges": found})

    def _batch_update(self, book: Book, requests: list[dict]) -> httpx.Response:
        def titled(tab_id: int) -> str:
            return next(name for name, value in book.ids.items() if value == tab_id)

        for item in requests:
            if "addSheet" in item:
                properties = item["addSheet"]["properties"]
                if properties["title"] in book.tabs or properties["sheetId"] in book.ids.values():
                    return self._error(400)
                book.tabs[properties["title"]] = []
                book.ids[properties["title"]] = properties["sheetId"]
            elif "updateCells" in item:
                update = item["updateCells"]
                book.tabs[titled(update["start"]["sheetId"])] = [
                    [cell.get("userEnteredValue", {}).get("stringValue", "") for cell in row["values"]]
                    for row in update["rows"]]
            elif "deleteSheet" in item:
                title = titled(item["deleteSheet"]["sheetId"])
                del book.tabs[title], book.ids[title]
            elif "updateSheetProperties" in item:
                properties = item["updateSheetProperties"]["properties"]
                assert titled(properties["sheetId"]) == properties["title"], "only ever a no-op rename"
            else:
                assert "repeatCell" in item
        return httpx.Response(200, json={"replies": []})
