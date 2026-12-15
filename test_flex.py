from __future__ import annotations

import json
import re
from datetime import date, datetime, time, timezone
from decimal import Decimal

import pytest

import flex
import media
from flex import MonthTotal, compose_card, deleted_card, transaction_card
from messages import COMPOSE_PROMPT_LINES, HELP_TOPIC_TEXT, HELP_TOPIC_TITLES
from parser import IncompleteCommand, TransactionCommand, UnresolvedCommand, parse_command
from postback import COMPOSE_KEYBOARD_DATA, HELP_TOPICS, parse_postback

EXPENSE = {"id": 7, "type": "expense", "amount": Decimal("50"), "category": "อาหาร", "note": "ข้าวมันไก่",
           "date": date(2026, 11, 1), "occurred_time": time(22, 42)}
INCOME = {"id": 8, "type": "income", "amount": Decimal("20000"), "category": "เงินเดือน", "note": "เงินเดือน",
          "date": date(2026, 11, 1)}
TOTAL = MonthTotal(125000, 312500)


def _walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk(item)


def _texts(card) -> list[str]:
    return [node["text"] for node in _walk(card) if node.get("type") == "text"]


def _actions(card) -> list[dict]:
    return [node["action"] for node in _walk(card) if isinstance(node.get("action"), dict)]


def _node_with_text(card, text):
    return next(node for node in _walk(card) if node.get("type") == "text" and node.get("text") == text)


def _button(card, data_or_uri):
    return next(node for node in _walk(card) if isinstance(node.get("action"), dict)
                and data_or_uri in (node["action"].get("data"), node["action"].get("uri")))


def _line_length(text: str) -> int:
    """LINE counts UTF-16 code units, so an emoji counts as two."""
    return len(text.encode("utf-16-le")) // 2


def test_record_card_matches_ref_order():
    card = transaction_card("record", EXPENSE, TOTAL, liff_id="LIFF", image_url=None)
    texts = _texts(card)
    assert card["type"] == "bubble"
    assert texts == [
        "บันทึกสำเร็จ", "กรุณาตรวจสอบรายการที่บันทึก",
        "รายจ่าย", "- อาหาร",
        "1 พ.ย. 2569 22:42",
        "ข้าวมันไก่", "-฿50", "✎", "✕",
        "อาหาร", "฿1,250",
    ]
    pill = next(node for node in _walk(card) if node.get("type") == "box"
                and any(c.get("text") == "รายจ่าย" for c in node.get("contents", [])))
    assert pill["backgroundColor"] == "#D81B72"
    assert _node_with_text(card, "-฿50")["color"] == "#D81B72"
    assert "decoration" not in _node_with_text(card, "-฿50")
    assert not any("· อาหาร" in text or "% ของ" in text or "รอบงบ" in text or "เดือนนี้" in text for text in texts)


def test_row_buttons_are_grey_squares_pencil_then_red_cross():
    card = transaction_card("record", EXPENSE, TOTAL, liff_id="LIFF", image_url=None)
    edit = _button(card, f"https://liff.line.me/LIFF/transactions?edit={EXPENSE['id']}")
    delete = _button(card, "a=del&t=7")
    for box, glyph in ((edit, "✎"), (delete, "✕")):
        assert box["backgroundColor"] == flex.BUTTON_BG
        assert box["width"] == box["height"]
        assert box["contents"][0]["text"] == glyph
    assert delete["contents"][0]["color"] == flex.DANGER
    row = next(node for node in _walk(card) if node.get("type") == "box" and delete in node.get("contents", []))
    assert row["contents"].index(edit) + 1 == row["contents"].index(delete)
    assert "🗑️" not in json.dumps(card, ensure_ascii=False)


def test_bottom_block_has_rule_category_total_and_full_bar():
    card = transaction_card("record", EXPENSE, TOTAL, liff_id=None, image_url=None)
    body = card["body"]["contents"]
    separator = next(node for node in body if node.get("type") == "separator")
    block = body[body.index(separator) + 1]
    assert block["layout"] == "horizontal"
    name, right = block["contents"]
    assert name["text"] == "อาหาร"
    amount, bar = right["contents"]
    assert amount["text"] == "฿1,250" and amount["color"] == "#D81B72"
    assert bar["backgroundColor"] == "#D81B72" and "width" not in bar


def test_income_card_is_green_and_signed_plus():
    card = transaction_card("record", INCOME, MonthTotal(2000000, 2000000), liff_id=None, image_url=None)
    texts = _texts(card)
    assert "+฿20,000" in texts and "฿20,000" in texts and "- เงินเดือน" in texts
    assert _node_with_text(card, "+฿20,000")["color"] == "#1F9E74"


