"""A small Google Sheets REST client for the bot's service account.

Knows nothing about MooTun's data. Errors carry only a ``kind``: a sheet ID, URL, row, key or
access token never reaches an exception message or the log.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import secrets
import time
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Final
from urllib.parse import quote

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

logger = logging.getLogger("mootoon")

CREDENTIALS_ENV: Final = "GOOGLE_SERVICE_ACCOUNT_JSON"
SCOPE: Final = "https://www.googleapis.com/auth/spreadsheets"
# Fixed on purpose: an address inside the JSON must not decide where the signed request goes.
TOKEN_URL: Final = "https://oauth2.googleapis.com/token"
API_URL: Final = "https://sheets.googleapis.com/v4/spreadsheets"
REQUEST_TIMEOUT_SECONDS: Final = 10.0
TOKEN_LIFETIME_SECONDS: Final = 3600
TOKEN_MARGIN_SECONDS: Final = 120

# What went wrong, as far as a caller can act on it.
DENIED: Final = "denied"            # the sheet is not shared with the bot as an editor
MISSING: Final = "missing"          # no such spreadsheet
INVALID: Final = "invalid"          # Google refused the request itself (e.g. no such tab)
RATE: Final = "rate"                # quota
UNAVAILABLE: Final = "unavailable"  # network, timeout or a Google outage; the request may have worked
SERVER: Final = "server"            # our key or Google Cloud project, never the user's sheet

_RATE_REASONS = frozenset({"RATE_LIMIT_EXCEEDED", "rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded"})
_SERVER_REASONS = frozenset({
    "SERVICE_DISABLED", "accessNotConfigured", "ACCESS_TOKEN_SCOPE_INSUFFICIENT", "insufficientPermissions",
    "CONSUMER_INVALID", "CONSUMER_SUSPENDED", "USER_PROJECT_DENIED", "BILLING_DISABLED",
})
_SHEET_URL = re.compile(
    r"https://docs\.google\.com/spreadsheets/(?:u/[0-9]{1,2}/)?d/([A-Za-z0-9_-]{20,100})(?:[/?#].*)?"
)

Cell = str | int | float
Row = Sequence[Cell]


class SheetsError(Exception):
    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


class _HideSheetRequests(logging.Filter):
    """Drop httpx's INFO request line for Sheets: the URL holds the spreadsheet ID."""

    def filter(self, record: logging.LogRecord) -> bool:
        return "sheets.googleapis.com" not in record.getMessage()


logging.getLogger("httpx").addFilter(_HideSheetRequests())


@dataclass(frozen=True, repr=False)
class ServiceAccount:
    email: str
    key: rsa.RSAPrivateKey


@lru_cache(maxsize=2)
def _parse_account(raw: str) -> ServiceAccount | None:
    try:
        data = json.loads(raw)
        email = data["client_email"]
        key = serialization.load_pem_private_key(data["private_key"].encode(), password=None)
        if not isinstance(email, str) or "@" not in email or not isinstance(key, rsa.RSAPrivateKey):
            raise ValueError
    except Exception:  # noqa: BLE001 - the original error could quote the key
        logger.warning("%s is set but is not a usable service account key", CREDENTIALS_ENV)
        return None
    return ServiceAccount(email, key)


def service_account() -> ServiceAccount | None:
    raw = os.getenv(CREDENTIALS_ENV, "").strip()
    return _parse_account(raw) if raw else None


def spreadsheet_id(url: str) -> str | None:
    """The ID inside a pasted Google Sheets link, or None for anything else."""

    match = _SHEET_URL.fullmatch(url.strip())
    # ".../d/e/2PACX-…" is a read-only published copy; "e" is too short to match as an ID.
    return match.group(1) if match else None


def spreadsheet_url(identifier: str) -> str:
    return f"https://docs.google.com/spreadsheets/d/{identifier}/edit"


