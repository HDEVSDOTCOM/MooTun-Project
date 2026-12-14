"""The short event card (flex.notice_card) and its Reply helper."""

import json
import re

import pytest

from flex import BRAND, BUTTON_BG, DANGER, HEADER_BG, MUTED, NOTICE_ICONS, notice_button, notice_card
from media import ICONS, MEDIA_DIR
from messages import (
    AI_CANCELLED,
    AI_CONSENT_DECLINED,
    AI_CONSENT_GRANTED,
    AI_EXPIRED,
    AI_LIMIT_NOTICE,
)
from replies import Reply, ai_consent_reply, ai_notice_reply, notice_reply

BASE = "https://mootun.example"
# Emoji and pictographs (Extended_Pictographic, by block: Python's re has no \p classes).
PICTOGRAPH = re.compile(
    "[©®‼⁉™ℹ↔-↪⌀-⏿Ⓜ▪-◾"
    "☀-➿⤴⤵⬀-⯿〰〽㊗㊙\U0001f000-\U0001faff]"
)


def walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


@pytest.mark.parametrize("kind", ["success", "info", "ask", "warn", "oops"])
def test_each_kind_has_its_header_icon_pig_and_text(kind):
    reply = notice_reply(kind, "หัวการ์ด", ["บรรทัดหนึ่ง", "บรรทัดสอง"], pose="ai", base_url=BASE,
                         buttons=(notice_button("ตกลง", data="a=compose"),), footnote="ตัวเล็ก")
    card = reply.flex
    header = card["header"]
    assert (header["backgroundColor"], header["paddingBottom"]) == (HEADER_BG, "0px")
    title_box, pig = header["contents"]
    assert (pig["size"], pig["gravity"]) == ("80px", "bottom")
    assert f"{BASE}/media/pig-ai." in pig["url"]
    icon, title = title_box["contents"][0]["contents"]
    assert f"{BASE}/media/icon-{NOTICE_ICONS[kind]}." in icon["url"]
    assert (title["text"], title["wrap"], title["flex"]) == ("หัวการ์ด", True, 1)
    one, two, small = card["body"]["contents"]
    assert [one["text"], two["text"]] == ["บรรทัดหนึ่ง", "บรรทัดสอง"]
    assert (small["text"], small["color"], small["size"]) == ("ตัวเล็ก", MUTED, "xs")
    assert reply.text == "หัวการ์ด\nบรรทัดหนึ่ง\nบรรทัดสอง\nตัวเล็ก"
    assert not PICTOGRAPH.search(json.dumps(card, ensure_ascii=False))


def test_without_a_base_url_the_card_is_complete_but_has_no_pictures():
    reply = notice_reply("ask", "ถามหน่อย", ["ข้าว 50"], pose="ask", base_url=None,
                         buttons=(notice_button("ใช่", text="ใช่"),))
    card = reply.flex
    assert not [node for node in walk(card) if node.get("type") in {"image", "icon"}]
    assert card["header"]["paddingBottom"] == "16px"
    title_box, = card["header"]["contents"]
    assert title_box["contents"][0]["text"] == "ถามหน่อย"
    assert card["footer"]["contents"][0]["action"] == {"type": "message", "label": "ใช่", "text": "ใช่"}


def test_button_styles_and_actions():
    primary = notice_button("บันทึก", data="a=compose")
    secondary = notice_button("อ่าน", uri="https://liff.line.me/1-a/settings", style="secondary")
    danger = notice_button("ลบ", text="ยืนยัน", style="danger")
    assert [(b["style"], b["color"]) for b in (primary, secondary, danger)] == [
        ("primary", BRAND), ("secondary", BUTTON_BG), ("primary", DANGER)]
    assert [b["action"]["type"] for b in (primary, secondary, danger)] == ["postback", "uri", "message"]


def test_link_is_a_tappable_line_and_no_buttons_means_no_footer():
    card = notice_card("info", "หัว", ["บรรทัด"], link=("อ่านรายละเอียด", "https://liff.line.me/1-a/settings"))
    link = card["body"]["contents"][-1]
    assert link["action"] == {"type": "uri", "label": "อ่านรายละเอียด", "uri": "https://liff.line.me/1-a/settings"}
    assert "footer" not in card


@pytest.mark.parametrize("args", [
    {"kind": "danger", "lines": ["ก"]},
    {"kind": "info", "lines": []},
    {"kind": "info", "lines": ["ก", "ข", "ค"]},
    {"kind": "info", "lines": ["ก"], "buttons": [notice_button(str(i), data="a=compose") for i in range(3)]},
])
def test_limits_are_enforced(args):
    kind, lines = args.pop("kind"), args.pop("lines")
    with pytest.raises(ValueError):
        notice_card(kind, "หัว", lines, **args)


def test_every_notice_icon_is_rendered_to_media():
    for name in NOTICE_ICONS.values():
        assert name in ICONS
        assert list(MEDIA_DIR.glob(f"icon-{name}.*.png"))


AI_REPLIES = [ai_notice_reply(notice, base_url=BASE) for notice in (
    AI_CONSENT_GRANTED, AI_CONSENT_DECLINED, AI_CANCELLED, AI_EXPIRED, AI_LIMIT_NOTICE)]
AI_REPLIES.append(ai_consent_reply(base_url=BASE, liff_id="1-a", free_tier=True))


@pytest.mark.parametrize("reply", AI_REPLIES, ids=lambda reply: reply.text.split()[0])
def test_every_ai_card_has_the_ai_pig_and_no_emoji(reply):
    title_box, pig = reply.flex["header"]["contents"]
    assert f"{BASE}/media/pig-ai." in pig["url"]
    assert len(reply.text) <= 400
    assert not PICTOGRAPH.search(json.dumps(reply.flex, ensure_ascii=False))


def test_a_second_message_follows_and_takes_the_chips():
    chip = {"type": "action", "action": {"type": "message", "label": "ก", "text": "ก"}}
    messages = Reply("หนึ่ง", quick_reply=(chip,), then=Reply("สอง")).to_messages()
    assert [m["text"] for m in messages] == ["หนึ่ง", "สอง"]
    assert "quickReply" not in messages[0] and messages[1]["quickReply"] == {"items": [chip]}
