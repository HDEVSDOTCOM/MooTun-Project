"""Phase 4 contract for storing and exposing only explicit transaction times."""

from datetime import time
import json

import pytest
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session

import app as app_module
from database import init_db
from models import PendingAction, PendingTransaction, Transaction
from repository import add_transaction
from test_export import USER, _csv_rows, _issue, export_client  # noqa: F401
from test_phase2_api_edit import LineRecorder, _postback_event, _text_event, _webhook_post
from test_phase2_api_writes import BASE_TX, _post_tx, _tx_count
from test_webapp import A, NOW, headers, web  # noqa: F401


def test_init_db_adds_nullable_clock_columns_to_existing_sqlite_rows(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'before-a1.db'}")
    try:
        with engine.begin() as conn:
            conn.exec_driver_sql(
                "CREATE TABLE transactions (id INTEGER PRIMARY KEY, line_user_id VARCHAR(128), "
                "transaction_type VARCHAR(16), amount_satang BIGINT, category VARCHAR(100), "
                "description VARCHAR(500), occurred_on DATE, created_at DATETIME, "
                "edited_from TEXT, edited_at DATETIME)"
            )
            conn.exec_driver_sql(
                "INSERT INTO transactions VALUES (1, 'owner', 'expense', 5050, 'อาหาร', 'ข้าว', "
                "'2026-10-10', '2026-10-10 03:00:00', NULL, NULL)"
            )
            conn.exec_driver_sql(
                "CREATE TABLE pending_transactions (line_user_id VARCHAR(128) PRIMARY KEY, "
                "draft_id VARCHAR(32), transaction_type VARCHAR(16), amount_satang BIGINT, "
                "category VARCHAR(100), description VARCHAR(500), inference_rule VARCHAR(100), "
                "occurred_on DATE, created_at DATETIME, expires_at DATETIME, version INTEGER)"
            )
            conn.exec_driver_sql(
                "INSERT INTO pending_transactions VALUES ('owner', 'draft', 'expense', NULL, "
                "'อาหาร', 'ข้าว', NULL, '2026-10-10', '2026-10-10 03:00:00', '2026-10-10 04:00:00', 2)"
            )
            conn.exec_driver_sql(
                "CREATE TABLE pending_actions (line_user_id VARCHAR(128) PRIMARY KEY, "
                "action_id VARCHAR(32), version INTEGER, action_type VARCHAR(32), "
                "target_transaction_id INTEGER, created_at DATETIME, expires_at DATETIME, "
                "snapshot_transaction_id INTEGER, snapshot_transaction_type VARCHAR(16), "
                "snapshot_amount_satang BIGINT, snapshot_category VARCHAR(100), "
                "snapshot_description VARCHAR(500), snapshot_occurred_on DATE, snapshot_created_at DATETIME)"
            )
            conn.exec_driver_sql(
                "INSERT INTO pending_actions VALUES ('owner', 'action', 3, 'undo_delete', 2, "
                "'2026-10-10 03:00:00', '2026-10-10 04:00:00', 2, 'income', 2000, 'อื่นๆ', "
                "NULL, '2026-10-10', '2026-10-10 02:00:00')"
            )

        init_db(engine)
        init_db(engine)

        schema = inspect(engine)
        for table, name in (
            ('transactions', 'occurred_time'),
            ('pending_transactions', 'occurred_time'),
            ('pending_actions', 'snapshot_occurred_time'),
        ):
            col = next(c for c in schema.get_columns(table) if c['name'] == name)
            assert col['nullable'] and str(col['type']) == 'TIME'
        with Session(engine) as session:
            row = session.get(Transaction, 1)
            assert (row.amount_satang, row.occurred_time) == (5050, None)
            draft = session.get(PendingTransaction, 'owner')
            assert (draft.draft_id, draft.version, draft.occurred_time) == ('draft', 2, None)
            action = session.get(PendingAction, 'owner')
            assert (action.snapshot_amount_satang, action.version, action.snapshot_occurred_time) == (2000, 3, None)
    finally:
        engine.dispose()


def _edit_body(**fields):
    return {**{key: value for key, value in BASE_TX.items() if key != 'request_id'}, **fields}


def test_api_round_trip_replay_and_put_clear(web):
    client, engine, _ = web
    body = dict(BASE_TX, occurred_time='00:00')
    first = _post_tx(client, body)
    assert first.status_code == 201
    item = first.json()
    assert item['occurred_time'] == '00:00'
    tx_id = item['id']
    replay = _post_tx(client, body)
    assert (replay.status_code, replay.json()) == (200, item)
    assert _tx_count(engine, A) == 1
    assert client.get('/api/me/transactions?month=2026-10', headers=headers()).json()['items'] == [item]
    with Session(engine) as session:
        row = session.get(Transaction, tx_id)
        assert (row.occurred_time, row.amount_satang) == (time(0), 125_050)

    path = f'/api/me/transactions/{tx_id}'
    updated = client.put(path, json=_edit_body(occurred_time='23:59'), headers=headers())
    assert updated.status_code == 200
    assert updated.json()['occurred_time'] == '23:59'
    cleared = client.put(path, json=_edit_body(occurred_time=None), headers=headers())
    assert cleared.status_code == 200
    assert cleared.json()['occurred_time'] is None
    assert client.get('/api/me/transactions/recent', headers=headers()).json()['items'] == [cleared.json()]
    with Session(engine) as session:
        assert session.get(Transaction, tx_id).occurred_time is None


