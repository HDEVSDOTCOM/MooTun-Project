"""Owner-scoped custom categories through the chat rules and fake AI paths."""

import json

from database import session_scope
from repository import clear_keywords, create_user_category, delete_user_category, remember_keyword
from test_phase4_ai_flow import (
    AI_TEXT, FALLBACK, GOOD, OTHER, USER, _action, _consent, _propose, _send,
    _transactions, _visible, bot, postback, text,
)


def _category(owner, name, *keywords, kind="expense"):
    with session_scope() as session:
        return create_user_category(
            owner, transaction_type=kind, name=name, icon="coffee", hue="teal",
            keywords=list(keywords), session=session,
        ).id


def test_chat_keyword_precedence_and_clear_only_remembered_words(bot):
    _category(USER, "คาเฟ่", "ข้าว", "matcha")
    with session_scope() as session:
        remember_keyword(USER, "ข้าว", "expense", "เดินทาง", session=session)
    _send(bot, text("remembered", "ข้าว 50"), text("custom", "matcha 75"))
    _send(bot, text("default", "ข้าว 50", user=OTHER))
    assert {tx.description: tx.category for tx in _transactions(bot.engine)} == {
        "ข้าว": "เดินทาง", "matcha": "คาเฟ่",
    }
    assert [tx.category for tx in _transactions(bot.engine, OTHER)] == ["อาหาร"]
    with session_scope() as session:
        assert clear_keywords(USER, session=session) == 1
    _send(bot, text("custom-beats-taxonomy", "ข้าว 60"))
    assert any(tx.amount_satang == 6000 and tx.category == "คาเฟ่" for tx in _transactions(bot.engine))
    assert not bot.fake.calls


def test_chat_typo_and_edit_use_custom_category(bot):
    _category(USER, "คาเฟ่", "matcha")
    _send(bot, text("typofix", "mactha 55"))
    tx, = _transactions(bot.engine)
    assert (tx.category, tx.description) == ("คาเฟ่", "mactha")
    _send(bot, text("food", "ข้าว 50"), text("chat-edit", "แก้ matcha 70"))
    assert any(tx.amount_satang == 7000 and tx.category == "คาเฟ่" for tx in _transactions(bot.engine))
    assert not bot.fake.calls


def test_chat_uses_explicit_direction_for_a_keyword_shared_by_both_types(bot):
    _category(USER, "Studio costs", "studio")
    _category(USER, "Studio revenue", "studio", kind="income")

    _send(bot, text("studio-income", "รับ studio 100"), text("studio-expense", "จ่าย studio 100"))
    assert {(tx.transaction_type, tx.category) for tx in _transactions(bot.engine)} == {
        ("income", "Studio revenue"), ("expense", "Studio costs"),
    }

    _send(bot, text("studio-ambiguous", "studio 100"))
    assert len(_transactions(bot.engine)) == 2
    assert "รายรับ" in _visible(bot) and "รายจ่าย" in _visible(bot)

    _send(bot, text("studio-followup", "รับ"))
    assert [tx.category for tx in _transactions(bot.engine)].count("Studio revenue") == 2

    with session_scope() as session:
        remember_keyword(USER, "studio", "income", "เงินเดือน", session=session)
    _send(bot, text("studio-remembered", "รับ studio 200"), text("studio-other-direction", "จ่าย studio 200"))
    assert {(tx.transaction_type, tx.category) for tx in _transactions(bot.engine) if tx.amount_satang == 20000} == {
        ("income", "เงินเดือน"), ("expense", "Studio costs"),
    }


def test_ai_payload_and_validation_are_owner_and_type_scoped(bot):
    _category(USER, "คาเฟ่ส่วนตัว", "matcha")
    _category(USER, "งานศิลป์ส่วนตัว", "commission", kind="income")
    _category(OTHER, "หมวดของอีกคน", "latte")
    _consent(bot)
    _consent(bot, OTHER)
    bot.fake.tool_input = dict(GOOD, category="คาเฟ่ส่วนตัว")
    action_id = _propose(bot, "owner-ai")
    _send(bot, postback("owner-save", f"a=ais&id={action_id}"))
    assert [tx.category for tx in _transactions(bot.engine)] == ["คาเฟ่ส่วนตัว"]

    _send(bot, text("other-ai", AI_TEXT, user=OTHER))
    assert _visible(bot) == FALLBACK
    assert _action(bot.engine, OTHER) is None
    owner_payload, other_payload = (
        json.dumps(call["json"], ensure_ascii=False) for call in bot.fake.calls
    )
    assert "คาเฟ่ส่วนตัว" in owner_payload and "งานศิลป์ส่วนตัว" in owner_payload
    assert "หมวดของอีกคน" not in owner_payload
    assert "หมวดของอีกคน" in other_payload
    assert "คาเฟ่ส่วนตัว" not in other_payload and "งานศิลป์ส่วนตัว" not in other_payload
    assert all(private not in owner_payload + other_payload for private in (USER, OTHER, "matcha", "commission", "latte"))

    bot.fake.tool_input = dict(GOOD, category="งานศิลป์ส่วนตัว")
    _send(bot, text("wrong-type", AI_TEXT))
    assert _visible(bot) == FALLBACK
    assert _action(bot.engine) is None


def test_ai_does_not_store_a_category_removed_during_model_call(bot):
    category_id = _category(USER, "คาเฟ่ส่วนตัว", "matcha")
    _consent(bot)
    bot.fake.tool_input = dict(GOOD, category="คาเฟ่ส่วนตัว")

    def remove_category():
        with session_scope() as session:
            delete_user_category(USER, category_id, session=session)

    bot.fake.on_post = remove_category
    _send(bot, text("deleted-during-ai", AI_TEXT))
    assert _visible(bot) == FALLBACK
    assert _action(bot.engine) is None
    assert not _transactions(bot.engine)
