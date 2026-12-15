"""Phase 4 of the cards plan: no chat reply is plain text any more.

Inputs that cover every group go through the webhook; each answer must be Flex with no emoji in the
card body, a short altText and quick-reply labels that fit LINE. Static checks keep a text reply from
creeping back into ``app.py``.
"""

from __future__ import annotations

import ast
import base64
import hashlib
import hmac
import json
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app as app_module
import messages
from database import configure_database
from line_fakes import LineRecorder
from messages import HELP_TOPIC_ALT, HELP_TOPIC_TEXT, UNKNOWN_HEADING
from replies import ALT_TEXT_LIMIT

SECRET = "phase4-secret"
BASE = "https://mootun.example"
ROOT = Path(__file__).resolve().parent
# Emoji and pictographs (Extended_Pictographic, by block: Python's re has no \p classes).
PICTOGRAPH = re.compile(
    "[©®‼⁉™ℹ↔-↪⌀-⏿Ⓜ▪-◾"
    "☀-➿⤴⤵⬀-⯿〰〽㊗㊙\U0001f000-\U0001faff]"
)


@pytest.fixture()
def bot(tmp_path, monkeypatch):
    engine = configure_database(f"sqlite:///{tmp_path / 'phase4.db'}")
    monkeypatch.setattr(app_module, "LINE_CHANNEL_SECRET", SECRET)
    monkeypatch.setattr(app_module, "LINE_CHANNEL_ACCESS_TOKEN", "test-access-token")
    monkeypatch.setenv("MINIAPP_DEVELOPING_LIFF_ID", "123-abc")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", BASE)
    line = LineRecorder().install(monkeypatch, app_module)
    with TestClient(app_module.app) as client:
        yield client, line
    engine.dispose()


def _post(client, event):
    body = json.dumps({"events": [event]}, ensure_ascii=False, separators=(",", ":")).encode()
    signature = base64.b64encode(hmac.new(SECRET.encode(), body, hashlib.sha256).digest()).decode()
    return client.post("/webhook", content=body,
                       headers={"content-type": "application/json", "x-line-signature": signature})


def _event(kind, number, **extra):
    return {"type": kind, "webhookEventId": f"p4-{number}", "timestamp": 1_793_500_000_000,
            "replyToken": f"rt-{number}", "source": {"type": "user", "userId": "U-p4"}, **extra}


def _walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def _card_words(message) -> list[str]:
    return [node["text"] for node in _walk(message["contents"]) if isinstance(node.get("text"), str)]


