"""Phase 3 / Phase 1J: the in-bot ``แจ้งปัญหา <ข้อความ>`` problem-report command."""

import re
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.orm import Session

import app as app_module
from database import configure_database, init_db
from line_fakes import LineRecorder
from messages import (
    HELP_TOPIC_TEXT,
    format_delete_all_confirmation_prompt,
    format_delete_all_no_data,
    format_delete_all_success,
    format_export_no_data,
    format_problem_report_instruction,
    format_problem_report_success,
    format_problem_report_too_long,
)
from models import (
    ExportToken, PendingAction, PendingTransaction, ProblemReport,
    ProcessedWebhookEvent, Transaction, UserFeedback,
)
from parser import (
    CommandKind, IncompleteCommand, InvalidProblemReportCommand,
    ProblemReportCommand, ProblemReportError, UnresolvedCommand, parse_batch,
    parse_command, parse_followup, parse_problem_report,
)
from repository import (
    PendingActionConflictError, add_problem_report, create_pending_action,
    get_user_data_summary, list_problem_reports,
)
from test_webhook import SECRET, _create_undo_snapshot, _post_text, _row_state, _signed_body, _text_event


NOW = datetime(2026, 10, 9, 3, 0, tzinfo=timezone.utc)
USER = "U-alice"
BOB = "U-bob"
INSTRUCTION = (
    "แจ้งปัญหาได้โดยพิมพ์ 'แจ้งปัญหา <ข้อความ>' ครับ ไม่ต้องให้คะแนน\n"
    "บอกสั้น ๆ ว่าทำอะไร คาดว่าจะเกิดอะไร และเกิดอะไรขึ้นจริง เช่น:\n"
    "แจ้งปัญหา พิมพ์สรุปเดือนนี้แล้ว คาดว่าจะเห็นยอดสรุป แต่บอตไม่ตอบ\n"
    "ใช้ตัวเลขสมมติและไม่ส่งรหัสผ่านหรือข้อมูลบัญชีครับ"
)
TOO_LONG = "ข้อความรายงานปัญหายาวเกินไป (สูงสุด 1000 ตัวอักษร) กรุณาสรุปแล้วส่งใหม่ครับ"
SUCCESS_PATTERN = re.compile(
    r"บันทึกรายงานปัญหาแล้วครับ 🐷\nรหัสอ้างอิง: PR-([0-9a-f]{32})\nขอบคุณที่ช่วยพัฒนาหมูตุ๋นครับ"
)


@pytest.fixture()
def db_session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'report-unit.db'}")
    init_db(engine)
    with Session(engine, expire_on_commit=False) as session:
        yield session
        session.rollback()
    engine.dispose()


@pytest.fixture()
def report_client(tmp_path, monkeypatch):
    engine = configure_database(f"sqlite:///{tmp_path / 'report-webhook.db'}")
    replies = []
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://mootoon.example")
    monkeypatch.setattr(app_module, "LINE_CHANNEL_SECRET", SECRET)
    monkeypatch.setattr(app_module, "LINE_CHANNEL_ACCESS_TOKEN", "test-access-token")
    LineRecorder(replies).install(monkeypatch, app_module)
    monkeypatch.setattr(app_module, "_utc_now", lambda: NOW)
    with TestClient(app_module.app) as client:
        yield client, engine, replies
    engine.dispose()


def _count(session, model=ProblemReport, user=USER):
    return session.scalar(select(func.count()).select_from(model).where(model.line_user_id == user))


def _start_delete_all(session, user=USER):
    assert create_pending_action(
        user, action_type="confirm_delete_all", target_transaction_id=0,
        now=NOW, session=session,
    )
    action = session.get(PendingAction, user)
    return action.action_id, action.version


def _seed_active_state(client, engine, action_type):
    if action_type == "undo_delete":
        _create_undo_snapshot(client, engine)
    elif action_type == "confirm_delete":
        assert _post_text(client, "seed", USER, "ข้าว 50").status_code == 200
        assert _post_text(client, "delete", USER, "ลบล่าสุด").status_code == 200
    assert _post_text(client, "draft", USER, "กาแฟ").status_code == 200
    if action_type == "confirm_delete_all":
        assert _post_text(client, "delete-all", USER, "ลบข้อมูลทั้งหมด").status_code == 200
    with Session(engine) as session:
        draft = session.get(PendingTransaction, USER)
        assert draft is not None
        action = session.get(PendingAction, USER)
        if action_type is not None:
            assert action.action_type == action_type
        return _row_state(draft), _row_state(action) if action is not None else None


