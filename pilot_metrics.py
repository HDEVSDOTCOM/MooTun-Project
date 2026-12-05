"""Privacy-preserving pilot telemetry (goal #3, PILOT_TEST.md metrics).

Recording
    ``record_event`` stores one ``PilotEvent`` row: a one-way HMAC-SHA256
    cohort id keyed by the ``PILOT_SALT`` environment variable, an event kind
    and the Bangkok calendar day.  When ``PILOT_SALT`` is unset (the default)
    nothing is recorded at all.  The salt is never stored in the database or
    the repository, so a cohort id cannot be linked back to a LINE user ID
    without it.

Reporting
    ``compute_report`` aggregates events (and ``UserFeedback`` ratings) into
    cohort-level numbers only.  Any metric whose population has fewer than
    ``MIN_COHORT`` distinct users is replaced by ``"n<5"``.  Output never
    contains LINE user IDs, cohort ids, names, message text, categories or
    per-person amounts.

Metric definitions (each event is one bot outcome for one user)
    * participants        distinct cohort ids with any event
    * onboarding          participants with >=1 saved transaction / participants
    * save success rate   (save + save_from_draft) / (save + draft + unresolved)
                          i.e. every finance message ends as a direct save, a
                          draft that asks for the missing field, or a refusal;
                          a draft later completed counts as a success.
    * delete-latest rate  delete_latest commands / saved transactions
    * edit rate           edit commands / saved transactions
    * Day-N retention     users first seen on d0 who are active again on any
                          day >= d0+N; only users with d0+N <= as_of are eligible
    * satisfaction        mean UserFeedback rating (1-5) over distinct raters
"""

from __future__ import annotations

import hashlib
import hmac
import os
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import delete, inspect, select
from sqlalchemy.orm import Session

from models import PILOT_EVENT_KINDS, PilotEvent, UserFeedback

MIN_COHORT = 5
SUPPRESSED = "n<5"
RETENTION_DAYS = (1, 3, 7)
BANGKOK = timezone(timedelta(hours=7))
SALT_ENV = "PILOT_SALT"

SUCCESS_KINDS = ("save", "save_from_draft")
ATTEMPT_KINDS = ("save", "draft", "unresolved")


def pilot_salt() -> str | None:
    value = os.getenv(SALT_ENV, "").strip()
    return value or None


def cohort_id(line_user_id: str, salt: str) -> str:
    """One-way pseudonym: HMAC-SHA256(salt, line_user_id) as hex."""

    if not salt:
        raise ValueError("salt is required")
    return hmac.new(
        salt.encode("utf-8"), line_user_id.strip().encode("utf-8"), hashlib.sha256
    ).hexdigest()


def bangkok_day(moment: datetime | None) -> date:
    moment = moment or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(BANGKOK).date()


def record_event(
    session: Session,
    line_user_id: str,
    kind: str,
    *,
    at: datetime | None = None,
    salt: str | None = None,
) -> bool:
    """Add one pseudonymous event to ``session``; no-op without a salt."""

    if kind not in PILOT_EVENT_KINDS:
        raise ValueError(f"unknown pilot event kind: {kind}")
    key = salt if salt is not None else pilot_salt()
    if not key or not line_user_id or not line_user_id.strip():
        return False
    session.add(
        PilotEvent(cohort_id=cohort_id(line_user_id, key), kind=kind, day=bangkok_day(at))
    )
    return True


def delete_events_for_user(
    session: Session, line_user_id: str, *, salt: str | None = None
) -> int:
    """Delete All support: drop this user's pseudonymous events."""

    key = salt if salt is not None else pilot_salt()
    if not key:
        return 0
    result = session.execute(
        delete(PilotEvent)
        .where(PilotEvent.cohort_id == cohort_id(line_user_id, key))
        .execution_options(synchronize_session=False)
    )
    return result.rowcount or 0


def _pct(numerator: int, denominator: int) -> str | None:
    if denominator <= 0:
        return None
    value = (Decimal(numerator) * 100 / Decimal(denominator)).quantize(
        Decimal("0.1"), rounding=ROUND_HALF_UP
    )
    return str(value)


def _metric(users: int, numerator: int, denominator: int) -> dict[str, Any]:
    """A percentage metric, suppressed when its user population is < MIN_COHORT."""

    if users < MIN_COHORT:
        return {"value_pct": SUPPRESSED, "users": SUPPRESSED}
    return {
        "value_pct": _pct(numerator, denominator),
        "numerator": numerator,
        "denominator": denominator,
        "users": users,
    }


def _has_table(session: Session, name: str) -> bool:
    return inspect(session.get_bind()).has_table(name)


