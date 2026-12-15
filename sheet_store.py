"""Database side of the Google Sheets link. Never calls Google.

Callers pass a session and own its transaction. Writes that can race with each other run under the
owner's write lock (``repository.lock_user_category_references``), like category and account writes.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Final
from uuid import uuid4

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from models import SheetLink

PENDING: Final = "pending"
ACTIVE: Final = "active"
ERROR: Final = "error"
CLOSED: Final = "closed"

# Letters only, no vowels: Sheets can never read the code as a number, date or word.
CODE_ALPHABET: Final = "BCDFGHJKLMNPQRSTVWXZ"
CODE_LENGTH: Final = 6
CODE_TTL: Final = timedelta(minutes=15)
MAX_WRONG_CODES: Final = 5

# ``last_error`` of a link, besides sheets_api.DENIED and MISSING.
HEADER_CHANGED: Final = "header"


class SheetAlreadyLinkedError(RuntimeError):
    """The user has a linked sheet; it must be unlinked before another one."""


def utc(value: datetime) -> datetime:
    """SQLite gives back naive datetimes; they are always stored as UTC."""

    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def get_link(line_user_id: str, *, session: Session) -> SheetLink | None:
    return session.scalar(select(SheetLink).where(SheetLink.line_user_id == line_user_id))


def has_linked_sheet(line_user_id: str, *, session: Session) -> bool:
    link = get_link(line_user_id, session=session)
    return link is not None and link.status in (ACTIVE, ERROR)


def challenge_is_live(link: SheetLink | None, now: datetime) -> bool:
    return (
        link is not None and link.status == PENDING
        and link.code_expires_at is not None and utc(link.code_expires_at) > now
    )


def tries_left(link: SheetLink) -> int:
    """Checks the user still has: five may be wrong, and one more wrong one starts over."""

    return max(0, MAX_WRONG_CODES + 1 - link.code_attempts)


def start_challenge(line_user_id: str, spreadsheet_id: str, *, now: datetime, session: Session) -> SheetLink:
    """Replace any unfinished challenge with a fresh code for this spreadsheet."""

    link = get_link(line_user_id, session=session)
    if link is not None and link.status != PENDING:
        raise SheetAlreadyLinkedError
    if link is None:
        link = SheetLink(line_user_id=line_user_id, status=PENDING)
        session.add(link)
    link.spreadsheet_id = spreadsheet_id
    link.challenge_id = uuid4().hex
    link.verify_code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
    link.code_expires_at = now + CODE_TTL
    link.code_attempts = 0
    session.flush()
    return link


@dataclass(frozen=True)
class Challenge:
    """One counted check of one challenge, detached from the database."""

    challenge_id: str
    spreadsheet_id: str
    code: str


def take_attempt(line_user_id: str, *, now: datetime, session: Session) -> Challenge | None:
    """Count a check before asking Google, so parallel checks cannot get free tries.

    None when there is no live challenge; an expired one is removed.
    """

    link = get_link(line_user_id, session=session)
    if link is None or link.status != PENDING:
        return None
    if not challenge_is_live(link, now) or tries_left(link) == 0:
        session.delete(link)
        session.flush()
        return None
    link.code_attempts += 1
    session.flush()
    assert link.challenge_id is not None and link.verify_code is not None
    return Challenge(link.challenge_id, link.spreadsheet_id, link.verify_code)


def _same_challenge(line_user_id: str, challenge: Challenge, session: Session) -> SheetLink | None:
    link = get_link(line_user_id, session=session)
    same = link is not None and link.status == PENDING and link.challenge_id == challenge.challenge_id
    return link if same else None


def refund_attempt(line_user_id: str, challenge: Challenge, *, session: Session) -> None:
    """The check said nothing about the code (Google was down, the tab was missing)."""

    link = _same_challenge(line_user_id, challenge, session)
    if link is not None and link.code_attempts > 0:
        link.code_attempts -= 1
        session.flush()


def reject_code(line_user_id: str, challenge: Challenge, *, session: Session) -> int:
    """A wrong code. Returns the checks left; at zero the challenge is gone."""

    link = _same_challenge(line_user_id, challenge, session)
    if link is None:
        return 0
    left = tries_left(link)
    if left == 0:
        session.delete(link)
        session.flush()
    return left


def activate(line_user_id: str, challenge: Challenge, *, now: datetime, session: Session) -> SheetLink | None:
    """Turn exactly this proven challenge into a link; None when it was replaced or removed meanwhile."""

    link = _same_challenge(line_user_id, challenge, session)
    if link is None:
        return None
    link.status = ACTIVE
    link.linked_at = now
    link.challenge_id = link.verify_code = link.code_expires_at = None
    link.code_attempts = 0
    session.flush()
    return link


def other_live_challenge(spreadsheet_id: str, *, now: datetime, session: Session) -> bool:
    """Somebody is still using the verify tab of this spreadsheet."""

    return session.scalar(select(SheetLink.id).where(
        SheetLink.spreadsheet_id == spreadsheet_id, SheetLink.status == PENDING, SheetLink.code_expires_at > now,
    ).limit(1)) is not None


def remove_link(line_user_id: str, *, session: Session) -> SheetLink | None:
    """Forget this user's link or challenge. Rows already in the sheet stay."""

    link = get_link(line_user_id, session=session)
    if link is not None:
        session.execute(delete(SheetLink).where(SheetLink.id == link.id)
                        .execution_options(synchronize_session=False))
        session.expunge(link)
    return link


def resume(line_user_id: str, *, session: Session) -> SheetLink | None:
    """The sheet works again: start sending from where it stopped."""

    link = get_link(line_user_id, session=session)
    if link is None or link.status not in (ACTIVE, ERROR):
        return None
    link.status = ACTIVE
    link.last_error = None
    link.chat_told = link.web_told = False
    session.flush()
    return link


def purge(now: datetime, *, session: Session) -> None:
    """Drop what outlived its purpose; called by ``repository.purge_expired_records``."""

    session.execute(
        delete(SheetLink).where(SheetLink.status == PENDING, SheetLink.code_expires_at <= now),
        execution_options={"synchronize_session": False},
    )
