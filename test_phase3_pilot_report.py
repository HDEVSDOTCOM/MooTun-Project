"""Goal #3: privacy-preserving pilot telemetry and pilot_report.py."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import app as app_module
import pilot_report
from database import configure_database, init_db
from line_fakes import LineRecorder
from models import PilotEvent, Transaction, UserFeedback
from pilot_metrics import (
    MIN_COHORT,
    SUPPRESSED,
    cohort_id,
    compute_report,
    delete_events_for_user,
    record_event,
    render_markdown,
)
from repository import add_transaction, add_user_feedback
from test_webapp import web  # noqa: F401 - pytest fixture
from test_webhook import SECRET, _post_text

SALT = "unit-test-pilot-salt"
USERS = [f"Upilotuser{i:028d}" for i in range(1, 7)]
SECRET_DESCRIPTIONS = ["ข้าวมันไก่ร้านลับ", "ค่าเรียนพิเศษคุณครูสมศรี"]
SECRET_AMOUNTS = ["1234.56", "98765"]
SECRET_COMMENT = "ความเห็นส่วนตัวมาก"
AS_OF = date(2026, 1, 10)


def _at(day: int) -> datetime:
    # 12:00 Asia/Bangkok on 2026-01-<day>.
    return datetime(2026, 1, day, 5, 0, tzinfo=timezone.utc)


# (user index, day, kinds...)
SCENARIO = [
    (0, 1, "active", "save", "save", "edit"),
    (0, 2, "active"),
    (0, 8, "active"),
    (1, 1, "active", "draft", "save_from_draft", "delete_latest"),
    (1, 4, "active"),
    (2, 1, "active", "unresolved"),
    (2, 11, "active"),  # after as_of: ignored
    (3, 2, "active", "save"),
    (3, 3, "active"),
    (4, 5, "active", "save"),
    (5, 9, "active", "save", "unresolved"),
]
RATINGS = [(0, 5), (1, 4), (2, 4), (3, 3), (4, 5), (0, 2)]


def _seed(session: Session, scenario=SCENARIO, ratings=RATINGS) -> None:
    for user_index, day, *kinds in scenario:
        for kind in kinds:
            assert record_event(session, USERS[user_index], kind, at=_at(day), salt=SALT)
    for user_index, rating in ratings:
        add_user_feedback(
            USERS[user_index], rating, comment=SECRET_COMMENT, now=_at(1), session=session
        )
    # Feedback submitted after AS_OF must be ignored by --as-of reports.
    if ratings:
        add_user_feedback(USERS[5], 1, comment=SECRET_COMMENT, now=_at(11), session=session)
    for user in USERS[:2]:
        for description, amount in zip(SECRET_DESCRIPTIONS, SECRET_AMOUNTS):
            add_transaction(user, "expense", amount, "อาหาร", description=description, session=session)
    session.flush()


@pytest.fixture()
def db_path(tmp_path):
    path = tmp_path / "pilot dir" / "pilot.db"
    path.parent.mkdir()
    engine = create_engine(f"sqlite:///{path}")
    init_db(engine)
    engine.dispose()
    return path


@pytest.fixture()
def seeded_path(db_path):
    engine = create_engine(f"sqlite:///{db_path}")
    with Session(engine) as session:
        _seed(session)
        session.commit()
    engine.dispose()
    return db_path


def _run_cli(capsys, *args) -> str:
    assert pilot_report.main(list(args)) == 0
    return capsys.readouterr().out


# --- hashing / recording -------------------------------------------------


def test_cohort_id_is_salted_one_way_hmac():
    first = cohort_id(USERS[0], SALT)
    assert first == cohort_id(USERS[0], SALT)
    assert len(first) == 64 and all(c in "0123456789abcdef" for c in first)
    assert first != cohort_id(USERS[0], "other-salt")
    assert first != cohort_id(USERS[1], SALT)
    assert USERS[0] not in first
    with pytest.raises(ValueError):
        cohort_id(USERS[0], "")


def test_record_event_is_noop_without_salt(db_path, monkeypatch):
    monkeypatch.delenv("PILOT_SALT", raising=False)
    engine = create_engine(f"sqlite:///{db_path}")
    with Session(engine) as session:
        assert record_event(session, USERS[0], "active") is False
        session.flush()
        assert session.scalar(select(func.count()).select_from(PilotEvent)) == 0
        with pytest.raises(ValueError):
            record_event(session, USERS[0], "not-a-kind", salt=SALT)
    engine.dispose()


def test_pilot_event_row_holds_no_identity_text_or_amount(db_path):
    columns = {column.name for column in PilotEvent.__table__.columns}
    assert columns == {"id", "cohort_id", "kind", "day"}
    engine = create_engine(f"sqlite:///{db_path}")
    with Session(engine) as session:
        record_event(session, USERS[0], "save", at=_at(1), salt=SALT)
        session.flush()
        row = session.scalars(select(PilotEvent)).one()
        assert row.cohort_id == cohort_id(USERS[0], SALT)
        assert row.day == date(2026, 1, 1)
        # Bangkok day bucket: 23:30 UTC on Jan 1 is Jan 2 in Bangkok.
        record_event(session, USERS[0], "active", at=datetime(2026, 1, 1, 23, 30, tzinfo=timezone.utc), salt=SALT)
        session.flush()
        assert date(2026, 1, 2) in set(session.scalars(select(PilotEvent.day)))
        assert delete_events_for_user(session, USERS[0], salt=SALT) == 2
    engine.dispose()


# --- metric values ---------------------------------------------------------


def test_metrics_match_hand_computed_values(seeded_path):
    engine = create_engine(f"sqlite:///{seeded_path}")
    with Session(engine) as session:
        report = compute_report(session, as_of=AS_OF)
    engine.dispose()

    assert report["as_of"] == "2026-01-10"
    assert report["min_cohort"] == MIN_COHORT == 5
    assert report["participants"] == 6
    assert report["onboarding"] == {"value_pct": "83.3", "numerator": 5, "denominator": 6, "users": 6}
    assert report["save_success_rate"] == {"value_pct": "75.0", "numerator": 6, "denominator": 8, "users": 6}
    assert report["delete_latest_rate"] == {"value_pct": "16.7", "numerator": 1, "denominator": 6, "users": 5}
    assert report["edit_rate"] == {"value_pct": "16.7", "numerator": 1, "denominator": 6, "users": 5}
    assert report["retention"]["day_1"] == {"value_pct": "50.0", "numerator": 3, "denominator": 6, "users": 6}
    assert report["retention"]["day_3"] == {"value_pct": "40.0", "numerator": 2, "denominator": 5, "users": 5}
    # Only 4 users are eligible for Day-7 by 2026-01-10.
    assert report["retention"]["day_7"] == {"value_pct": SUPPRESSED, "users": SUPPRESSED}
    assert report["satisfaction"] == {"mean_rating": "3.83", "raters": 5, "responses": 6}


def test_small_cohort_is_suppressed_everywhere(db_path):
    engine = create_engine(f"sqlite:///{db_path}")
    scenario = [(0, 1, "active", "save"), (1, 1, "active", "save"), (2, 2, "active", "draft"), (0, 5, "active")]
    with Session(engine) as session:
        _seed(session, scenario=scenario, ratings=[(0, 5), (1, 1)])
        report = compute_report(session, as_of=AS_OF)
    engine.dispose()

    assert report["participants"] == SUPPRESSED
    for key in ("onboarding", "save_success_rate", "delete_latest_rate", "edit_rate"):
        assert report[key] == {"value_pct": SUPPRESSED, "users": SUPPRESSED}
    for n in (1, 3, 7):
        assert report["retention"][f"day_{n}"]["value_pct"] == SUPPRESSED
    assert report["satisfaction"] == {"mean_rating": SUPPRESSED, "raters": SUPPRESSED}
    serialized = json.dumps(report)
    assert '"numerator"' not in serialized and '"responses"' not in serialized


# --- CLI output ------------------------------------------------------------


def _assert_private(output: str, path) -> None:
    for user in USERS:
        assert user not in output
        assert cohort_id(user, SALT) not in output
    for secret in [*SECRET_DESCRIPTIONS, *SECRET_AMOUNTS, SECRET_COMMENT, "อาหาร", SALT, str(path)]:
        assert secret not in output


def test_cli_json_and_markdown(seeded_path, capsys):
    raw = _run_cli(capsys, "--format", "json", "--db", str(seeded_path), "--as-of", "2026-01-10")
    report = json.loads(raw)
    assert report["onboarding"]["value_pct"] == "83.3"
    assert report["satisfaction"]["mean_rating"] == "3.83"
    _assert_private(raw, seeded_path)

    markdown = _run_cli(capsys, "--format", "markdown", "--db", str(seeded_path), "--as-of", "2026-01-10")
    assert markdown.startswith("# MooToon pilot report")
    assert "| Successful onboarding (first transaction saved) | 83.3% (5/6, users=6) |" in markdown
    assert "| Save success rate | 75.0% (6/8, users=6) |" in markdown
    assert "| Day-7 retention | n<5 (suppressed) |" in markdown
    assert "| Satisfaction (mean UserFeedback rating) | 3.83 / 5 (raters=5, responses=6) |" in markdown
    assert markdown == render_markdown(report)
    _assert_private(markdown, seeded_path)

    url_output = _run_cli(capsys, "--format", "json", "--db", f"sqlite:///{seeded_path}", "--as-of", "2026-01-10")
    assert json.loads(url_output) == report


def test_cli_empty_database_and_database_without_pilot_table(db_path, tmp_path, capsys):
    report = json.loads(_run_cli(capsys, "--format", "json", "--db", str(db_path)))
    assert report["participants"] == SUPPRESSED
    assert report["satisfaction"]["mean_rating"] == SUPPRESSED
    assert "n<5" in _run_cli(capsys, "--db", str(db_path))

    bare = tmp_path / "bare.db"
    engine = create_engine(f"sqlite:///{bare}")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE unrelated (id INTEGER)"))
    engine.dispose()
    report = json.loads(_run_cli(capsys, "--format", "json", "--db", str(bare)))
    assert report["onboarding"]["value_pct"] == SUPPRESSED


def test_cli_missing_file_is_not_created(tmp_path):
    missing = tmp_path / "nope.db"
    with pytest.raises(FileNotFoundError):
        pilot_report.main(["--db", str(missing)])
    assert not missing.exists()


def test_cli_engine_is_read_only(seeded_path):
    before = seeded_path.read_bytes()
    engine = pilot_report.read_only_engine(str(seeded_path))
    with pytest.raises(OperationalError):
        with engine.begin() as connection:
            connection.execute(text("DELETE FROM pilot_events"))
    pilot_report.build_report(engine, as_of=AS_OF)
    engine.dispose()
    assert seeded_path.read_bytes() == before


# --- webhook integration -----------------------------------------------------


@pytest.fixture()
def pilot_client(tmp_path, monkeypatch):
    engine = configure_database(f"sqlite:///{tmp_path / 'pilot-webhook.db'}")
    replies = []
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setattr(app_module, "LINE_CHANNEL_SECRET", SECRET)
    monkeypatch.setattr(app_module, "LINE_CHANNEL_ACCESS_TOKEN", "test-access-token")
    LineRecorder(replies).install(monkeypatch, app_module)
    with TestClient(app_module.app) as client:
        yield client, engine
    engine.dispose()


def _kinds(engine, user):
    with Session(engine) as session:
        return sorted(
            session.scalars(
                select(PilotEvent.kind).where(PilotEvent.cohort_id == cohort_id(user, SALT))
            )
        )


def test_webhook_records_pseudonymous_events_when_salt_set(pilot_client, monkeypatch):
    client, engine = pilot_client
    monkeypatch.setenv("PILOT_SALT", SALT)
    user = USERS[0]
    for event_id, message in [
        ("p1", "ข้าว 50"),
        ("p2", "กาแฟ"),
        ("p3", "35"),
        ("p4", "ลบล่าสุด"),
    ]:
        assert _post_text(client, event_id, user, message).status_code == 200
    # Redelivery of an already-processed event records nothing new.
    assert _post_text(client, "p1", user, "ข้าว 50").status_code == 200

    kinds = _kinds(engine, user)
    assert kinds.count("active") == 4
    assert kinds.count("save") == 1
    assert kinds.count("draft") == 1
    assert kinds.count("save_from_draft") == 1
    assert kinds.count("delete_latest") == 1
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(Transaction)) == 2
        stored = " ".join(
            f"{row.cohort_id} {row.kind} {row.day}" for row in session.scalars(select(PilotEvent))
        )
    assert user not in stored and "ข้าว" not in stored and "50" not in stored.split()


def test_webhook_records_nothing_without_salt(pilot_client, monkeypatch):
    client, engine = pilot_client
    monkeypatch.delenv("PILOT_SALT", raising=False)
    assert _post_text(client, "n1", USERS[1], "ข้าว 50").status_code == 200
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(PilotEvent)) == 0
        assert session.scalar(select(func.count()).select_from(Transaction)) == 1


def test_delete_all_removes_users_pilot_events_only(pilot_client, monkeypatch):
    client, engine = pilot_client
    monkeypatch.setenv("PILOT_SALT", SALT)
    assert _post_text(client, "d1", USERS[0], "ข้าว 50").status_code == 200
    assert _post_text(client, "d2", USERS[1], "ข้าว 60").status_code == 200
    assert _post_text(client, "d3", USERS[0], "ลบข้อมูลทั้งหมด").status_code == 200
    assert _post_text(client, "d4", USERS[0], "ยืนยัน").status_code == 200

    assert _kinds(engine, USERS[0]) == []
    assert _kinds(engine, USERS[1]) == ["active", "save"]
    with Session(engine) as session:
        assert session.scalar(
            select(func.count()).select_from(Transaction).where(Transaction.line_user_id == USERS[0])
        ) == 0
        assert session.scalar(select(func.count()).select_from(UserFeedback)) == 0


def test_miniapp_writes_record_pilot_events_without_double_counting_replays(web, monkeypatch):  # noqa: F811
    from test_webapp import A, headers

    client, engine, _ = web
    monkeypatch.setenv("PILOT_SALT", SALT)
    json_headers = {**headers(), "content-type": "application/json"}

    tx_body = {
        "request_id": "11111111111111111111111111111111",
        "transaction_type": "expense",
        "amount_baht": "50",
        "category": "อาหาร",
        "description": "ข้าว",
        "occurred_on": "2026-10-10",
        "occurred_time": None,
    }
    created = client.post("/api/me/transactions", json=tx_body, headers=json_headers)
    assert created.status_code == 201
    tx_id = created.json()["id"]
    # Replay of same request_id must not emit duplicate pilot events.
    assert client.post("/api/me/transactions", json=tx_body, headers=json_headers).status_code == 200

    edited = client.patch(
        f"/api/me/transactions/{tx_id}",
        json={
            "transaction_type": "expense",
            "amount_baht": "60",
            "category": "อาหาร",
            "description": "ข้าวพิเศษ",
            "occurred_on": "2026-10-10",
            "occurred_time": None,
        },
        headers=json_headers,
    )
    assert edited.status_code == 200
    assert client.delete(f"/api/me/transactions/{tx_id}", headers=headers()).status_code == 204
    assert client.put(
        "/api/me/savings",
        json={"title": "ซื้อหนังสือ", "target_baht": "1500", "deadline": None},
        headers=json_headers,
    ).status_code == 200
    progress_body = {"request_id": "22222222222222222222222222222222", "amount_baht": "100"}
    assert client.post("/api/me/savings/progress", json=progress_body, headers=json_headers).status_code == 200
    assert client.post("/api/me/savings/progress", json=progress_body, headers=json_headers).status_code == 200
    feedback_body = {"request_id": "33333333333333333333333333333333", "rating": 5, "comment": None}
    assert client.post("/api/me/feedback", json=feedback_body, headers=json_headers).status_code == 204
    assert client.post("/api/me/feedback", json=feedback_body, headers=json_headers).status_code == 204

    kinds = _kinds(engine, A)
    assert kinds.count("save") == 1
    assert kinds.count("edit") == 1
    assert kinds.count("active") == 6