@pytest.mark.parametrize('method', ['POST', 'PUT', 'PATCH'])
@pytest.mark.parametrize('value', ['missing', '', '9:30', '24:00', '12:60', '14:30:00', ' 14:30', '14:30\n', '๑๔:๓๐', 1430, True])
def test_api_rejects_wrong_clock_shape_without_mutating(web, method, value):
    client, engine, _ = web
    path = '/api/me/transactions'
    if method == 'POST':
        body = dict(BASE_TX)
    else:
        created = _post_tx(client, dict(BASE_TX, occurred_time='09:30'))
        assert created.status_code == 201
        tx_id = created.json()['id']
        path += f'/{tx_id}'
        body = _edit_body()
    if value == 'missing':
        del body['occurred_time']
    else:
        body['occurred_time'] = value

    response = client.request(method, path, json=body, headers=headers())
    assert response.status_code == 422
    error = response.json()
    assert error['code'] == 'INVALID_FIELD'
    if value == 'missing':
        assert error['field'] == 'body'
    else:
        assert error['field'] == 'occurred_time'
        assert 'เวลาไม่ถูกต้อง' in error['message']
    if method == 'POST':
        assert _tx_count(engine, A) == 0
        assert _post_tx(client, dict(BASE_TX, occurred_time='09:30')).status_code == 201
    else:
        with Session(engine) as session:
            assert session.get(Transaction, tx_id).occurred_time == time(9, 30)


def test_web_delete_and_chat_undo_preserve_time_and_show_it_on_card(web, monkeypatch):
    client, engine, _ = web
    line = LineRecorder().install(monkeypatch, app_module)
    monkeypatch.setattr(app_module, '_utc_now', lambda: NOW)
    tx_id = _post_tx(client, dict(BASE_TX, occurred_time='06:42')).json()['id']
    assert client.delete(f'/api/me/transactions/{tx_id}', headers=headers()).status_code == 204
    with Session(engine) as session:
        assert session.get(Transaction, tx_id) is None
        action = session.get(PendingAction, A)
        assert action.snapshot_occurred_time == time(6, 42)
        data = f'a=undo&id={action.action_id}'
    result = _webhook_post(client, _postback_event('clock-undo', data))
    assert result.status_code == 200
    assert '06:42' in json.dumps(line.messages[-1][-1], ensure_ascii=False)
    with Session(engine) as session:
        assert session.get(PendingAction, A) is None
        assert session.get(Transaction, tx_id).occurred_time == time(6, 42)


def test_chat_draft_followup_and_time_only_edit(web, monkeypatch):
    client, engine, _ = web
    line = LineRecorder().install(monkeypatch, app_module)
    monkeypatch.setattr(app_module, '_utc_now', lambda: NOW)

    for event_id, text in [('draft-start', 'ข้าว'), ('draft-clock', '14:30')]:
        assert _webhook_post(client, _text_event(event_id, text)).status_code == 200
    with Session(engine) as session:
        draft = session.get(PendingTransaction, A)
        assert (draft.amount_satang, draft.occurred_time) == (None, time(14, 30))
    assert _webhook_post(client, _text_event('draft-amount', '50')).status_code == 200
    assert '14:30' in json.dumps(line.messages[-1][-1], ensure_ascii=False)
    with Session(engine) as session:
        assert session.get(PendingTransaction, A) is None
        tx = session.scalars(select(Transaction).where(Transaction.line_user_id == A)).one()
        assert (tx.amount_satang, tx.occurred_time) == (5000, time(14, 30))
        tx_id = tx.id
        tx_date = tx.occurred_on

    for event_id, text, expected in [
        ('edit-clock', 'แก้ไข 16:10', time(16, 10)),
        ('edit-without-clock', 'แก้ ข้าว 60', time(16, 10)),
        ('edit-with-clock', 'แก้ ข้าว 60 บ่าย 2', time(14)),
    ]:
        assert _webhook_post(client, _text_event(event_id, text)).status_code == 200
        with Session(engine) as session:
            tx = session.get(Transaction, tx_id)
            assert (tx.occurred_on, tx.occurred_time) == (tx_date, expected)
            assert tx.amount_satang == (5000 if event_id == 'edit-clock' else 6000)


def test_csv_appends_time_and_leaves_unspecified_time_empty(export_client):
    client, engine, replies = export_client
    with Session(engine) as session:
        add_transaction(USER, 'expense', '50', 'อาหาร', description='=ข้าว', occurred_time=time(0), session=session)
        add_transaction(USER, 'expense', '20', 'อาหาร', description='ชา', session=session)
        session.commit()
    url = _issue(client, replies)
    response = client.get(url)
    assert response.status_code == 200
    rows = _csv_rows(response)
    assert rows[0][5:7] == ['บันทึกเมื่อ', 'เวลาเกิดรายการ']
    assert all(len(row) == len(rows[0]) == 9 for row in rows)
    assert {r[3]: r[6] for r in rows[1:]} == {"'=ข้าว": '00:00', 'ชา': ''}