# --- parsing -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "body"),
    [
        ("แจ้งปัญหา พิมพ์สรุปเดือนนี้แล้วบอตไม่ตอบ", "พิมพ์สรุปเดือนนี้แล้วบอตไม่ตอบ"),
        ("  แจ้งปัญหา   หมวดไม่ตรง  ", "หมวดไม่ตรง"),
        ("แจ้งปัญหา\tแท็บ", "แท็บ"),
        ("แจ้งปัญหา\nบรรทัดแรก\n  บรรทัดสอง", "บรรทัดแรก\n  บรรทัดสอง"),
        ("แจ้งปัญหา ข้าว 50 แล้ว   หมวดผิด 🐷", "ข้าว 50 แล้ว   หมวดผิด 🐷"),
        ("แจ้งปัญหา 50", "50"),
        ("แจ้งปัญหา ๕๐ Baht ABC", "๕๐ Baht ABC"),
    ],
)
def test_valid_report_forms_preserve_body(text, body):
    for parsed in (parse_problem_report(text), parse_command(text, now=date(2026, 10, 9))):
        assert parsed == ProblemReportCommand(CommandKind.PROBLEM_REPORT, body)


@pytest.mark.parametrize(
    "text", ["แจ้งปัญหา", "  แจ้งปัญหา  ", "แจ้งปัญหา \n\t ", "แจ้งปัญหาใหม่", "แจ้งปัญหา50", "แจ้งปัญหา:บอตไม่ตอบ"]
)
def test_bare_empty_and_missing_separator_return_instruction(text):
    expected = InvalidProblemReportCommand(ProblemReportError.INSTRUCTION)
    assert parse_problem_report(text) == expected
    assert parse_command(text, now=date(2026, 10, 9)) == expected


def test_length_limit_is_code_points_and_rejects_not_truncates():
    assert parse_problem_report("แจ้งปัญหา " + "ก") == ProblemReportCommand(CommandKind.PROBLEM_REPORT, "ก")
    exact = "ก" * 1000
    assert parse_problem_report(f"แจ้งปัญหา   {exact}   ").body == exact
    emoji = "🐷" * 1000
    assert parse_problem_report("แจ้งปัญหา " + emoji).body == emoji
    too_long = InvalidProblemReportCommand(ProblemReportError.TOO_LONG)
    assert parse_problem_report("แจ้งปัญหา " + "ก" * 1001) == too_long
    assert parse_problem_report("แจ้งปัญหา " + "🐷" * 1001) == too_long


@pytest.mark.parametrize("text", ["ข้าว 50 แจ้งปัญหา", "ช่วยแจ้งปัญหา 50", "รายงานปัญหา บอตไม่ตอบ"])
def test_embedded_keyword_and_aliases_are_not_report_triggers(text):
    assert parse_problem_report(text) is None
    assert not isinstance(
        parse_command(text, now=date(2026, 10, 9)),
        (ProblemReportCommand, InvalidProblemReportCommand),
    )


def test_report_and_feedback_are_distinct_intents():
    assert parse_problem_report("เสนอแนะ 5 ดี") is None
    assert parse_command("เสนอแนะ 5 ดี", now=date(2026, 10, 9)).kind == CommandKind.FEEDBACK


@pytest.mark.parametrize("text", ["แจ้งปัญหา ข้าว 50", "แจ้งปัญหา", "แจ้งปัญหา50", "แจ้งปัญหา " + "ก" * 1001])
def test_followup_rejects_report_commands_as_financial_evidence(text):
    draft = IncompleteCommand("expense", None, "อาหาร", date(2026, 10, 9), "ข้าว", "x")
    result = parse_followup(draft, text, now=date(2026, 10, 9))
    assert isinstance(result, UnresolvedCommand)


@pytest.mark.parametrize("text", ["แก้ แจ้งปัญหา ข้าว 50", "แก้ไข แจ้งปัญหา บอตพัง"])
def test_edit_prefixed_report_text_never_submits_a_report(text):
    parsed = parse_command(text, now=date(2026, 10, 9))
    assert isinstance(parsed, UnresolvedCommand)