def test_edit_and_restore_titles():
    edit = _texts(transaction_card("edit", EXPENSE, TOTAL, liff_id=None, image_url=None))
    assert edit[:2] == ["แก้ไขสำเร็จ", "กรุณาตรวจสอบรายการอีกครั้ง"]
    restore = _texts(transaction_card("restore", EXPENSE, TOTAL, liff_id=None, image_url=None))
    assert restore[0] == "กู้คืนสำเร็จ" and restore[1] == "นำรายการกลับมาเรียบร้อยแล้ว"
    with pytest.raises(ValueError):
        transaction_card("other", EXPENSE, TOTAL, liff_id=None, image_url=None)


def test_edit_card_keeps_struck_old_values_line():
    before = {**EXPENSE, "amount": Decimal("40")}
    card = transaction_card("edit", EXPENSE, TOTAL, liff_id=None, image_url=None, before=before)
    old = next(node for node in _walk(card) if node.get("type") == "text" and node["text"].startswith("เดิม "))
    struck = [span["text"] for span in old["contents"] if span.get("decoration") == "line-through"]
    assert struck == ["-฿40"]


@pytest.mark.parametrize(("occurred_time", "expected"), [
    (None, "1 พ.ย. 2569"),
    (time(22, 42), "1 พ.ย. 2569 22:42"),
    (time(0, 5), "1 พ.ย. 2569 00:05"),
    (time(0), "1 พ.ย. 2569 00:00"),
])
def test_card_date_line_uses_only_explicit_time(occurred_time, expected):
    tx = {**EXPENSE, "occurred_time": occurred_time,
          "created_at": datetime(2026, 11, 1, 15, 42, tzinfo=timezone.utc)}
    for card in (transaction_card("record", tx, TOTAL, liff_id=None, image_url=None),
                 deleted_card(tx, TOTAL, action_id="0" * 32, image_url=None)):
        assert expected in _texts(card)


def test_card_without_occurred_time_key_shows_date_alone():
    tx = {key: value for key, value in EXPENSE.items() if key != "occurred_time"}
    for card in (transaction_card("record", tx, TOTAL, liff_id=None, image_url=None),
                 deleted_card(tx, TOTAL, action_id="0" * 32, image_url=None)):
        assert "1 พ.ย. 2569" in _texts(card)


def test_note_fallback_uses_category():
    card = transaction_card("record", {**EXPENSE, "note": "ไม่ระบุรายการ"}, TOTAL, liff_id=None, image_url=None)
    assert "ไม่ระบุรายการ" not in _texts(card)
    assert _texts(card).count("อาหาร") >= 1


def test_no_liff_id_omits_edit_button():
    card = transaction_card("record", EXPENSE, TOTAL, liff_id=None, image_url=None)
    assert not any(a.get("type") == "uri" for a in _actions(card))
    assert "✎" not in _texts(card) and "✕" in _texts(card)


def test_image_only_when_url_given():
    without = transaction_card("record", EXPENSE, TOTAL, liff_id=None, image_url=None)
    assert not any(node.get("type") == "image" for node in _walk(without))
    url = "https://x.example/media/pig-record.0123abcd.png"
    with_image = transaction_card("record", EXPENSE, TOTAL, liff_id=None, image_url=url)
    assert any(node.get("type") == "image" and node.get("url") == url for node in _walk(with_image))


def test_deleted_card_matches_ref_and_keeps_small_undo():
    action_id = "0123456789abcdef0123456789abcdef"
    card = deleted_card(EXPENSE, MonthTotal(0, 0), action_id=action_id, image_url=None)
    texts = _texts(card)
    assert texts[:2] == ["ลบสำเร็จ", "รายการถูกลบเรียบร้อยแล้ว"]
    assert "decoration" not in _node_with_text(card, "-฿50")
    assert "✎" not in texts and "✕" not in texts
    assert "a=del" not in json.dumps(card) and "uri" not in json.dumps(card)
    assert "฿0" in texts
    datas = [a.get("data") for a in _actions(card)]
    assert datas == [f"a=undo&id={action_id}"]
    undo = _button(card, f"a=undo&id={action_id}")
    assert undo["contents"][0]["size"] == "xs"
    assert card["footer"]["contents"][0] == {"type": "filler"}


@pytest.mark.parametrize(("total", "percent"), [
    (MonthTotal(0, 0), 0), (MonthTotal(1, 3), 33), (MonthTotal(1, 8), 13), (MonthTotal(1, 200), 1),
])
def test_month_total_percent(total, percent):
    assert total.percent == percent


