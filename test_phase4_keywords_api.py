"""A2: POST /api/me/keywords/clear wipes only the caller's learned words."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import repository
import webapp_routes as routes
from models import Transaction, UserKeyword
from test_webapp import A, B, TOKEN_B, assert_secure, headers, seed, web  # noqa: F401

PATH = "/api/me/keywords/clear"


def _post(client, body=None, *, token=None, raw: bytes | None = None, path: str = PATH):
    content = raw if raw is not None else json.dumps({} if body is None else body).encode("utf-8")
    auth = headers(token) if token is not None else headers()
    return client.post(path, content=content, headers={**auth, "content-type": "application/json"})


def _remember(engine, owner: str, *words: str) -> None:
    with Session(engine) as session:
        for word in words:
            repository.remember_keyword(owner, word, "expense", "ช้อปปิ้ง", session=session)
        session.commit()


def _keyword_count(engine, owner: str) -> int:
    with Session(engine) as session:
        return int(
            session.scalar(select(func.count()).select_from(UserKeyword).where(UserKeyword.line_user_id == owner)) or 0
        )


def _transaction_count(engine, owner: str) -> int:
    with Session(engine) as session:
        return int(session.scalar(select(func.count(Transaction.id)).where(Transaction.line_user_id == owner)) or 0)


def test_clear_removes_only_the_callers_words_and_keeps_transactions(web):
    client, engine, _ = web
    seed(engine)
    _remember(engine, A, "ข้าว", "ชาไข่มุก", "ค่าเทอม")
    _remember(engine, B, "ข้าว", "กาแฟ")
    transactions_before = _transaction_count(engine, A)

    response = _post(client)

    assert response.status_code == 200
    assert_secure(response)
    assert response.json() == {"cleared": 3}
    assert _keyword_count(engine, A) == 0
    assert _keyword_count(engine, B) == 2
    assert _transaction_count(engine, A) == transactions_before > 0

    # B clears B's own words only, and is told how many there were.
    other = _post(client, token=TOKEN_B)
    assert other.status_code == 200
    assert other.json() == {"cleared": 2}
    assert _keyword_count(engine, B) == 0


def test_clear_is_idempotent_and_reports_zero_when_nothing_is_remembered(web):
    client, engine, _ = web
    seed(engine)
    _remember(engine, A, "ข้าว")

    assert _post(client).json() == {"cleared": 1}
    again = _post(client)
    assert again.status_code == 200
    assert again.json() == {"cleared": 0}


def test_clear_lets_the_bot_forget_the_learned_word(web):
    client, engine, _ = web
    seed(engine)
    _remember(engine, A, "ข้าว", "กาแฟ")
    with Session(engine) as session:
        assert repository.load_lexicon(A, session=session)
    _post(client)
    with Session(engine) as session:
        assert repository.load_lexicon(A, session=session) == {}


def test_clear_route_enforces_auth_no_query_body_cap_and_exact_empty_object(web):
    client, engine, state = web
    seed(engine)
    _remember(engine, A, "ข้าว")

    # 1. Unauthenticated: 401 before any SQL.
    state["sql"].clear()
    unauth = client.post(PATH, json={})
    assert unauth.status_code == 401
    assert unauth.json()["code"] == "UNAUTHORIZED"
    assert state["sql"] == []
    assert_secure(unauth)

    # 2. Query string: 400 before any SQL.
    state["sql"].clear()
    with_query = _post(client, path=f"{PATH}?foo=bar")
    assert with_query.status_code == 400
    assert with_query.json()["code"] == "INVALID_REQUEST"
    assert state["sql"] == []

    # 3. Any key at all, non-objects, malformed and oversized bodies: 422 field 'body'.
    assert _post(client, {"unexpected": 1}).status_code == 422
    assert _post(client, {"unexpected": 1}).json()["field"] == "body"
    for bad_raw in (b"", b"[]", b"null", b"{bad", b"{" + b" " * 5000 + b"}"):
        bad = _post(client, raw=bad_raw)
        assert bad.status_code == 422 and bad.json()["field"] == "body"

    # Nothing was deleted by any rejected request.
    assert _keyword_count(engine, A) == 1


def test_clear_does_not_accept_other_methods_or_a_get(web):
    client, engine, _ = web
    seed(engine)
    _remember(engine, A, "ข้าว")
    assert client.get(PATH, headers=headers()).status_code in (404, 405)
    assert client.delete(PATH, headers=headers()).status_code in (404, 405)
    assert _keyword_count(engine, A) == 1


def test_clear_reports_503_when_the_database_write_fails(web, monkeypatch):
    client, engine, _ = web
    seed(engine)
    _remember(engine, A, "ข้าว")

    def boom(*args, **kwargs):
        raise OperationalError("DELETE", {}, Exception("down"))

    monkeypatch.setattr(routes, "clear_keywords", boom)
    response = _post(client)
    assert response.status_code == 503
    assert response.json()["code"] == "DATA_UNAVAILABLE"
    assert _keyword_count(engine, A) == 1


def test_source_wires_the_route_through_session_scope_and_threadpool():
    source = open(routes.__file__, encoding="utf-8").read()
    start = source.index('@router.post("/api/me/keywords/clear")')
    block = source[start : start + 400]
    assert "parse_empty_body(raw)" in block
    assert "run_in_threadpool(_apply_clear_keywords, owner)" in block
    apply_start = source.index("def _apply_clear_keywords")
    assert "database.session_scope()" in source[apply_start : apply_start + 300]


@pytest.mark.parametrize("method", ["PUT", "PATCH"])
def test_clear_route_has_no_put_or_patch(web, method):
    client, engine, _ = web
    seed(engine)
    response = client.request(method, PATH, content=b"{}", headers={**headers(), "content-type": "application/json"})
    assert response.status_code in (404, 405)