def compute_report(session: Session, *, as_of: date | None = None) -> dict[str, Any]:
    """Aggregate pilot metrics.  Reads only; never writes."""

    report_day = as_of or bangkok_day(None)
    days_by_user: dict[str, set[date]] = defaultdict(set)
    kinds_by_user: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    totals: dict[str, int] = defaultdict(int)

    if _has_table(session, PilotEvent.__tablename__):
        rows = session.execute(
            select(PilotEvent.cohort_id, PilotEvent.kind, PilotEvent.day).where(
                PilotEvent.day <= report_day
            )
        )
        for cohort, kind, day in rows:
            days_by_user[cohort].add(day)
            kinds_by_user[cohort][kind] += 1
            totals[kind] += 1

    participants = len(days_by_user)
    onboarded = sum(
        1 for kinds in kinds_by_user.values() if any(kinds[k] for k in SUCCESS_KINDS)
    )
    savers = onboarded
    attempt_users = sum(
        1 for kinds in kinds_by_user.values() if any(kinds[k] for k in ATTEMPT_KINDS)
    )
    successes = sum(totals[k] for k in SUCCESS_KINDS)
    attempts = sum(totals[k] for k in ATTEMPT_KINDS)

    retention: dict[str, Any] = {}
    for n in RETENTION_DAYS:
        eligible = 0
        retained = 0
        for days in days_by_user.values():
            first = min(days)
            if first + timedelta(days=n) > report_day:
                continue
            eligible += 1
            if any(d >= first + timedelta(days=n) for d in days):
                retained += 1
        retention[f"day_{n}"] = _metric(eligible, retained, eligible)

    satisfaction: dict[str, Any] = {"mean_rating": SUPPRESSED, "raters": SUPPRESSED}
    if _has_table(session, UserFeedback.__tablename__):
        feedback_rows = session.execute(
            select(
                UserFeedback.line_user_id,
                UserFeedback.rating,
                UserFeedback.created_at,
            )
        )
        rater_ids: set[str] = set()
        total_rating = 0
        responses = 0
        for line_user_id, rating, created_at in feedback_rows:
            if bangkok_day(created_at) > report_day:
                continue
            rater_ids.add(line_user_id)
            total_rating += int(rating)
            responses += 1
        raters = len(rater_ids)
        if raters >= MIN_COHORT and responses:
            mean = (Decimal(total_rating) / Decimal(responses)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            satisfaction = {
                "mean_rating": str(mean),
                "raters": raters,
                "responses": responses,
            }

    return {
        "as_of": report_day.isoformat(),
        "min_cohort": MIN_COHORT,
        "participants": participants if participants >= MIN_COHORT else SUPPRESSED,
        "onboarding": _metric(participants, onboarded, participants),
        "save_success_rate": _metric(attempt_users, successes, attempts),
        "delete_latest_rate": _metric(savers, totals["delete_latest"], successes),
        "edit_rate": _metric(savers, totals["edit"], successes),
        "retention": retention,
        "satisfaction": satisfaction,
    }


def _cell(metric: dict[str, Any]) -> str:
    value = metric.get("value_pct")
    if value == SUPPRESSED:
        return f"{SUPPRESSED} (suppressed)"
    if value is None:
        return "no data"
    return f"{value}% ({metric['numerator']}/{metric['denominator']}, users={metric['users']})"


def render_markdown(report: dict[str, Any]) -> str:
    sat = report["satisfaction"]
    sat_cell = (
        f"{SUPPRESSED} (suppressed)"
        if sat["mean_rating"] == SUPPRESSED
        else f"{sat['mean_rating']} / 5 (raters={sat['raters']}, responses={sat['responses']})"
    )
    rows = [
        ("Participants (distinct pseudonymous users)", str(report["participants"])),
        ("Successful onboarding (first transaction saved)", _cell(report["onboarding"])),
        ("Save success rate", _cell(report["save_success_rate"])),
        ("Delete-latest rate (per saved transaction)", _cell(report["delete_latest_rate"])),
        ("Edit rate (per saved transaction)", _cell(report["edit_rate"])),
    ]
    for n in RETENTION_DAYS:
        rows.append((f"Day-{n} retention", _cell(report["retention"][f"day_{n}"])))
    rows.append(("Satisfaction (mean UserFeedback rating)", sat_cell))
    lines = [
        "# MooToon pilot report",
        "",
        f"- As of (Asia/Bangkok): {report['as_of']}",
        f"- Minimum cohort size: {report['min_cohort']} (smaller groups shown as `{SUPPRESSED}`)",
        "- Aggregates only: no LINE user IDs, names, message text or per-person amounts.",
        "",
        "| Metric | Value |",
        "|---|---|",
    ]
    lines.extend(f"| {name} | {value} |" for name, value in rows)
    return "\n".join(lines) + "\n"