def test_long_text_card_limits():
    tx = {**EXPENSE, "note": "ก" * 500, "category": "ข" * 100}
    for card in (transaction_card("record", tx, TOTAL, liff_id="LIFF", image_url="https://x/m.png"),
                 deleted_card(tx, TOTAL, action_id="0" * 32, image_url="https://x/m.png"),
                 compose_card()):
        assert len(json.dumps(card, ensure_ascii=False).encode()) <= 10_240


def test_compose_card_matches_ref():
    card = compose_card()
    assert card["type"] == "bubble" and "header" not in card
    # The pig emoji stays in the altText; a card carries no emoji (cards plan, phase 4).
    assert _texts(card)[:len(COMPOSE_PROMPT_LINES)] == [COMPOSE_PROMPT_LINES[0].removeprefix("🐷 "),
                                                         *COMPOSE_PROMPT_LINES[1:]]
    assert "กรุณาพิมพ์" in COMPOSE_PROMPT_LINES[0] and "ครับ" not in "".join(COMPOSE_PROMPT_LINES)
    (button,) = card["footer"]["contents"]
    assert button["type"] == "button" and button["style"] == "primary" and button["color"] == flex.BRAND
    action = button["action"]
    assert action == {"type": "postback", "label": "เริ่มบันทึก", "data": COMPOSE_KEYBOARD_DATA,
                      "inputOption": "openKeyboard"}
    # The keyboard button must never produce a second reply.
    assert parse_postback(action["data"]) is None


def test_compose_examples_are_real_transactions():
    for line in COMPOSE_PROMPT_LINES[1:-1]:
        assert line.startswith("- ")
        assert isinstance(parse_command(line[2:]), TransactionCommand), line


def test_quick_replies():
    help_items = flex.help_quick_reply()
    assert [item["action"]["data"] for item in help_items] == [f"a=help&t={t}" for t in HELP_TOPICS]
    assert [item["action"]["label"] for item in help_items] == [
        "บันทึกรายจ่าย", "บันทึกรายรับ", "หมวดและงบ", "นโยบายข้อมูลส่วนตัว", "ปัญหาอื่นๆ"]
    assert all(item["type"] == "action" and "imageUrl" not in item for item in help_items)
    assert [i["action"]["text"] for i in flex.direction_quick_reply()] == ["รายจ่าย", "รายรับ"]
    assert [i["action"]["text"] for i in flex.confirm_quick_reply()] == ["ยืนยัน", "ยกเลิก"]
    assert all(i["action"]["type"] == "message" for i in flex.confirm_quick_reply())


def test_help_chips_use_the_refs_words_each_with_its_icon():
    icons = {name: f"https://x.example/media/icon-{name}.0123abcd.png" for name in media.ICONS}
    items = {item["action"]["data"]: item for item in flex.help_quick_reply(icons)}
    assert [item["imageUrl"].split("icon-")[1].split(".")[0] for item in items.values()] == [
        "expense", "income", "chart", "lock", "help"]
    # Each chip is its answer's "[title]" minus the emoji the icon replaces.
    for topic in HELP_TOPICS:
        label = items[f"a=help&t={topic}"]["action"]["label"]
        assert HELP_TOPIC_TITLES[topic].endswith(label), topic


def test_cards_draw_svg_icons_instead_of_emoji():
    icons = {name: f"https://x.example/media/icon-{name}.0123abcd.png" for name in media.ICONS}
    record = transaction_card("record", EXPENSE, TOTAL, liff_id="LIFF", image_url=None, icons=icons)
    deleted = deleted_card(EXPENSE, TOTAL, action_id="0" * 32, image_url=None, icons=icons)
    for card, names in ((record, ["done", "btn-edit", "btn-delete"]), (deleted, ["delete", "btn-undo"])):
        urls = [node["url"] for node in _walk(card) if node.get("type") in ("icon", "image")]
        assert urls == [icons[name] for name in names]
        assert not {"✎", "✕"} & set(_texts(card))
        for box in (node for node in _walk(card) if node.get("type") == "box"):
            # LINE rejects an icon component outside a baseline box.
            if any(child.get("type") == "icon" for child in box["contents"]):
                assert box["layout"] == "baseline"
    assert _texts(record)[0] == "บันทึกสำเร็จ" and "กู้คืน" in _texts(deleted)


def test_every_icon_has_its_svg_source_and_committed_png():
    for name in media.ICONS:
        assert (media.MEDIA_DIR.parent / "icons" / f"{name}.svg").is_file(), name
        assert len(list(media.MEDIA_DIR.glob(f"icon-{name}.*.png"))) == 1, name


