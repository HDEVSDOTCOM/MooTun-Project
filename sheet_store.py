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

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

import sheets_api
from account_rules import MAIN_ACCOUNT_NAME
from models import Account, SheetLink, SheetOutbox, Transaction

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
WRITE_REFUSED: Final = "write"
_USER_MUST_FIX: Final = frozenset({sheets_api.DENIED, sheets_api.MISSING, HEADER_CHANGED})

CREATED: Final = "created"
EDITED: Final = "edited"
DELETED: Final = "deleted"
RESTORED: Final = "restored"
DELETED_ALL: Final = "deleted_all"

BATCH_SIZE: Final = 100
# Far longer than any request: until it ends, nobody else sends these rows, so an append whose
# answer was lost has landed (or never will) before the next try looks for it in the sheet.
LEASE: Final = timedelta(minutes=5)
BACKOFF: Final = tuple(timedelta(minutes=value) for value in (1, 5, 30, 120, 360))
MAX_REFUSALS: Final = 8
SENT_TTL: Final = timedelta(days=14)
UNSENT_TTL: Final = timedelta(days=30)
CLOSED_TTL: Final = timedelta(hours=1)
# ``last_error`` of a row whose last try may have reached the sheet.
_SENDING: Final = "sending"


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
    """Forget this user's link or challenge with its queue. Rows already in the sheet stay."""

    link = get_link(line_user_id, session=session)
    if link is not None:
        _delete_link(link.id, session)
        session.expunge(link)
    return link


def _delete_link(link_id: int, session: Session) -> None:
    for statement in (delete(SheetOutbox).where(SheetOutbox.link_id == link_id),
                      delete(SheetLink).where(SheetLink.id == link_id)):
        session.execute(statement, execution_options={"synchronize_session": False})


def close_for_delete_all(line_user_id: str, *, now: datetime, session: Session) -> None:
    """Delete All: the link and its queue go at once.

    A working link leaves one "everything deleted" row to send. It stays on a link that no longer
    belongs to anyone and is dropped as soon as it is sent, or by ``purge``.
    """

    link = get_link(line_user_id, session=session)
    if link is None:
        return
    if link.status != ACTIVE:
        remove_link(line_user_id, session=session)
        return
    session.execute(delete(SheetOutbox).where(SheetOutbox.link_id == link.id),
                    execution_options={"synchronize_session": False})
    link.line_user_id = None
    link.status = CLOSED
    link.closed_at = now
    session.add(SheetOutbox(link_id=link.id, event_key=uuid4().hex, event=DELETED_ALL, payload={}))
    session.flush()


def enqueue(line_user_id: str, event: str, item: Transaction, *, session: Session) -> None:
    """Queue one event for the owner's sheet; nothing happens without a linked sheet.

    The row keeps the names as they are now. A link that needs the user's attention still queues,
    so nothing is missing once it works again.
    """

    link_id = session.scalar(select(SheetLink.id).where(
        SheetLink.line_user_id == line_user_id, SheetLink.status.in_((ACTIVE, ERROR))))
    if link_id is None:
        return
    account_ids = {value for value in (item.account_id, item.to_account_id) if value is not None}
    names: dict[int | None, str] = {None: MAIN_ACCOUNT_NAME}
    if account_ids:
        names.update((row.id, row.name) for row in session.execute(select(Account.id, Account.name).where(
            Account.line_user_id == line_user_id, Account.id.in_(account_ids))))
    session.add(SheetOutbox(link_id=link_id, event_key=uuid4().hex, event=event, payload={
        "id": item.id,
        "date": item.occurred_on.isoformat(),
        "time": item.occurred_time.isoformat(timespec="minutes") if item.occurred_time else "",
        "type": item.transaction_type,
        "category": item.category,
        "account": names.get(item.account_id, ""),
        "to_account": names.get(item.to_account_id, "") if item.to_account_id is not None else "",
        "amount_satang": item.amount_satang,
        "note": item.description or "",
    }))
    session.flush()


@dataclass(frozen=True)
class OutboxRow:
    id: int
    key: str
    event: str
    payload: dict
    created_at: datetime
    attempts: int


@dataclass(frozen=True)
class Batch:
    link_id: int
    spreadsheet_id: str
    nickname: str | None
    leased_until: datetime
    rows: tuple[OutboxRow, ...]
    # An earlier try may have written some of these rows before its answer was lost.
    maybe_in_sheet: bool


def links_to_send(line_user_ids: list[str] | None, *, session: Session) -> list[int]:
    """Links with unsent rows, longest waiting first: these users' links, or everybody's for None.

    Closed links have no owner any more, so whoever comes next sends them.
    """

    mine = SheetLink.status == ACTIVE
    if line_user_ids is not None:
        mine = mine & SheetLink.line_user_id.in_(line_user_ids)
    return list(session.scalars(
        select(SheetLink.id).join(SheetOutbox, SheetOutbox.link_id == SheetLink.id)
        .where(or_(mine, SheetLink.status == CLOSED), SheetOutbox.sent_at.is_(None))
        .group_by(SheetLink.id).order_by(func.min(SheetOutbox.id))
    ))


