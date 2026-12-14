"""A2 learned keywords: explicit correction, owner scope, and parser guardrails."""

import ast
from datetime import timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import Session

import app as app_module
import parser as parser_module
from database import init_db
from line_fakes import LineRecorder
from models import Transaction
from parser import (
    BatchCommand,
    CommandKind,
    IncompleteCommand,
    TransactionCommand,
    parse_batch,
    parse_command,
    parse_followup,
)
from repository import (
    add_transaction,
    clear_keywords,
    load_lexicon,
    remember_keyword,
    update_transaction,
)
from taxonomy import fallback_category
from test_phase2_api_edit import _text_event, _webhook_post
from test_phase2_api_writes import BASE_TX, _post_tx
from test_webapp import A, B, NOW, headers, web  # noqa: F401


def test_init_db_creates_keyword_table_on_existing_database():
    engine = create_engine('sqlite://')
    try:
        # Bootstrap the previous schema (all models except the new one).
        from models import Base, UserKeyword

        Base.metadata.create_all(engine, tables=[
            table for table in Base.metadata.sorted_tables if table is not UserKeyword.__table__
        ])
        assert not inspect(engine).has_table('user_keywords')
        init_db(engine)
        init_db(engine)
        with Session(engine) as session:
            remember_keyword(A, 'ข้าว', 'expense', 'ช้อปปิ้ง', session=session)
            assert load_lexicon(A, session=session) == {'ข้าว': ('expense', 'ช้อปปิ้ง')}
    finally:
        engine.dispose()


def test_latest_normalized_key_wins_and_cap_evicts_only_owner(web):
    _, engine, _ = web
    with Session(engine) as session:
        remember_keyword(A, ' Cafe\u0301   Latte ', 'expense', 'อาหาร', now=NOW, session=session)
        remember_keyword(B, 'Café Latte', 'income', 'ขายของ', now=NOW, session=session)
        for i in range(499):
            remember_keyword(A, f'item {i}', 'expense', 'อาหาร',
                             now=NOW + timedelta(seconds=i + 1), session=session)
        assert len(load_lexicon(A, session=session)) == 500
        remember_keyword(A, 'CAFÉ\tLATTE', 'expense', 'ช้อปปิ้ง',
                         now=NOW + timedelta(seconds=500), session=session)
        remember_keyword(A, 'last item', 'expense', 'อื่นๆ',
                         now=NOW + timedelta(seconds=501), session=session)
        words = load_lexicon(A, session=session)
        assert len(words) == 500
        assert 'item 0' not in words and 'item 1' in words
        assert words['café latte'] == ('expense', 'ช้อปปิ้ง')
        assert words['last item'] == ('expense', 'อื่นๆ')
        assert load_lexicon(B, session=session) == {'café latte': ('income', 'ขายของ')}
        clear_keywords(A, session=session)
        assert load_lexicon(A, session=session) == {}
        assert load_lexicon(B, session=session) == {'café latte': ('income', 'ขายของ')}


def test_category_edit_and_keyword_roll_back_together(web):
    _, engine, _ = web
    with Session(engine) as session:
        tx = add_transaction(A, 'expense', '50', 'อาหาร', description='ข้าว', session=session)
        tx_id = tx.id
        session.commit()
        with pytest.raises(RuntimeError), session.begin():
            update_transaction(A, tx_id, transaction_type='expense', amount='60',
                               category='เดินทาง', description='ข้าว', occurred_on=NOW.date(),
                               occurred_time=None, session=session)
            assert load_lexicon(A, session=session) == {'ข้าว': ('expense', 'เดินทาง')}
            raise RuntimeError('abort edit')
        assert session.get(Transaction, tx_id).category == 'อาหาร'
        assert load_lexicon(A, session=session) == {}


def test_pure_parser_uses_exact_owner_keys_and_preserves_direction_and_guards():
    tree = ast.parse(Path(parser_module.__file__).read_text(encoding='utf-8'))
    imported = {alias.name.split('.')[0] for node in ast.walk(tree)
                if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module.split('.')[0] for node in ast.walk(tree)
                 if isinstance(node, ast.ImportFrom) and node.module}
    assert not imported.intersection({'app', 'database', 'repository', 'models', 'sqlalchemy'})

    words = {'ข้าว': ('expense', 'ช้อปปิ้ง'), 'café latte': ('income', 'งานพิเศษ')}
    assert parse_command('ข้าว 50', now=NOW).category == 'อาหาร'
    assert parse_command('ข้าว 50', now=NOW, lexicon=words).category == 'ช้อปปิ้ง'
    assert parse_command('จ่าย ข้าว 50', now=NOW, lexicon=words).category == 'ช้อปปิ้ง'
    command = parse_command('รับ ข้าว 50', now=NOW, lexicon=words)
    assert (command.kind, command.category) == (CommandKind.INCOME, fallback_category('income'))
    command = parse_command('CAFE\u0301  Latte 50', now=NOW, lexicon=words)
    assert (command.kind, command.category) == (CommandKind.INCOME, 'งานพิเศษ')
    assert isinstance(parse_command('café latte เย็น 50', now=NOW, lexicon=words), IncompleteCommand)
    for text in ('ข้าว 50 60', 'พรุ่งนี้กินข้าว 50', 'ไม่ได้จ่ายค่าข้าว 50', 'ลบ ข้าว 50'):
        assert not isinstance(parse_command(text, now=NOW, lexicon=words), TransactionCommand)
    question = parse_command('ข้าวเท่าไหร่ 50', now=NOW,
                             lexicon={'ข้าวเท่าไหร่': ('expense', 'ช้อปปิ้ง')})
    assert not isinstance(question, TransactionCommand)
    assert words == {'ข้าว': ('expense', 'ช้อปปิ้ง'), 'café latte': ('income', 'งานพิเศษ')}


