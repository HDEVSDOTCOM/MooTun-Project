"""Developing-only MINI App configuration and bounded verified-token cache."""

from __future__ import annotations

import base64
import binascii
from collections import OrderedDict
import hashlib
import json
import logging
import os
import re
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
from fastapi import Request


VERIFY_URL = "https://api.line.me/oauth2/v2.1/verify"
VERIFY_TIMEOUT_SECONDS = 5.0
VERIFY_CACHE_TTL_SECONDS = 60.0
VERIFY_CACHE_MAX_SIZE = 1024
LINE_SUBJECT = re.compile(r"U[0-9a-f]{32}")
JWT_SHAPE = re.compile(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")
ERROR_MESSAGES = {
    "UNAUTHORIZED": "กรุณาเข้าสู่ระบบ LINE อีกครั้ง",
    "AUTH_UNAVAILABLE": "การยืนยัน LINE ไม่พร้อมใช้งานชั่วคราว กรุณาลองอีกครั้ง",
    "DATA_UNAVAILABLE": "ข้อมูลไม่พร้อมใช้งานชั่วคราว กรุณาลองอีกครั้ง",
    "WEBAPP_UNAVAILABLE": "หน้าเว็บไม่พร้อมใช้งานชั่วคราว ยังสามารถใช้งานผ่านแชตได้",
    "INVALID_REQUEST": "คำขอไม่ถูกต้อง",
    "NOT_FOUND": "ไม่พบหน้าที่ต้องการ",
    "INVALID_FIELD": "ข้อมูลไม่ถูกต้อง",
    "CONFLICT": "มีคำสั่งอื่นทำงานพร้อมกัน กรุณาลองอีกครั้ง",
}


BASE_URL_ENV_NAMES = ("PUBLIC_BASE_URL", "RENDER_EXTERNAL_URL")


def export_base_url() -> str | None:
    """Validate the configured HTTPS base; there is no development fallback.

    ``PUBLIC_BASE_URL`` (any host, e.g. Vercel) wins; ``RENDER_EXTERNAL_URL``,
    which Render sets by itself, is the fallback.
    """

    name, value = next(
        ((name, os.getenv(name, "")) for name in BASE_URL_ENV_NAMES if os.getenv(name)),
        (BASE_URL_ENV_NAMES[0], ""),
    )
    if not value:
        return None
    try:
        parts = urlsplit(value)
        valid = (
            value.startswith("https://")
            and bool(parts.hostname)
            and parts.username is None
            and parts.password is None
            and "?" not in value
            and "#" not in value
            and not any(character.isspace() or ord(character) < 32 for character in value)
            and "\\" not in value
        )
        # Accessing port also validates malformed/out-of-range ports.
        parts.port
    except ValueError:
        valid = False
    if not valid:
        raise RuntimeError(f"{name} must be a valid https:// URL")
    return value.rstrip("/")


class WebAppError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        field: str | None = None,
        message: str | None = None,
    ):
        self.status_code = status_code
        self.code = code
        # Names the offending input on 422 so the edit form can place its message.
        self.field = field
        self.message = message
        super().__init__(code)


@dataclass(frozen=True)
class WebAppConfig:
    enabled: bool
    liff_id: str
    channel_id: str

    @classmethod
    def from_environment(cls) -> WebAppConfig:
        return cls(
            enabled=os.getenv("WEBAPP_ENABLED", "false").lower() == "true",
            liff_id=os.getenv("MINIAPP_DEVELOPING_LIFF_ID", ""),
            channel_id=os.getenv("MINIAPP_DEVELOPING_CHANNEL_ID", ""),
        )

    @property
    def available(self) -> bool:
        return bool(
            self.enabled
            and re.fullmatch(r"[0-9]+-[A-Za-z0-9]+", self.liff_id)
            and re.fullmatch(r"[0-9]+", self.channel_id)
            and self.liff_id.split("-", 1)[0] == self.channel_id
        )


def is_web_path(path: str) -> bool:
    return path == "/app" or path.startswith(("/app/", "/api/me/"))


class WebAccessLogFilter(logging.Filter):
    """Do not let Uvicorn access logs record LIFF credential-bearing entry URLs."""

    def filter(self, record: logging.LogRecord) -> bool:
        # Uvicorn's access record: client, method, full path, HTTP version, status.
        if isinstance(record.args, tuple) and len(record.args) == 5:
            path = record.args[2]
            if isinstance(path, str) and is_web_path(path.split("?", 1)[0]):
                return False
        return True


def require_webapp(request: Request) -> WebAppConfig:
    config = request.app.state.webapp_config
    if not config.available:
        raise WebAppError(503, "WEBAPP_UNAVAILABLE")
    return config