def test_every_quick_reply_label_fits_line_limit():
    items = (*flex.help_quick_reply({"lock": "https://x/i.png"}), *flex.direction_quick_reply(), *flex.confirm_quick_reply())
    for item in items:
        label = item["action"]["label"]
        assert 0 < _line_length(label) <= 20, label
        assert len(label) <= 20, label
    # The answer's "[title]" keeps its emoji in plain text; as a chip label it would not fit.
    assert _line_length(HELP_TOPIC_TITLES["privacy"]) == 22


def test_help_topics_follow_ref():
    assert HELP_TOPICS == ("expense", "income", "categories", "privacy", "other")
    assert list(HELP_TOPIC_TITLES) == list(HELP_TOPICS)
    for topic, text in HELP_TOPIC_TEXT.items():
        assert text.startswith(f"[{HELP_TOPIC_TITLES[topic]}]\n\n🐷 "), topic
        assert not re.search(r"ค่ะ|คะ(?!แนน)|ป้า|ลูก", text), topic  # the pig's voice, not the ref's
    assert HELP_TOPIC_TEXT["privacy"].startswith("[🔒 นโยบายข้อมูลส่วนตัว]")
    assert "ยังไม่เปิด" in HELP_TOPIC_TEXT["categories"]  # honest: no budgets yet


def test_media_url(tmp_path, monkeypatch):
    (tmp_path / "pig-record.0123abcd.png").write_bytes(b"\x89PNG")
    monkeypatch.setattr(media, "MEDIA_DIR", tmp_path)
    assert media.media_url("record", "https://x") == "https://x/media/pig-record.0123abcd.png"
    assert media.media_url("restore", "https://x") == "https://x/media/pig-record.0123abcd.png"
    assert media.media_url("delete", "https://x") is None
    assert media.media_url("record", None) is None
    assert media.MEDIA_NAME.fullmatch("pig-edit.89abcdef.png")
    assert not media.MEDIA_NAME.fullmatch("pig-edit.png")


EVENT_POSES = ("wave", "ready", "ai", "confused", "ask", "warn", "oops", "summary", "savings",
               "celebrate", "help", "privacy")


@pytest.mark.parametrize("pose", EVENT_POSES)
def test_event_pose_has_one_committed_png_and_a_fallback(pose, tmp_path, monkeypatch):
    (path,) = sorted(media.MEDIA_DIR.glob(f"pig-{pose}.*.png"))
    data = path.read_bytes()
    assert media.MEDIA_NAME.fullmatch(path.name)
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) <= 200_000
    assert int.from_bytes(data[16:20], "big") == int.from_bytes(data[20:24], "big") == 512
    assert media.media_url(pose, "https://x") == f"https://x/media/{path.name}"
    # Without its own file the pose borrows one of the original four.
    for base in ("record", "edit", "delete"):
        (tmp_path / f"pig-{base}.0123abcd.png").write_bytes(b"\x89PNG")
    monkeypatch.setattr(media, "MEDIA_DIR", tmp_path)
    assert media.media_url(pose, "https://x").startswith("https://x/media/pig-")


def test_icon_url(tmp_path, monkeypatch):
    monkeypatch.setattr(media, "MEDIA_DIR", tmp_path)
    assert media.icon_url("lock", "https://x") is None
    (tmp_path / "icon-lock.0123abcd.png").write_bytes(b"\x89PNG")
    (tmp_path / "icon-lock.png").write_bytes(b"\x89PNG")
    assert media.icon_url("lock", "https://x/") == "https://x/media/icon-lock.0123abcd.png"
    assert media.icon_url("lock", None) is None
    assert media.icon_url("key", "https://x") is None
    assert media.media_url("lock", "https://x") is None
    assert media.MEDIA_NAME.fullmatch("icon-lock.0123abcd.png")
    assert not media.MEDIA_NAME.fullmatch("icon-key.0123abcd.png")


def test_committed_lock_icon_is_a_small_square_png():
    (path,) = sorted(media.MEDIA_DIR.glob("icon-lock.*.png"))
    data = path.read_bytes()
    assert media.MEDIA_NAME.fullmatch(path.name)
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) < 1_000_000
    width, height = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    assert width == height


def test_help_topic_examples_parse():
    assert set(HELP_TOPIC_TEXT) == set(HELP_TOPICS)
    for text in HELP_TOPIC_TEXT.values():
        for command in re.findall(r'"([^"]+)"', text):
            result = parse_command(command)
            assert not isinstance(result, (UnresolvedCommand, IncompleteCommand)), command
