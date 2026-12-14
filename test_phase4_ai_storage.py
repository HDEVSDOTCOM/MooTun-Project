"""Phase 4B storage: AI consent, usage limits and the confirm_ai_tx proposal."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, func, inspect, select, text
from sqlalchemy.orm import Session

import app as app_module
from database import init_db
from models import (
    AiConsent,
    AiUsage,
    AiUsageMonthly,
    Base,
    PendingAction,
    Transaction,
)
from repository import (
    AI_PROPOSAL_ACTION,
    AI_PROPOSAL_TTL,
    AiProposalOutcome,
    AiReserveStatus,
    PendingActionState,
    add_transaction,
    cancel_ai_proposal,
    confirm_ai_proposal,
    create_ai_proposal,
    create_pending_action,
    execute_delete_all,
    get_ai_consent,
    get_pending_action,
    get_user_data_summary,
    invalidate_pending_action,
    replace_pending_action_with_delete_all,
    reserve_ai_call,
    set_ai_consent,
)

USER = "U-ai-owner"
OTHER = "U-ai-other"
# 2026-12-14 10:00 Bangkok
NOW = datetime(2026, 12, 14, 3, 0, tzinfo=timezone.utc)


@dataclass(frozen=True)
class FakeProposal:
    transaction_type: str = "expense"
    amount: Decimal = Decimal("85.50")
    amount_satang: int = 8550
    category: str = "อาหาร"
    description: str | None = "ข้าวมันไก่"
    occurred_on: date = date(2026, 12, 14)
    occurred_time: time | None = time(12, 30)


@pytest.fixture()
def engine(tmp_path):
    db_engine = create_engine(f"sqlite:///{tmp_path / 'ai-storage.db'}")
    init_db(db_engine)
    yield db_engine
    db_engine.dispose()


@pytest.fixture()
def db(engine):
    with Session(engine, expire_on_commit=False) as session:
        yield session
        session.rollback()


def _tx_count(db: Session, owner: str = USER) -> int:
    return db.scalar(select(func.count(Transaction.id)).where(Transaction.line_user_id == owner))


def _reserve(db, owner=USER, *, now=NOW, daily=20, monthly=3000):
    return reserve_ai_call(owner, daily_limit=daily, monthly_limit=monthly, now=now, session=db)


# --- consent -----------------------------------------------------------------


def test_consent_roundtrip_with_timestamps(db):
    assert get_ai_consent(USER, session=db) is None
    set_ai_consent(USER, True, now=NOW, session=db)
    assert get_ai_consent(USER, session=db) is True
    later = NOW + timedelta(days=2)
    set_ai_consent(USER, False, now=later, session=db)
    assert get_ai_consent(USER, session=db) is False
    row = db.get(AiConsent, USER, populate_existing=True)
    assert row.decided_at.replace(tzinfo=timezone.utc) == later
    assert row.updated_at.replace(tzinfo=timezone.utc) == later
    assert get_ai_consent(OTHER, session=db) is None


def test_consent_rejects_non_bool(db):
    with pytest.raises(TypeError):
        set_ai_consent(USER, "on", now=NOW, session=db)  # type: ignore[arg-type]


# --- usage limits -------------------------------------------------------------


def test_user_daily_limit_counts_before_the_call(db):
    for _ in range(3):
        assert _reserve(db, daily=3).status == AiReserveStatus.ALLOWED
    refused = _reserve(db, daily=3)
    assert refused.status == AiReserveStatus.USER_LIMIT and not refused.allowed
    assert db.get(AiUsage, USER, populate_existing=True).call_count == 3
    # Another user has their own daily budget.
    assert _reserve(db, OTHER, daily=3).allowed


def test_daily_limit_resets_at_bangkok_midnight(db):
    last_minute = datetime(2026, 12, 14, 16, 59, tzinfo=timezone.utc)  # 23:59 Bangkok
    midnight = datetime(2026, 12, 14, 17, 0, tzinfo=timezone.utc)  # 00:00 Bangkok on the 15th
    assert _reserve(db, now=last_minute, daily=1).allowed
    assert _reserve(db, now=last_minute, daily=1).status == AiReserveStatus.USER_LIMIT
    assert _reserve(db, now=midnight, daily=1).allowed
    row = db.get(AiUsage, USER, populate_existing=True)
    assert row.day == date(2026, 12, 15) and row.call_count == 1


def test_global_monthly_limit_and_no_user_charge(db):
    assert _reserve(db, USER, monthly=2).allowed
    assert _reserve(db, OTHER, monthly=2).allowed
    refused = _reserve(db, USER, monthly=2)
    assert refused.status == AiReserveStatus.GLOBAL_LIMIT
    # The refused call did not consume the user's daily budget.
    assert db.get(AiUsage, USER, populate_existing=True).call_count == 1
    assert db.get(AiUsageMonthly, "2026-12", populate_existing=True).call_count == 2


def test_global_month_boundary_is_bangkok(db):
    end_of_nov = datetime(2026, 11, 30, 16, 59, tzinfo=timezone.utc)  # 23:59 Bangkok 30 Nov
    start_of_dec = datetime(2026, 11, 30, 17, 0, tzinfo=timezone.utc)  # 00:00 Bangkok 1 Dec
    assert _reserve(db, now=end_of_nov, monthly=1).allowed
    assert _reserve(db, OTHER, now=end_of_nov, monthly=1).status == AiReserveStatus.GLOBAL_LIMIT
    assert _reserve(db, OTHER, now=start_of_dec, monthly=1).allowed
    assert db.get(AiUsageMonthly, "2026-11", populate_existing=True).call_count == 1
    assert db.get(AiUsageMonthly, "2026-12", populate_existing=True).call_count == 1


def test_global_counter_holds_no_user_id():
    columns = {column.name for column in AiUsageMonthly.__table__.columns}
    assert columns == {"month", "call_count"}


def test_limit_notice_at_most_once_per_bangkok_day(db):
    assert _reserve(db, daily=0).notify_limit is True
    assert _reserve(db, daily=0).notify_limit is False
    assert _reserve(db, daily=0, now=NOW + timedelta(hours=5)).notify_limit is False
    assert _reserve(db, daily=0, monthly=0).notify_limit is False
    next_day = NOW + timedelta(days=1)
    assert _reserve(db, daily=0, now=next_day).notify_limit is True
    # An allowed call never asks for a notice.
    assert _reserve(db, OTHER).notify_limit is False


def test_limit_notice_also_for_global_limit(db):
    first = _reserve(db, monthly=0)
    assert first.status == AiReserveStatus.GLOBAL_LIMIT and first.notify_limit
    assert _reserve(db, monthly=0).notify_limit is False


@pytest.mark.parametrize("bad", [-1, True, 1.5, "20"])
def test_reserve_rejects_bad_limits(db, bad):
    with pytest.raises(ValueError):
        reserve_ai_call(USER, daily_limit=bad, monthly_limit=10, now=NOW, session=db)


# --- proposal -------------------------------------------------------------------


def _propose(db, proposal=None, *, now=NOW, owner=USER):
    return create_ai_proposal(owner, proposal or FakeProposal(), now=now, session=db)


def test_proposal_is_stored_as_confirm_ai_tx(db):
    action = _propose(db)
    assert action is not None
    assert action.action_type == AI_PROPOSAL_ACTION
    assert action.target_transaction_id == 0 and action.version == 1
    assert len(action.action_id) == 32
    assert action.expires_at.replace(tzinfo=timezone.utc) == NOW + AI_PROPOSAL_TTL
    assert AI_PROPOSAL_TTL == timedelta(minutes=10)
    assert action.snapshot_amount_satang == 8550
    assert action.snapshot_occurred_time == time(12, 30)
    assert _tx_count(db) == 0  # nothing saved before [บันทึก]


def test_save_writes_once_and_second_press_does_nothing(db):
    action = _propose(db)
    first = confirm_ai_proposal(USER, action.action_id, action.version, now=NOW, session=db)
    assert first.outcome == AiProposalOutcome.SAVED
    item = first.transaction
    assert item.amount_satang == 8550 and item.amount == Decimal("85.50")
    assert item.category == "อาหาร" and item.description == "ข้าวมันไก่"
    assert item.occurred_on == date(2026, 12, 14) and item.occurred_time == time(12, 30)
    assert db.get(PendingAction, USER, populate_existing=True) is None

    second = confirm_ai_proposal(USER, action.action_id, action.version, now=NOW, session=db)
    assert second.outcome == AiProposalOutcome.NOT_FOUND and second.transaction is None
    assert _tx_count(db) == 1


def test_save_without_version_uses_rotating_action_id(db):
    action = _propose(db)
    assert confirm_ai_proposal(USER, action.action_id, now=NOW, session=db).outcome == AiProposalOutcome.SAVED
    assert confirm_ai_proposal(USER, action.action_id, now=NOW, session=db).outcome == AiProposalOutcome.NOT_FOUND
    assert _tx_count(db) == 1


def test_save_with_stale_version_or_other_owner_is_refused(db):
    action = _propose(db)
    stale = confirm_ai_proposal(USER, action.action_id, action.version + 1, now=NOW, session=db)
    assert stale.outcome == AiProposalOutcome.NOT_FOUND
    other = confirm_ai_proposal(OTHER, action.action_id, action.version, now=NOW, session=db)
    assert other.outcome == AiProposalOutcome.NOT_FOUND
    assert _tx_count(db) == 0 and _tx_count(db, OTHER) == 0
    assert db.get(PendingAction, USER, populate_existing=True) is not None


def test_replacing_a_proposal_kills_the_old_card(db):
    old = _propose(db)
    old_id = old.action_id
    new = _propose(db, FakeProposal(amount=Decimal("40"), amount_satang=4000), now=NOW + timedelta(minutes=1))
    assert new.action_id != old_id and new.version == 2
    assert confirm_ai_proposal(USER, old_id, now=NOW, session=db).outcome == AiProposalOutcome.NOT_FOUND
    saved = confirm_ai_proposal(USER, new.action_id, now=NOW + timedelta(minutes=2), session=db)
    assert saved.outcome == AiProposalOutcome.SAVED and saved.transaction.amount_satang == 4000
    assert _tx_count(db) == 1


def test_cancel_drops_the_proposal_and_saves_nothing(db):
    action = _propose(db)
    assert cancel_ai_proposal(USER, action.action_id, action.version, now=NOW, session=db) == AiProposalOutcome.CANCELLED
    assert cancel_ai_proposal(USER, action.action_id, action.version, now=NOW, session=db) == AiProposalOutcome.NOT_FOUND
    assert confirm_ai_proposal(USER, action.action_id, now=NOW, session=db).outcome == AiProposalOutcome.NOT_FOUND
    assert _tx_count(db) == 0


def test_expiry_after_ten_minutes(db):
    action = _propose(db)
    just_before = NOW + timedelta(minutes=10) - timedelta(seconds=1)
    at_expiry = NOW + timedelta(minutes=10)
    assert get_pending_action(USER, now=just_before, session=db).state == PendingActionState.ACTIVE
    result = confirm_ai_proposal(USER, action.action_id, now=at_expiry, session=db)
    assert result.outcome == AiProposalOutcome.EXPIRED
    assert db.get(PendingAction, USER, populate_existing=True) is None
    assert _tx_count(db) == 0


def test_cancel_after_expiry_reports_expired(db):
    action = _propose(db)
    later = NOW + timedelta(minutes=11)
    assert cancel_ai_proposal(USER, action.action_id, now=later, session=db) == AiProposalOutcome.EXPIRED


def test_generic_expiry_cleanup_understands_the_new_type(db):
    _propose(db)
    later = NOW + timedelta(minutes=11)
    state = get_pending_action(USER, now=later, session=db)
    assert state.state == PendingActionState.EXPIRED_CLEANED
    assert state.action_type == AI_PROPOSAL_ACTION
    # The cleaned slot is free again for a delete confirmation.
    tx = add_transaction(USER, "expense", "10", "อาหาร", session=db)
    assert create_pending_action(USER, action_type="confirm_delete", target_transaction_id=tx.id, now=later, session=db)


def test_expired_slot_is_cleaned_before_a_new_proposal(db):
    tx = add_transaction(USER, "expense", "10", "อาหาร", session=db)
    assert create_pending_action(USER, action_type="confirm_delete", target_transaction_id=tx.id, now=NOW, session=db)
    later = NOW + timedelta(minutes=11)
    action = _propose(db, now=later)
    assert action is not None and action.action_type == AI_PROPOSAL_ACTION


@pytest.mark.parametrize("existing", ["confirm_delete", "confirm_delete_all", "undo_delete"])
def test_proposal_never_displaces_another_active_action(db, existing):
    tx = add_transaction(USER, "expense", "10", "อาหาร", session=db)
    if existing == "undo_delete":
        assert create_pending_action(USER, action_type="confirm_delete", target_transaction_id=tx.id, now=NOW, session=db)
        before = db.get(PendingAction, USER, populate_existing=True)
        db.execute(
            PendingAction.__table__.update()
            .where(PendingAction.line_user_id == USER)
            .values(action_type="undo_delete")
        )
    else:
        target = tx.id if existing == "confirm_delete" else 0
        assert create_pending_action(USER, action_type=existing, target_transaction_id=target, now=NOW, session=db)
    before = db.get(PendingAction, USER, populate_existing=True)
    snapshot = (before.action_type, before.action_id, before.version)

    assert _propose(db) is None
    after = db.get(PendingAction, USER, populate_existing=True)
    assert (after.action_type, after.action_id, after.version) == snapshot


def test_confirm_delete_paths_cannot_consume_a_proposal(db):
    action = _propose(db)
    assert get_pending_action(USER, now=NOW, session=db).action.action_type == AI_PROPOSAL_ACTION
    # The generic create path refuses the new type: it has its own creator.
    with pytest.raises(ValueError):
        create_pending_action(USER, action_type=AI_PROPOSAL_ACTION, target_transaction_id=0, now=NOW, session=db)
    from repository import PendingActionConflictError

    with pytest.raises(PendingActionConflictError):
        execute_delete_all(USER, action.version, expected_action_id=action.action_id, now=NOW, session=db)
    assert db.get(PendingAction, USER, populate_existing=True).action_type == AI_PROPOSAL_ACTION


def test_unrelated_mutation_may_discard_a_proposal(db):
    action = _propose(db)
    assert invalidate_pending_action(USER, action.version, expected_action_id=action.action_id, now=NOW, session=db)
    assert db.get(PendingAction, USER, populate_existing=True) is None


def test_delete_all_request_replaces_a_proposal(db):
    action = _propose(db)
    assert replace_pending_action_with_delete_all(
        USER, action.version, expected_action_id=action.action_id,
        expected_action_type=AI_PROPOSAL_ACTION, now=NOW, session=db,
    )
    assert confirm_ai_proposal(USER, action.action_id, now=NOW, session=db).outcome == AiProposalOutcome.NOT_FOUND


@pytest.mark.parametrize(
    "bad",
    [
        FakeProposal(transaction_type="transfer"),
        FakeProposal(amount=Decimal("1"), amount_satang=8550),
        FakeProposal(amount=Decimal("1000000000"), amount_satang=100_000_000_000),
        FakeProposal(category="  "),
        FakeProposal(occurred_on=datetime(2026, 12, 14)),  # type: ignore[arg-type]
        FakeProposal(occurred_time="12:30"),  # type: ignore[arg-type]
    ],
)
def test_invalid_proposal_is_refused_before_storage(db, bad):
    with pytest.raises((ValueError, TypeError)):
        _propose(db, bad)
    assert db.get(PendingAction, USER, populate_existing=True) is None


# --- chat "ยืนยัน" never confirms the AI proposal -------------------------------


@pytest.mark.parametrize("word", ["ยืนยัน", " ยืนยัน ", "เลิกทำ"])
def test_chat_confirm_word_cannot_save_the_ai_proposal(db, monkeypatch, word):
    monkeypatch.setattr(app_module, "_utc_now", lambda: NOW)
    action = _propose(db)
    app_module.handle_text_message(USER, word, NOW, db)
    assert _tx_count(db) == 0
    current = db.get(PendingAction, USER, populate_existing=True)
    assert current is not None
    assert (current.action_type, current.action_id, current.version) == (
        AI_PROPOSAL_ACTION, action.action_id, action.version,
    )


def test_chat_confirm_after_expiry_does_not_save(db, monkeypatch):
    later = NOW + timedelta(minutes=11)
    monkeypatch.setattr(app_module, "_utc_now", lambda: later)
    _propose(db)
    app_module.handle_text_message(USER, "ยืนยัน", later, db)
    assert _tx_count(db) == 0


# --- delete all ---------------------------------------------------------------


def test_delete_all_wipes_consent_and_user_usage_only(db):
    set_ai_consent(USER, True, now=NOW, session=db)
    set_ai_consent(OTHER, True, now=NOW, session=db)
    assert _reserve(db).allowed and _reserve(db, OTHER).allowed
    assert get_user_data_summary(USER, now=NOW, session=db).has_ai_data

    assert create_pending_action(USER, action_type="confirm_delete_all", target_transaction_id=0, now=NOW, session=db)
    action = db.get(PendingAction, USER, populate_existing=True)
    execute_delete_all(USER, action.version, expected_action_id=action.action_id, now=NOW, session=db)

    assert db.get(AiConsent, USER, populate_existing=True) is None
    assert db.get(AiUsage, USER, populate_existing=True) is None
    assert get_ai_consent(OTHER, session=db) is True
    assert db.get(AiUsage, OTHER, populate_existing=True) is not None
    # The system-wide month counter has no user ID and is kept.
    assert db.get(AiUsageMonthly, "2026-12", populate_existing=True).call_count == 2
    db.expire_all()
    assert not get_user_data_summary(USER, now=NOW, session=db).has_any_data


def test_ai_data_alone_counts_as_data_for_delete_all(db):
    set_ai_consent(USER, False, now=NOW, session=db)
    summary = get_user_data_summary(USER, now=NOW, session=db)
    assert summary.transaction_count == 0 and summary.has_any_data


# --- migration ----------------------------------------------------------------


def test_init_db_adds_ai_tables_to_an_old_database(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE pending_actions ("
                "line_user_id VARCHAR(128) PRIMARY KEY, action_id VARCHAR(32) NOT NULL UNIQUE, "
                "version INTEGER NOT NULL, action_type VARCHAR(32) NOT NULL, "
                "target_transaction_id INTEGER NOT NULL, created_at DATETIME NOT NULL, "
                "expires_at DATETIME NOT NULL)"
            )
        )
        connection.execute(
            text(
                "CREATE TABLE transactions (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "line_user_id VARCHAR(128) NOT NULL, transaction_type VARCHAR(16) NOT NULL, "
                "amount_satang BIGINT NOT NULL, category VARCHAR(100) NOT NULL, "
                "description VARCHAR(500), occurred_on DATE NOT NULL, created_at DATETIME NOT NULL)"
            )
        )
    inspector = inspect(engine)
    assert not inspector.has_table("ai_consent")

    init_db(engine)
    init_db(engine)  # idempotent

    inspector = inspect(engine)
    for table in ("ai_consent", "ai_usage", "ai_usage_monthly"):
        assert inspector.has_table(table)
    with Session(engine, expire_on_commit=False) as session:
        action = create_ai_proposal(USER, FakeProposal(), now=NOW, session=session)
        assert confirm_ai_proposal(USER, action.action_id, now=NOW, session=session).outcome == AiProposalOutcome.SAVED
        assert reserve_ai_call(USER, daily_limit=1, monthly_limit=1, now=NOW, session=session).allowed
        session.commit()
    engine.dispose()


def test_tables_are_in_metadata():
    assert {"ai_consent", "ai_usage", "ai_usage_monthly"} <= set(Base.metadata.tables)


def test_old_consent_table_gains_provider_and_still_means_anthropic(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE ai_consent (line_user_id VARCHAR(128) PRIMARY KEY, consented BOOLEAN NOT NULL, "
            "decided_at DATETIME NOT NULL, updated_at DATETIME NOT NULL)"
        ))
        connection.execute(text(
            "INSERT INTO ai_consent VALUES (:u, 1, '2026-12-13 00:00:00', '2026-12-13 00:00:00')"
        ), {"u": USER})
    init_db(engine)
    init_db(engine)
    with Session(engine) as db:
        assert get_ai_consent(USER, session=db) is True
        assert get_ai_consent(USER, provider="api.maxplus-ai.cc", session=db) is None
    engine.dispose()