def test_multiline_report_is_not_split_into_a_batch():
    text = "แจ้งปัญหา บรรทัดแรก\nข้าว 50\nกาแฟ 40"
    assert parse_batch(text, now=date(2026, 10, 9)) is None


# --- repository --------------------------------------------------------------


def test_repository_persists_exact_body_owner_utc_time_and_opaque_id(db_session):
    report = add_problem_report(USER, "  บอต   ไม่ตอบ\nเลย 🐷  ", now=NOW, session=db_session)
    assert re.fullmatch(r"[0-9a-f]{32}", report.id)
    assert USER not in report.id
    stored = db_session.get(ProblemReport, report.id)
    assert stored.body == "บอต   ไม่ตอบ\nเลย 🐷"
    assert stored.line_user_id == USER
    assert stored.created_at.replace(tzinfo=timezone.utc) == NOW


@pytest.mark.parametrize("body", ["", "   \n\t", "ก" * 1001])
def test_repository_rejects_invalid_body_before_action_mutation(db_session, body):
    action_id, version = _start_delete_all(db_session)
    with pytest.raises(ValueError):
        add_problem_report(
            USER, body, expected_action_id=action_id, expected_version=version,
            now=NOW, session=db_session,
        )
    assert _count(db_session) == 0
    assert db_session.get(PendingAction, USER).action_id == action_id


def test_repository_requires_both_occ_arguments(db_session):
    action_id, version = _start_delete_all(db_session)
    with pytest.raises(ValueError, match="together"):
        add_problem_report(USER, "x", expected_action_id=action_id, session=db_session)
    with pytest.raises(ValueError, match="together"):
        add_problem_report(USER, "x", expected_version=version, session=db_session)
    assert _count(db_session) == 0
    assert db_session.get(PendingAction, USER) is not None


@pytest.mark.parametrize("mismatch", ["user", "identity", "version", "type", "expiry"])
def test_occ_checks_every_guard_and_loser_inserts_nothing(db_session, mismatch):
    action_id, version = _start_delete_all(db_session)
    user, current = USER, NOW
    if mismatch == "user":
        _start_delete_all(db_session, BOB)
        user = BOB
    elif mismatch == "identity":
        action_id = "f" * 32
    elif mismatch == "version":
        version += 1
    elif mismatch == "type":
        db_session.get(PendingAction, USER).action_type = "confirm_delete"
        db_session.flush()
    elif mismatch == "expiry":
        current = NOW + timedelta(hours=1)
    with pytest.raises(PendingActionConflictError):
        add_problem_report(
            user, "บอตพัง", expected_action_id=action_id, expected_version=version,
            now=current, session=db_session,
        )
    assert _count(db_session, user=user) == 0
    assert db_session.get(PendingAction, USER) is not None


def test_listing_is_user_scoped_bounded_and_ordered(db_session):
    first = add_problem_report(USER, "first", now=NOW, session=db_session)
    second = add_problem_report(USER, "second", now=NOW + timedelta(minutes=1), session=db_session)
    bob = add_problem_report(BOB, "bob-private", now=NOW, session=db_session)
    reports = list_problem_reports(USER, session=db_session)
    assert [item.id for item in reports] == [second.id, first.id]
    assert all(item.line_user_id == USER for item in reports)
    assert bob.id not in {item.id for item in reports}
    assert [item.id for item in list_problem_reports(USER, limit=1, session=db_session)] == [second.id]
    with pytest.raises(ValueError):
        list_problem_reports(USER, limit=0, session=db_session)


def test_schema_adds_only_new_table_and_init_is_idempotent(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'schema.db'}")
    init_db(engine)
    init_db(engine)
    inspector = inspect(engine)
    assert "problem_reports" in inspector.get_table_names()
    columns = {column["name"] for column in inspector.get_columns("problem_reports")}
    assert columns == {"id", "line_user_id", "body", "created_at"}
    feedback_columns = {column["name"] for column in inspector.get_columns("user_feedback")}
    assert feedback_columns == {"id", "line_user_id", "rating", "comment", "created_at"}
    engine.dispose()


# --- webhook routing ---------------------------------------------------------