def claim_batch(link_id: int, *, now: datetime, ignore_backoff: bool = False, session: Session) -> Batch | None:
    """Lease the link's oldest unsent rows; None when there are none, or somebody else has them."""

    # A write locks the link row on PostgreSQL and the database on SQLite: one claim at a time.
    locked = session.execute(
        update(SheetLink).where(SheetLink.id == link_id, SheetLink.status.in_((ACTIVE, CLOSED)))
        .values(status=SheetLink.status),
        execution_options={"synchronize_session": False},
    )
    link = session.get(SheetLink, link_id) if locked.rowcount == 1 else None
    if link is None:
        return None
    rows = list(session.scalars(
        select(SheetOutbox).where(SheetOutbox.link_id == link_id, SheetOutbox.sent_at.is_(None))
        .order_by(SheetOutbox.id).limit(BATCH_SIZE)
    ))
    if not rows or any(row.leased_until is not None and utc(row.leased_until) > now for row in rows):
        return None
    # The oldest row's backoff holds the whole link back, which also keeps the rows in order.
    waiting = rows[0].next_attempt_at
    if not ignore_backoff and waiting is not None and utc(waiting) > now:
        return None
    maybe_in_sheet = any(row.last_error == _SENDING for row in rows)
    leased_until = now + LEASE
    for row in rows:
        row.attempts += 1
        row.leased_until = leased_until
        row.last_error = _SENDING
    session.flush()
    return Batch(link.id, link.spreadsheet_id, link.nickname, leased_until, tuple(
        OutboxRow(row.id, row.event_key, row.event, row.payload or {}, utc(row.created_at), row.attempts)
        for row in rows
    ), maybe_in_sheet)


def _leased_rows(batch: Batch):
    """Only rows still under this batch's own lease: a late answer must not touch a newer try."""

    return (SheetOutbox.id.in_([row.id for row in batch.rows]), SheetOutbox.sent_at.is_(None),
            SheetOutbox.leased_until == batch.leased_until)


def finish_batch(batch: Batch, *, now: datetime, session: Session) -> None:
    """The rows are in the sheet: keep the key, drop the content."""

    session.execute(
        update(SheetOutbox).where(*_leased_rows(batch))
        .values(sent_at=now, payload=None, leased_until=None, next_attempt_at=None, last_error=None),
        execution_options={"synchronize_session": False},
    )
    if session.scalar(select(SheetLink.status).where(SheetLink.id == batch.link_id)) == CLOSED:
        _delete_link(batch.link_id, session)


def fail_batch(batch: Batch, kind: str, *, uncertain: bool, now: datetime, session: Session) -> None:
    """Nothing (or, when ``uncertain``, perhaps everything) was written. Retry later or stop the link."""

    attempts = max(row.attempts for row in batch.rows)
    if kind == sheets_api.INVALID and attempts >= MAX_REFUSALS:
        kind = WRITE_REFUSED
    stopped = kind in _USER_MUST_FIX or kind == WRITE_REFUSED
    if stopped and session.scalar(select(SheetLink.status).where(SheetLink.id == batch.link_id)) == CLOSED:
        _delete_link(batch.link_id, session)
        return
    session.execute(
        update(SheetOutbox).where(*_leased_rows(batch)).values(
            # An uncertain try keeps its lease, so not even the cron repeats it too early.
            **({} if uncertain else {"leased_until": None}),
            # Once a row may be in the sheet, only finding or sending it settles that.
            last_error=_SENDING if uncertain or batch.maybe_in_sheet else kind,
            next_attempt_at=None if stopped else now + BACKOFF[min(attempts, len(BACKOFF)) - 1],
        ),
        execution_options={"synchronize_session": False},
    )
    if stopped:
        session.execute(
            update(SheetLink).where(SheetLink.id == batch.link_id, SheetLink.status == ACTIVE)
            .values(status=ERROR, last_error=kind, chat_told=False, web_told=False),
            execution_options={"synchronize_session": False},
        )


def unsent_count(link_id: int, *, session: Session) -> int:
    return int(session.scalar(select(func.count(SheetOutbox.id)).where(
        SheetOutbox.link_id == link_id, SheetOutbox.sent_at.is_(None))) or 0)


def take_chat_notice(line_user_id: str, *, session: Session) -> str | None:
    """The reason sending stopped, once per stop."""

    link = get_link(line_user_id, session=session)
    if link is None or link.status != ERROR or link.chat_told:
        return None
    link.chat_told = True
    session.flush()
    return link.last_error


def has_web_notice(line_user_id: str, *, session: Session) -> bool:
    link = get_link(line_user_id, session=session)
    return link is not None and link.status == ERROR and not link.web_told


def mark_web_told(line_user_id: str, *, session: Session) -> None:
    link = get_link(line_user_id, session=session)
    if link is not None and link.status == ERROR:
        link.web_told = True
        session.flush()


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

    closed = select(SheetLink.id).where(SheetLink.status == CLOSED, SheetLink.closed_at <= now - CLOSED_TTL)
    for statement in (
        delete(SheetOutbox).where(or_(
            SheetOutbox.sent_at <= now - SENT_TTL,
            SheetOutbox.sent_at.is_(None) & (SheetOutbox.created_at <= now - UNSENT_TTL),
            SheetOutbox.link_id.in_(closed),
        )),
        delete(SheetLink).where(SheetLink.status == CLOSED, SheetLink.closed_at <= now - CLOSED_TTL),
        delete(SheetLink).where(SheetLink.status == PENDING, SheetLink.code_expires_at <= now),
    ):
        session.execute(statement, execution_options={"synchronize_session": False})