def token_has_valid_shape(token: str) -> bool:
    if len(token) > 16384 or JWT_SHAPE.fullmatch(token) is None:
        return False
    parts = token.split(".")
    try:
        decoded = []
        for part in parts:
            if len(part) % 4 == 1:
                return False
            decoded.append(base64.b64decode(part + "=" * (-len(part) % 4), altchars=b"-_", validate=True))
        # Syntax only. No local claim, algorithm, or identity authorizes a request.
        return all(isinstance(json.loads(part.decode("utf-8")), dict) for part in decoded[:2])
    except (ValueError, UnicodeDecodeError, binascii.Error, RecursionError):
        return False


def new_verify_cache() -> OrderedDict[str, tuple[str, int, float]]:
    return OrderedDict()


def _verify_cache_key(token: str, channel_id: str) -> str:
    # Hash only; raw bearer tokens are never stored as cache keys or values.
    return hashlib.sha256(f"{channel_id}:{token}".encode("utf-8")).hexdigest()


async def _verified_subject(request: Request) -> str:
    config = require_webapp(request)
    headers = request.headers.getlist("authorization")
    if len(headers) != 1:
        raise WebAppError(401, "UNAUTHORIZED")
    match = re.fullmatch(r"Bearer ([^\s]+)", headers[0], flags=re.IGNORECASE)
    token = match.group(1) if match else ""
    if not token_has_valid_shape(token):
        raise WebAppError(401, "UNAUTHORIZED")
    cache: OrderedDict[str, tuple[str, int, float]] = request.app.state.webapp_verify_cache
    cache_key = _verify_cache_key(token, config.channel_id)
    cached = cache.get(cache_key)
    if cached is not None:
        cached_subject, cached_exp, cached_at = cached
        now = time.time()
        if now >= cached_at and now < min(cached_at + VERIFY_CACHE_TTL_SECONDS, cached_exp):
            cache.move_to_end(cache_key)
            return cached_subject
        cache.pop(cache_key, None)
    try:
        response = await request.app.state.webapp_verify_client.post(
            VERIFY_URL,
            data={"id_token": token, "client_id": config.channel_id},
            timeout=VERIFY_TIMEOUT_SECONDS,
        )
    except httpx.RequestError:
        raise WebAppError(503, "AUTH_UNAVAILABLE") from None
    if response.status_code in (400, 401):
        raise WebAppError(401, "UNAUTHORIZED")
    if not response.is_success:
        raise WebAppError(503, "AUTH_UNAVAILABLE")
    try:
        claims = response.json()
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise WebAppError(503, "AUTH_UNAVAILABLE") from None
    if (
        not isinstance(claims, dict)
        or not isinstance(claims.get("iss"), str)
        or not isinstance(claims.get("aud"), str)
        or type(claims.get("exp")) is not int
    ):
        raise WebAppError(503, "AUTH_UNAVAILABLE")
    now = time.time()
    if (
        claims["iss"] != "https://access.line.me"
        or claims["aud"] != config.channel_id
        or claims["exp"] <= now
    ):
        raise WebAppError(401, "UNAUTHORIZED")
    subject = claims.get("sub")
    if not isinstance(subject, str) or LINE_SUBJECT.fullmatch(subject) is None:
        raise WebAppError(401, "UNAUTHORIZED")
    cache[cache_key] = (subject, claims["exp"], now)
    cache.move_to_end(cache_key)
    while len(cache) > VERIFY_CACHE_MAX_SIZE:
        cache.popitem(last=False)
    # Preserve the exact verified identity, including case. No owner override exists.
    return subject


async def verified_owner(request: Request) -> str:
    subject = await _verified_subject(request)
    if request.query_params:
        raise WebAppError(400, "INVALID_REQUEST")
    return subject


@dataclass(frozen=True)
class QueryRule:
    pattern: re.Pattern[str]
    required: bool = False
    invalid_message: str | None = None


@dataclass(frozen=True)
class OwnerQuery:
    owner: str
    params: dict[str, str]


def owner_with_query(rules: dict[str, QueryRule]):
    """Verify the owner, then accept only the named, well-formed query parameters.

    Unknown or repeated names and malformed values are rejected before any
    session is created. No rule may name an owner; identity comes only from LINE.
    """

    async def dependency(request: Request) -> OwnerQuery:
        subject = await _verified_subject(request)
        items = request.query_params.multi_items()
        names = [name for name, _ in items]
        if len(names) != len(set(names)) or any(name not in rules for name in names):
            raise WebAppError(400, "INVALID_REQUEST")
        params = dict(items)
        for name, rule in rules.items():
            value = params.get(name)
            if value is None:
                if rule.required:
                    raise WebAppError(400, "INVALID_REQUEST")
            elif rule.pattern.fullmatch(value) is None:
                if rule.invalid_message is not None:
                    raise WebAppError(422, "INVALID_FIELD", name, rule.invalid_message)
                raise WebAppError(400, "INVALID_REQUEST")
        return OwnerQuery(subject, params)

    return dependency