def test_webhook_success_reply_contains_reference_and_never_the_body(report_client):
    client, engine, replies = report_client
    assert _post_text(client, "report", USER, "แจ้งปัญหา secret-body-text 50").status_code == 200
    reply = replies[-1][1]
    match = SUCCESS_PATTERN.fullmatch(reply)
    assert match is not None
    assert "secret-body-text" not in reply
    with Session(engine) as session:
        report = session.get(ProblemReport, match.group(1))
        assert report.body == "secret-body-text 50"
        assert report.line_user_id == USER
        assert _count(session, Transaction) == 0
        assert _count(session, UserFeedback) == 0
        assert session.get(PendingTransaction, USER) is None
        cached = session.get(ProcessedWebhookEvent, "report")
        assert "secret-body-text" not in (cached.response_text or "")
        assert "secret-body-text" not in (cached.response_messages or "")
    assert reply == format_problem_report_success(match.group(1))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("แจ้งปัญหา", INSTRUCTION),
        ("แจ้งปัญหาใหม่", INSTRUCTION),
        ("แจ้งปัญหา50", INSTRUCTION),
        ("แจ้งปัญหา " + "ก" * 1000 + "ข", TOO_LONG),
    ],
)
def test_invalid_report_creates_nothing_and_never_echoes(report_client, text, expected):
    client, engine, replies = report_client
    assert _post_text(client, "invalid", USER, text).status_code == 200
    assert replies[-1][1] == expected
    with Session(engine) as session:
        assert _count(session) == 0
        assert _count(session, Transaction) == 0
        assert session.get(PendingTransaction, USER) is None
        assert session.get(PendingAction, USER) is None


def test_bare_command_opens_no_draft_and_next_message_routes_normally(report_client):
    client, engine, replies = report_client
    assert _post_text(client, "bare", USER, "แจ้งปัญหา").status_code == 200
    assert _post_text(client, "next", USER, "ข้าว 50").status_code == 200
    with Session(engine) as session:
        assert _count(session) == 0
        assert _count(session, Transaction) == 1


def test_1000_accepted_1001_rejected_over_webhook(report_client):
    client, engine, replies = report_client
    assert _post_text(client, "ok", USER, "แจ้งปัญหา " + "ก" * 1000).status_code == 200
    assert SUCCESS_PATTERN.fullmatch(replies[-1][1])
    assert _post_text(client, "long", USER, "แจ้งปัญหา " + "ก" * 1001).status_code == 200
    assert replies[-1][1] == TOO_LONG
    with Session(engine) as session:
        assert _count(session) == 1


@pytest.mark.parametrize("action_type", [None, "confirm_delete", "undo_delete", "confirm_delete_all"])
@pytest.mark.parametrize("text", ["แจ้งปัญหา", "แจ้งปัญหาใหม่", "แจ้งปัญหา " + "ก" * 1001])
def test_invalid_report_never_reads_pending_state(report_client, monkeypatch, action_type, text):
    client, engine, replies = report_client
    draft_before, action_before = _seed_active_state(client, engine, action_type)

    def forbidden(*args, **kwargs):
        pytest.fail("Invalid report must not read pending state or mutate")

    for name in ("get_pending_action", "get_pending_transaction", "add_problem_report", "parse_followup"):
        monkeypatch.setattr(app_module, name, forbidden)
    assert _post_text(client, "invalid-report", USER, text).status_code == 200
    with Session(engine) as session:
        assert _row_state(session.get(PendingTransaction, USER)) == draft_before
        action = session.get(PendingAction, USER)
        assert (_row_state(action) if action is not None else None) == action_before
        assert _count(session) == 0


@pytest.mark.parametrize("action_type", [None, "confirm_delete", "undo_delete"])
def test_valid_report_preserves_draft_and_other_actions_then_draft_completes(
    report_client, monkeypatch, action_type
):
    client, engine, replies = report_client
    draft_before, action_before = _seed_active_state(client, engine, action_type)

    def forbidden(*args, **kwargs):
        pytest.fail("A report must never read the transaction draft")

    with monkeypatch.context() as patch:
        patch.setattr(app_module, "get_pending_transaction", forbidden)
        assert _post_text(client, "report", USER, "แจ้งปัญหา 35 บาทก็ไม่ใช่ยอด").status_code == 200
    assert SUCCESS_PATTERN.fullmatch(replies[-1][1])
    with Session(engine) as session:
        assert _row_state(session.get(PendingTransaction, USER)) == draft_before
        action = session.get(PendingAction, USER)
        assert (_row_state(action) if action is not None else None) == action_before
        assert _count(session) == 1
        before_transactions = _count(session, Transaction)
    assert _post_text(client, "finish-draft", USER, "35").status_code == 200
    with Session(engine) as session:
        assert session.get(PendingTransaction, USER) is None
        assert _count(session, Transaction) == before_transactions + 1