def test_lexicon_applies_to_batches_and_structured_followup():
    words = {'ข้าว': ('expense', 'ช้อปปิ้ง')}
    batch = parse_batch('ข้าว 50\nข้าว 60', now=NOW, lexicon=words)
    assert isinstance(batch, BatchCommand)
    assert [item.category for item in batch.items] == ['ช้อปปิ้ง', 'ช้อปปิ้ง']

    draft = parse_command('ข้าว', now=NOW, lexicon=words)
    assert isinstance(draft, IncompleteCommand)
    command = parse_followup(draft, '50', now=NOW, lexicon=words)
    assert (command.kind, command.category) == (CommandKind.EXPENSE, 'ช้อปปิ้ง')
    command = parse_followup(draft, 'รับ 50', now=NOW, lexicon=words)
    assert (command.kind, command.category) == (CommandKind.INCOME, fallback_category('income'))


def test_web_and_chat_learn_only_when_category_changes_and_share_owner_lexicon(web, monkeypatch):
    client, engine, _ = web
    LineRecorder().install(monkeypatch, app_module)
    monkeypatch.setattr(app_module, '_utc_now', lambda: NOW)
    lookup_owners = []
    original = app_module.load_directional_lexicons

    def load(owner, *, session):
        lookup_owners.append(owner)
        return original(owner, session=session)

    monkeypatch.setattr(app_module, 'load_directional_lexicons', load)

    def chat(event_id, text, owner=A):
        response = _webhook_post(client, _text_event(event_id, text, user=owner))
        assert response.status_code == 200

    created = _post_tx(client, dict(BASE_TX, description='ข้าว'))
    assert created.status_code == 201
    tx_id = created.json()['id']
    path = f'/api/me/transactions/{tx_id}'
    body = {key: value for key, value in BASE_TX.items() if key != 'request_id'}
    with Session(engine) as session:
        assert load_lexicon(A, session=session) == {}
    assert client.put(path, json=dict(body, description='ข้าว'), headers=headers()).status_code == 200
    with Session(engine) as session:
        assert load_lexicon(A, session=session) == {}
    edited = client.put(path, json=dict(body, description='ข้าว', category='เดินทาง'), headers=headers())
    assert edited.status_code == 200
    with Session(engine) as session:
        assert load_lexicon(A, session=session) == {'ข้าว': ('expense', 'เดินทาง')}
    assert client.put(path, json=dict(body, description='กาแฟ', category='เดินทาง'), headers=headers()).status_code == 200

    chat('keyword-help', 'ช่วยเหลือ')
    chat('keyword-summary', 'สรุปเดือนนี้')
    chat('keyword-invalid', 'ข้าว 50 60')
    assert lookup_owners == []
    chat('keyword-used', 'ข้าว 50')
    chat('keyword-isolated', 'ข้าว 50', owner=B)
    assert lookup_owners == [A, B]
    with Session(engine) as session:
        assert load_lexicon(A, session=session) == {'ข้าว': ('expense', 'เดินทาง')}
        assert load_lexicon(B, session=session) == {}
        rows = session.scalars(select(Transaction).where(Transaction.id != tx_id)).all()
        assert {row.line_user_id: row.category for row in rows} == {A: 'เดินทาง', B: 'อาหาร'}

    chat('keyword-chat-edit', 'แก้ รับ ข้าว 60')
    chat('keyword-chat-unchanged', 'แก้ รับ กล่อง 70')
    with Session(engine) as session:
        assert load_lexicon(A, session=session) == {'ข้าว': ('income', fallback_category('income'))}


def test_chat_delete_all_removes_learned_only_data_for_owner(web, monkeypatch):
    client, engine, _ = web
    LineRecorder().install(monkeypatch, app_module)
    monkeypatch.setattr(app_module, '_utc_now', lambda: NOW)
    with Session(engine) as session:
        for owner in (A, B):
            remember_keyword(owner, 'ข้าว', 'expense', 'เดินทาง', session=session)
        session.commit()
    for event_id, text in [('keyword-delete', 'ลบข้อมูลทั้งหมด'), ('keyword-confirm', 'ยืนยัน')]:
        assert _webhook_post(client, _text_event(event_id, text)).status_code == 200
    with Session(engine) as session:
        assert load_lexicon(A, session=session) == {}
        assert load_lexicon(B, session=session) == {'ข้าว': ('expense', 'เดินทาง')}
