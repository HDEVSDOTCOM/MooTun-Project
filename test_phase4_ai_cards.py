from datetime import date, time
from decimal import Decimal
import json
from urllib.parse import parse_qs, urlsplit

import pytest

from ai_parser import category_lists, validate_result
from flex import ai_consent_card, ai_proposal_card
from messages import AI_CONSENT, AI_FREE_TIER_FOOTNOTE, AI_PROPOSAL_TITLE
from postback import AiCancel, AiConsent, AiSave, parse_postback
from replies import Reply
from webapp_edit import MAX_DESCRIPTION

EXPENSE_CATEGORIES = category_lists()["expense"]
INCOME_CATEGORIES = category_lists()["income"]
ACTION_ID = "0123456789abcdef0123456789abcdef"
USER_ID = "U0123456789abcdef0123456789abcdef"
LIFF_ID = "1234567890-example"
ICONS = {name: f"https://example.test/media/icon-{name}.1234abcd.png" for name in ("help", "bulb")}
MAX_AMOUNT = "999999999.99"


POSE = "https://example.test/media/pig-ai.1234abcd.png"


def _actions(card):
    return [button["action"] for button in card["footer"]["contents"]]


def _plain_lines(card):
    return [node["text"] for node in card["body"]["contents"]]


def _assert_line_budget(card, title):
    message, = Reply(title, flex=card).to_messages()
    # LINE allows 30 KB per Flex bubble. Use compact UTF-8, including the envelope.
    wire = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    assert len(wire) < 30_000
    assert USER_ID.encode() not in wire
    for action in _actions(card):
        if action["type"] == "postback":
            assert len(action["data"].encode("utf-16-le")) // 2 <= 300
        else:
            assert len(action["uri"]) <= 1_000


def _proposal(kind, categories, description, clock):
    proposal = validate_result({
        "status": "ok", "transaction_type": kind, "amount": MAX_AMOUNT,
        "category": max(categories, key=len), "description": description,
        "occurred_on": "2026-11-01", "occurred_time": clock,
    }, now=date(2026, 11, 1))
    assert proposal is not None and proposal.amount == Decimal(MAX_AMOUNT)
    return proposal


def test_consent_discloses_data_provider_and_control_before_opt_in():
    card = ai_consent_card(icons=ICONS, liff_id=LIFF_ID, pose_url=POSE, footnote=AI_FREE_TIER_FOOTNOTE)
    _assert_line_budget(card, AI_CONSENT.title)
    first, second, footnote, link = card["body"]["contents"]
    for word in ("ข้อความที่อ่านไม่ได้", "วันที่", "ชื่อหมวดหมู่กับบัญชี", "บริการ AI ภายนอก"):
        assert word in first["text"]
    for word in ("ไม่ส่ง LINE ID", "ไม่บันทึกจนกว่า"):
        assert word in second["text"]
    for word in ("ไม่มีค่าใช้จ่าย", "พัฒนา", "บุคคลเปิดอ่าน", "ข้อมูลลับ", "18 ปีขึ้นไป"):
        assert word in footnote["text"]
    assert link["action"]["uri"] == f"https://liff.line.me/{LIFF_ID}/settings?section=ai"
    title_box, pig = card["header"]["contents"]
    assert pig["url"] == POSE
    assert title_box["contents"][0]["contents"][0]["url"] == ICONS["help"]
    assert [(a["label"], a["data"], parse_postback(a["data"])) for a in _actions(card)] == [
        ("เปิดใช้งาน", "a=aic&v=1", AiConsent(True)),
        ("ไม่ใช้งาน", "a=aic&v=0", AiConsent(False)),
    ]


def test_consent_without_liff_or_free_tier_has_only_the_two_lines():
    card = ai_consent_card()
    assert [node["text"] for node in card["body"]["contents"]] == list(AI_CONSENT.lines)


@pytest.mark.parametrize(("kind", "categories", "thai_kind"), [
    ("expense", EXPENSE_CATEGORIES, "รายจ่าย"),
    ("income", INCOME_CATEGORIES, "รายรับ"),
])
def test_proposal_shows_full_values_and_uses_only_an_opaque_handle_in_edit_uri(kind, categories, thai_kind):
    description = ("กิ" * MAX_DESCRIPTION)[:MAX_DESCRIPTION]
    proposal = _proposal(kind, categories, description, "00:00")
    card = ai_proposal_card(proposal, action_id=ACTION_ID, liff_id=LIFF_ID, icons=ICONS, pose_url=POSE)
    _assert_line_budget(card, AI_PROPOSAL_TITLE)
    assert proposal.occurred_time == time(0)
    assert _plain_lines(card) == [
        f"{thai_kind} 999,999,999.99 บาท", f"หมวดหมู่: {proposal.category}",
        f"รายการ: {description}", "วันที่: 1 พ.ย. 2569 00:00", "ยังไม่ได้บันทึก ข้อเสนอนี้ใช้ได้ภายใน 10 นาที",
    ]
    title_box, pig = card["header"]["contents"]
    assert pig["url"] == POSE
    title = title_box["contents"][0]["contents"]
    assert title[0]["url"] == ICONS["bulb"]
    assert title[1]["text"] == AI_PROPOSAL_TITLE
    save, edit, cancel = _actions(card)
    assert [a["label"] for a in (save, edit, cancel)] == ["บันทึก", "แก้ไข", "ยกเลิก"]
    assert parse_postback(save["data"]) == AiSave(ACTION_ID)
    assert parse_postback(cancel["data"]) == AiCancel(ACTION_ID)
    assert edit["type"] == "uri"
    uri = urlsplit(edit["uri"])
    assert (uri.scheme, uri.netloc, uri.path, uri.fragment) == (
        "https", "liff.line.me", f"/{LIFF_ID}/transactions", "",
    )
    assert parse_qs(uri.query) == {"ai": [ACTION_ID]}


def test_missing_time_and_liff_do_not_show_a_guess_or_a_dead_edit_button():
    proposal = _proposal("expense", EXPENSE_CATEGORIES, None, None)
    card = ai_proposal_card(proposal, action_id=ACTION_ID, liff_id=None)
    title_box, = card["header"]["contents"]
    assert title_box["contents"][0]["type"] == "text"
    assert "วันที่: 1 พ.ย. 2569" in _plain_lines(card)
    assert "รายการ: ไม่ระบุ" in _plain_lines(card)
    assert [a["label"] for a in _actions(card)] == ["บันทึก", "ยกเลิก"]