def test_valid_report_invalidates_delete_all_confirmation(report_client):
    client, engine, replies = report_client
    assert _post_text(client, "seed", USER, "ข้าว 50").status_code == 200
    draft_before, _ = _seed_active_state(client, engine, "confirm_delete_all")
    assert _post_text(client, "report", USER, "แจ้งปัญหา ทดสอบ").status_code == 200
    assert SUCCESS_PATTERN.fullmatch(replies[-1][1])
    with Session(engine) as session:
        assert session.get(PendingAction, USER) is None
        assert _row_state(session.get(PendingTransaction, USER)) == draft_before
    assert _post_text(client, "stale-confirm", USER, "ยืนยัน").status_code == 200
    with Session(engine) as session:
        assert _count(session, Transaction) == 1
        assert _count(session) == 1


def test_report_occ_conflict_returns_retry_and_inserts_nothing(report_client, monkeypatch):
    client, engine, replies = report_client
    original = app_module.add_problem_report

    def race(line_user_id, body, **kwargs):
        session = kwargs["session"]
        session.get(PendingAction, line_user_id).version += 1
        session.flush()
        return original(line_user_id, body, **kwargs)

    assert _post_text(client, "seed", USER, "ข้าว 50").status_code == 200
    assert _post_text(client, "delete-all", USER, "ลบข้อมูลทั้งหมด").status_code == 200
    monkeypatch.setattr(app_module, "add_problem_report", race)
    assert _post_text(client, "report", USER, "แจ้งปัญหา race").status_code == 200
    assert replies[-1][1] == app_module.PENDING_ACTION_RETRY_REPLY
    with Session(engine) as session:
        assert _count(session) == 0


def test_expired_delete_all_is_cleaned_and_report_saved(report_client):
    client, engine, replies = report_client
    assert _post_text(client, "seed", USER, "ข้าว 50").status_code == 200
    assert _post_text(client, "delete-all", USER, "ลบข้อมูลทั้งหมด").status_code == 200
    with Session(engine) as session:
        session.get(PendingAction, USER).expires_at = NOW
        session.commit()
    assert _post_text(client, "report", USER, "แจ้งปัญหา หมดเวลา").status_code == 200
    assert SUCCESS_PATTERN.fullmatch(replies[-1][1])
    with Session(engine) as session:
        assert session.get(PendingAction, USER) is None
        assert _count(session) == 1


# --- delete all, CSV, isolation, idempotency ---------------------------------


def test_report_only_user_delete_all_gate_cancel_confirm_and_isolation(report_client):
    client, engine, replies = report_client
    assert _post_text(client, "report-a", USER, "แจ้งปัญหา A").status_code == 200
    assert _post_text(client, "report-b", BOB, "แจ้งปัญหา B").status_code == 200
    with Session(engine) as session:
        summary = get_user_data_summary(USER, now=NOW, session=session)
        assert summary.has_problem_reports and summary.has_any_data
        assert not summary.has_feedback and summary.transaction_count == 0
        assert not get_user_data_summary("U-empty", now=NOW, session=session).has_any_data
        bob_before = _row_state(session.scalar(select(ProblemReport).where(ProblemReport.line_user_id == BOB)))
        own_before = _row_state(session.scalar(select(ProblemReport).where(ProblemReport.line_user_id == USER)))
    assert _post_text(client, "trigger", USER, "ลบข้อมูลทั้งหมด").status_code == 200
    assert replies[-1][1] == format_delete_all_confirmation_prompt(0)
    assert "รายงานปัญหา" in replies[-1][1]
    assert _post_text(client, "cancel", USER, "ยกเลิก").status_code == 200
    with Session(engine) as session:
        assert _row_state(session.scalar(select(ProblemReport).where(ProblemReport.line_user_id == USER))) == own_before
    assert _post_text(client, "trigger-again", USER, "ลบข้อมูลทั้งหมด").status_code == 200
    assert _post_text(client, "confirm", USER, "ยืนยัน").status_code == 200
    assert replies[-1][1] == format_delete_all_success()
    assert "รายงานปัญหา" in replies[-1][1]
    with Session(engine) as session:
        assert _count(session) == 0
        assert _row_state(session.scalar(select(ProblemReport).where(ProblemReport.line_user_id == BOB))) == bob_before
    assert _post_text(client, "empty", USER, "ลบข้อมูลทั้งหมด").status_code == 200
    assert replies[-1][1] == format_delete_all_no_data()
    # Replaying the original cached event never recreates the deleted report.
    assert _post_text(client, "report-a", USER, "แจ้งปัญหา A").status_code == 200
    with Session(engine) as session:
        assert _count(session) == 0