def _base64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _signed_assertion(account: ServiceAccount, now: int) -> str:
    claims = {"iss": account.email, "scope": SCOPE, "aud": TOKEN_URL, "iat": now, "exp": now + TOKEN_LIFETIME_SECONDS}
    signing_input = ".".join(
        _base64url(json.dumps(part, separators=(",", ":")).encode())
        for part in ({"alg": "RS256", "typ": "JWT"}, claims)
    )
    signature = account.key.sign(signing_input.encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{signing_input}.{_base64url(signature)}"


def _error_kind(response: httpx.Response) -> str:
    status = response.status_code
    reasons: set[str] = set()
    try:
        error = response.json()["error"]
        reasons = {
            item["reason"]
            for item in [*error.get("details", []), *error.get("errors", [])]
            if isinstance(item, dict) and isinstance(item.get("reason"), str)
        }
    except Exception:  # noqa: BLE001 - an error page instead of Google's JSON
        pass
    if status == 429 or reasons & _RATE_REASONS:
        return RATE
    if status == 401 or reasons & _SERVER_REASONS:
        return SERVER
    return {400: INVALID, 403: DENIED, 404: MISSING}.get(status, UNAVAILABLE)


class SheetsClient:
    def __init__(self, http: httpx.AsyncClient, account: ServiceAccount):
        self._http = http
        self._account = account
        self._token = ""
        self._token_until = 0.0

    @property
    def email(self) -> str:
        return self._account.email

    async def _access_token(self) -> str:
        now = time.time()
        if now < self._token_until:
            return self._token
        try:
            response = await self._http.post(TOKEN_URL, data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                "assertion": _signed_assertion(self._account, int(now)),
            })
            if response.status_code in (400, 401, 403):
                raise SheetsError(SERVER)
            response.raise_for_status()
            payload = response.json()
            token, lifetime = str(payload["access_token"]), int(payload["expires_in"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError):
            raise SheetsError(UNAVAILABLE) from None
        self._token, self._token_until = token, now + lifetime - TOKEN_MARGIN_SECONDS
        return token

    async def _call(self, method: str, path: str, *, params=None, body=None) -> dict:
        token = await self._access_token()
        try:
            response = await self._http.request(
                method, f"{API_URL}/{path}", params=params, json=body, headers={"Authorization": f"Bearer {token}"},
            )
        except httpx.HTTPError:
            raise SheetsError(UNAVAILABLE) from None
        if response.status_code == 401:
            self._token_until = 0.0
        if response.status_code >= 300:
            raise SheetsError(_error_kind(response))
        try:
            return response.json()
        except ValueError:
            raise SheetsError(UNAVAILABLE) from None

    async def tabs(self, spreadsheet: str) -> dict[str, int]:
        """Tab titles with their numeric IDs."""

        data = await self._call("GET", spreadsheet, params={"fields": "sheets.properties(sheetId,title)"})
        return {item["properties"]["title"]: item["properties"].get("sheetId", 0) for item in data.get("sheets", [])}

    async def add_tab(
        self, spreadsheet: str, title: str, rows: Sequence[Sequence[str]] = (), *,
        frozen: int = 0, money_column: int | None = None, size: tuple[int, int] | None = None,
    ) -> int:
        """Create a tab with its first text rows in one atomic request; INVALID if the title is taken."""

        tab_id = secrets.randbelow(2**31 - 1) + 1
        grid: dict[str, int] = {"frozenRowCount": frozen}
        if size is not None:
            grid.update(rowCount=size[0], columnCount=size[1])
        requests: list[dict] = [{"addSheet": {"properties": {
            "sheetId": tab_id, "title": title, "gridProperties": grid}}}]
        if rows:
            requests.append({"updateCells": {
                "start": {"sheetId": tab_id, "rowIndex": 0, "columnIndex": 0},
                "rows": [{"values": [{"userEnteredValue": {"stringValue": cell}} if cell else {} for cell in row]}
                         for row in rows],
                "fields": "userEnteredValue",
            }})
        if money_column is not None:
            requests.append({"repeatCell": {
                "range": {"sheetId": tab_id, "startRowIndex": 1,
                          "startColumnIndex": money_column, "endColumnIndex": money_column + 1},
                "cell": {"userEnteredFormat": {"numberFormat": {"type": "NUMBER", "pattern": "#,##0.00"}}},
                "fields": "userEnteredFormat.numberFormat",
            }})
        await self._call("POST", f"{spreadsheet}:batchUpdate", body={"requests": requests})
        return tab_id

    async def touch_tab(self, spreadsheet: str, title: str, tab_id: int) -> None:
        """Set a tab's title to what it already is: fails unless the bot may edit, changes nothing."""

        await self._call("POST", f"{spreadsheet}:batchUpdate", body={"requests": [
            {"updateSheetProperties": {"properties": {"sheetId": tab_id, "title": title}, "fields": "title"}}]})

    async def delete_tab(self, spreadsheet: str, tab_id: int) -> None:
        await self._call("POST", f"{spreadsheet}:batchUpdate",
                         body={"requests": [{"deleteSheet": {"sheetId": tab_id}}]})

    async def read(self, spreadsheet: str, *ranges: str) -> list[list[list[str]]]:
        """The shown text of each A1 range; empty rows and cells at the end are left out."""

        data = await self._call("GET", f"{spreadsheet}/values:batchGet", params=[("ranges", item) for item in ranges])
        found = [item.get("values", []) for item in data.get("valueRanges", [])]
        return found + [[] for _ in range(len(ranges) - len(found))]

    async def write(self, spreadsheet: str, cells: str, rows: Sequence[Row]) -> None:
        await self._call("PUT", f"{spreadsheet}/values/{quote(cells, safe='')}",
                         params={"valueInputOption": "RAW"}, body={"values": [list(row) for row in rows]})

    async def append(self, spreadsheet: str, cells: str, rows: Sequence[Row]) -> None:
        """Add rows under the table at ``cells``. RAW keeps "=SUM(A1)" as text, never a formula."""

        await self._call("POST", f"{spreadsheet}/values/{quote(cells, safe='')}:append",
                         params={"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"},
                         body={"values": [list(row) for row in rows]})


_client: SheetsClient | None = None
_http: httpx.AsyncClient | None = None


async def open_client() -> None:
    """Called at startup. Without a usable key there is no client and the feature stays hidden."""

    global _client, _http
    await close_client()
    account = service_account()
    if account is not None:
        _http = httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS)
        _client = SheetsClient(_http, account)


async def close_client() -> None:
    global _client, _http
    http, _client, _http = _http, None, None
    if http is not None:
        await http.aclose()


def client() -> SheetsClient | None:
    return _client