def _utf16(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


# (group, what the user sends or presses). Text is a message, "a=..." is a postback.
STEPS = [
    (1, "ฟหกดเ"),                       # cannot be read
    (1, "จ่าย รับ ข้าว 50"),             # a specific reason
    (2, "ข้าว"),                         # how many baht
    (2, "ฟหก"),                          # an incomplete follow-up
    (3, "ยกเลิก"),                       # cancels the draft
    (2, "50"),                           # income or expense
    (2, "รายจ่าย"),                      # saves from the draft
    (2, "ข้าว 50 จากชื่อผิด"),           # an unknown account
    (10, "ข้าว 50\nฟหกดเ"),              # a batch with one bad line
    (10, "กาแฟ 40\nน้ำ 20"),             # a saved batch
    (5, "ล่าสุด"),
    (6, "ยอดบัญชี"),
    (4, "เป้าหมาย"),                     # no goal yet
    (4, "ออม 100"),                      # no goal yet (progress)
    (4, "ตั้งเป้า 1500 ซื้อหนังสือ"),
    (4, "ออม 100"),
    (4, "เป้าหมาย"),
    (4, "ออม 1400"),                     # reaches the goal
    (7, "ส่งออกข้อมูล"),
    (8, "เสนอแนะ"),
    (8, "เสนอแนะ 9"),
    (8, "เสนอแนะ 5 ดีมาก"),
    (8, "แจ้งปัญหา"),
    (8, "แจ้งปัญหา " + "ก" * 1001),
    (8, "แจ้งปัญหา ทดสอบ"),
    (9, "ช่วยเหลือ"),
    *((9, f"a=help&t={topic}") for topic in HELP_TOPIC_TEXT),
    (3, "ลบล่าสุด"),                    # asks for a yes
    (3, "เลิกทำ"),                       # not deleted yet
    (3, "ยืนยัน"),                       # deleted
    (3, "เลิกทำ"),                       # restored
    (3, "ลบล่าสุด"),
    (3, "ยกเลิก"),
    (3, "ลบข้อมูลทั้งหมด"),
    (3, "ยกเลิก"),
    (3, "ลบข้อมูลทั้งหมด"),
    (3, "ยืนยัน"),
    (3, "ลบข้อมูลทั้งหมด"),              # nothing left to delete
    (3, "ลบล่าสุด"),
    (3, "เลิกทำ"),
    (10, "แก้ 60"),
    (10, "a=del&t=99999"),
    (10, "a=undo&id=" + "0" * 32),
    (7, "ส่งออกข้อมูล"),                 # nothing to export
    (5, "ล่าสุด"),                       # nothing recent
]


def _send(client, line, number, kind_data):
    before = len(line.messages)
    if kind_data.startswith("a="):
        event = _event("postback", number, postback={"data": kind_data})
    else:
        event = _event("message", number, message={"type": "text", "id": f"m{number}", "text": kind_data})
    assert _post(client, event).status_code == 200
    assert len(line.messages) == before + 1, kind_data
    return line.messages[-1]


def test_every_group_answers_with_cards_only(bot):
    client, line = bot
    for number, (group, data) in enumerate(STEPS):
        messages_sent = _send(client, line, number, data)
        assert 1 <= len(messages_sent) <= 5
        for message in messages_sent:
            where = f"group {group}: {data[:30]!r}"
            assert message["type"] == "flex", where
            assert not PICTOGRAPH.search(json.dumps(message["contents"], ensure_ascii=False)), where
            assert 0 < len(message["altText"]) <= ALT_TEXT_LIMIT, where
            assert len(PICTOGRAPH.findall(message["altText"])) <= 1, where
            for item in message.get("quickReply", {}).get("items", []):
                assert _utf16(item["action"]["label"]) <= 20, where
            for node in _walk(message["contents"]):
                label = node.get("action", {}).get("label") if isinstance(node.get("action"), dict) else None
                if label:
                    assert _utf16(label) <= 20, where


def test_cards_say_the_important_things(bot):
    client, line = bot

    def words(data, number=[0]):
        number[0] += 1
        return " ".join(_card_words(_send(client, line, 500 + number[0], data)[-1]))

    assert "ระบบไม่เข้าใจข้อความนี้" in words("ฟหกดเ")
    _send(client, line, 600, "ข้าว 50")
    _send(client, line, 601, "ข้าว 60")
    prompt = words("ลบข้อมูลทั้งหมด")
    assert "2 รายการ" in prompt and "ไม่สามารถกู้คืนได้" in prompt
    batch = words("ข้าว 50\nฟหกดเ")
    assert "บรรทัดที่ 2" in batch


def test_confirm_buttons_send_the_exact_words(bot):
    client, line = bot
    _send(client, line, 700, "ข้าว 50")
    for command in ("ลบล่าสุด", "ลบข้อมูลทั้งหมด"):
        message = _send(client, line, 701 + len(command), command)[-1]
        buttons = [n["action"] for n in _walk(message["contents"]) if n.get("type") == "button"]
        assert [(b["type"], b["text"]) for b in buttons] == [("message", "ยืนยัน"), ("message", "ยกเลิก")]
        assert [i["action"]["text"] for i in message["quickReply"]["items"]] == ["ยืนยัน", "ยกเลิก"]


def test_example_buttons_only_fill_in_the_keyboard(bot):
    client, line = bot
    message = _send(client, line, 800, "ฟหกดเ")[-1]
    buttons = [n["action"] for n in _walk(message["contents"]) if n.get("type") == "button"]
    example = next(b for b in buttons if b["type"] == "postback")
    assert example["inputOption"] == "openKeyboard" and example["fillInText"] == "ข้าว 50"
    assert example["data"] == "richmenu=compose"
    assert any(b.get("text") == "ช่วยเหลือ" for b in buttons)


def test_retry_reply_is_a_card():
    reply = app_module._retry_reply()
    message, = reply.to_messages()
    assert message["type"] == "flex" and message["altText"] == app_module.PENDING_ACTION_RETRY_REPLY


def test_help_topic_cards_keep_their_chips_and_the_privacy_pose(bot):
    client, line = bot
    message = _send(client, line, 900, "a=help&t=privacy")[-1]
    assert message["altText"] == HELP_TOPIC_ALT["privacy"]
    assert len(message["quickReply"]["items"]) == 5
    assert "pig-privacy" in json.dumps(message["contents"])
    assert len([t for t in _card_words(message) if t not in {"นโยบายข้อมูลส่วนตัว"}]) <= 3


# --- static checks -----------------------------------------------------------------------------


def _functions(path: str):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    return [node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]


def test_no_reply_function_in_app_returns_plain_text():
    """A ``return`` of a string literal, an f-string or a ``format_*`` call would be a text message."""

    offenders = []
    for function in _functions("app.py"):
        if function.name.startswith("_") and function.name not in {"_deleted_reply", "_edit_receipt_reply"} \
                and not function.name.endswith("_reply") and function.name not in {"_pending_prompt"}:
            continue
        if function.name not in {"handle_text_message", "handle_postback", "_deleted_reply", "_pending_prompt",
                                 "_edit_receipt_reply", "_delete_receipt_reply", "_unresolved_reply",
                                 "_account_prompt", "_savings_reply", "_no_savings_goal_reply",
                                 "_retry_reply", "_unknown_reply", "_ai_proposal_reply", "_dashboard_reply",
                                 "_edited_reply", "_ai_notice", "_ai_consent_reply"}:
            continue
        for node in ast.walk(function):
            if not isinstance(node, ast.Return) or node.value is None:
                continue
            value = node.value
            bare_text = isinstance(value, (ast.Constant, ast.JoinedStr)) and not (
                isinstance(value, ast.Constant) and value.value is None)
            format_call = isinstance(value, ast.Call) and isinstance(value.func, ast.Name) \
                and value.func.id.startswith("format_")
            constant = isinstance(value, ast.Name) and value.id.isupper() and value.id.endswith("_REPLY")
            if bare_text or format_call or constant:
                offenders.append(f"{function.name}:{node.lineno}")
    assert offenders == []


@pytest.mark.parametrize("path", ["app.py", "replies.py"])
def test_every_reply_built_by_hand_carries_a_card(path):
    allowed = {"as_reply", "to_messages"}
    offenders = []
    for function in _functions(path):
        if function.name in allowed:
            continue
        for node in ast.walk(function):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "Reply":
                if not any(keyword.arg == "flex" for keyword in node.keywords):
                    offenders.append(f"{function.name}:{node.lineno}")
    assert offenders == []


def test_every_format_function_is_used_by_the_bot_and_returns_text_for_the_alt():
    """Each ``format_*`` is now a card's altText (or a helper of one); none may sit unused."""

    names = sorted(name for name in dir(messages) if name.startswith("format_") and callable(getattr(messages, name)))
    source = "\n".join((ROOT / name).read_text(encoding="utf-8")
                       for name in ("app.py", "replies.py", "flex.py", "dashboard.py", "insights.py"))
    unused = [name for name in names if not re.search(rf"\b{name}\b", source)]
    # An alias, and the reference code that only messages.py itself puts on two cards.
    assert [name for name in unused if name not in {"format_savings_progress", "format_problem_report_reference"}] == []


def test_unknown_heading_never_reaches_a_card_body():
    card = messages.card_unknown()
    assert UNKNOWN_HEADING not in " ".join((card.title, *card.lines))
    for reason in messages.FRIENDLY_REASONS:
        card = messages.card_unknown(reason)
        assert not PICTOGRAPH.search(" ".join((card.title, *card.lines))), reason


# --- the new builders --------------------------------------------------------------------------


def _rows(count):
    return [{"type": "income" if day % 2 else "expense", "amount": day * 10, "category": "อาหาร",
             "note": f"รายการ {day}", "date": __import__("datetime").date(2026, 11, day)}
            for day in range(1, count + 1)]


def test_recent_card_shows_at_most_ten_rows_without_a_pig():
    from dashboard import INCOME_INK, EXPENSE_INK, recent_card

    card = recent_card(_rows(12), "123-abc", {})
    labels = [n["text"] for n in _walk(card) if str(n.get("text", "")).startswith("รายการ ")]
    assert labels == [f"รายการ {day}" for day in range(1, 11)]
    assert "pig-" not in json.dumps(card)
    colors = {n["text"]: n["color"] for n in _walk(card) if str(n.get("text", "")).startswith(("+฿", "-฿"))}
    assert set(colors.values()) == {INCOME_INK, EXPENSE_INK}


def test_savings_card_bar_matches_the_amounts_and_never_passes_a_full_bar():
    from decimal import Decimal
    from flex import savings_card

    def fills(saved, target):
        card = savings_card("เป้าหมายการออม", "ซื้อหนังสือ", saved=Decimal(saved), target=Decimal(target))
        bar = next(n for n in _walk(card["body"]) if n.get("height") == "8px")
        return [part["flex"] for part in bar["contents"]], card

    assert fills(0, 1500)[0] == [100]
    assert fills(750, 1500)[0] == [50, 50]
    assert fills(3000, 1500)[0] == [100]
    texts = " ".join(n["text"] for n in _walk(fills(1500, 1500)[1]) if "text" in n)
    assert "ออมถึงเป้าหมายแล้ว" in texts and "100%" in texts


def test_deleted_card_without_undo_has_no_button():
    from flex import MonthTotal, deleted_card

    card = deleted_card({"id": 1, "type": "expense", "amount": 50, "category": "อาหาร"}, MonthTotal(5000, 5000),
                        action_id=None, image_url=None)
    assert "footer" not in card and "a=undo" not in json.dumps(card)


def test_reaching_the_goal_celebrates(bot):
    client, line = bot
    _send(client, line, 1000, "ตั้งเป้า 100 ทดสอบ")
    reached = _send(client, line, 1001, "ออม 100")[-1]
    assert "pig-celebrate" in json.dumps(reached["contents"])
    assert "ถึงเป้าหมายแล้ว" in _card_words(reached)
    partial = _send(client, line, 1002, "ตั้งเป้า 1000 ทดสอบ")[-1]
    assert "pig-savings" in json.dumps(partial["contents"])


def test_old_cached_text_rows_still_replay(bot):
    """A row stored before cards existed replays as the plain text it was saved as."""

    client, line = bot
    from database import session_scope
    from repository import mark_webhook_processed, set_webhook_response

    with session_scope() as session:
        assert mark_webhook_processed("p4-old", session=session)
        set_webhook_response("p4-old", "ข้อความเก่า", messages_json=None, session=session)
    event = _event("message", "old", message={"type": "text", "id": "m", "text": "ข้าว 50"})
    event["webhookEventId"] = "p4-old"
    assert _post(client, event).status_code == 200
    old, = line.messages[-1]
    assert (old["type"], old["text"]) == ("text", "ข้อความเก่า") and len(old["quickReply"]["items"]) == 5