def test_user_a_report_does_not_touch_user_b_pending_action(report_client):
    client, engine, replies = report_client
    assert _post_text(client, "b-seed", BOB, "ข้าว 50").status_code == 200
    assert _post_text(client, "b-delete-all", BOB, "ลบข้อมูลทั้งหมด").status_code == 200
    with Session(engine) as session:
        bob_action = _row_state(session.get(PendingAction, BOB))
        assert bob_action is not None
    assert _post_text(client, "a-report", USER, "แจ้งปัญหา x").status_code == 200
    with Session(engine) as session:
        assert _row_state(session.get(PendingAction, BOB)) == bob_action
        assert list_problem_reports(BOB, session=session) == []


def test_reports_excluded_from_csv_and_export_tokens_untouched(report_client):
    client, engine, replies = report_client
    assert _post_text(client, "only-report", USER, "แจ้งปัญหา private-report-text").status_code == 200
    assert _post_text(client, "empty-export", USER, "ส่งออกข้อมูล").status_code == 200
    assert replies[-1][1] == format_export_no_data()
    with Session(engine) as session:
        assert _count(session, ExportToken) == 0
    assert _post_text(client, "seed", USER, "ข้าว 50").status_code == 200
    assert _post_text(client, "export", USER, "ส่งออกข้อมูล").status_code == 200
    url = replies[-1][1].splitlines()[-1]
    with Session(engine) as session:
        before_tokens = [_row_state(item) for item in session.scalars(select(ExportToken))]
    assert _post_text(client, "another", USER, "แจ้งปัญหา another-private-report").status_code == 200
    with Session(engine) as session:
        assert [_row_state(item) for item in session.scalars(select(ExportToken))] == before_tokens
    response = client.get(url)
    assert response.status_code == 200
    assert "private-report" not in response.text
    assert len(response.content.decode("utf-8-sig").splitlines()) == 2


def test_duplicate_event_inserts_once_and_reuses_reference(report_client):
    client, engine, replies = report_client
    for _ in range(2):
        assert _post_text(client, "same-event", USER, "แจ้งปัญหา dup").status_code == 200
    with Session(engine) as session:
        assert _count(session) == 1
    assert len(replies) == 1
    assert _post_text(client, "other-event", USER, "แจ้งปัญหา dup").status_code == 200
    with Session(engine) as session:
        assert _count(session) == 2


def test_report_requires_verified_webhook_signature(report_client):
    client, engine, replies = report_client
    body, _ = _signed_body({"events": [_text_event("bad", USER, "แจ้งปัญหา x")]})
    response = client.post(
        "/webhook", content=body,
        headers={"content-type": "application/json", "x-line-signature": "invalid"},
    )
    assert response.status_code == 400
    with Session(engine) as session:
        assert _count(session) == 0
        assert session.get(ProcessedWebhookEvent, "bad") is None


# --- messages ----------------------------------------------------------------


def test_message_copy_and_help_entry():
    assert format_problem_report_instruction() == INSTRUCTION
    assert format_problem_report_too_long() == TOO_LONG
    assert format_problem_report_success("a" * 32).count("PR-" + "a" * 32) == 1
    assert "แจ้งปัญหา: แจ้งปัญหา <ข้อความ> (ไม่ต้องให้คะแนน)" in HELP_TOPIC_TEXT["other"]
    assert '"เสนอแนะ 3 สรุปไม่ขึ้น"' in HELP_TOPIC_TEXT["other"]
    assert "ข้อเสนอแนะ" in format_delete_all_success()
    assert len(HELP_TOPIC_TEXT["other"]) <= 5000
