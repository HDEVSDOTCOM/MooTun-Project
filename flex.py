"""LINE Flex Message builders for chat cards and quick replies (pure JSON, no I/O).

The record / edit / delete cards copy the ref bot's layout (see
plan/active/ref_gap_audit.md, section 1) in MooTun's brand. Visible amounts always
come from ``messages.format_amount``; integer satang only feeds the category total.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Final, Mapping

from messages import (
    COMPOSE_PROMPT_LINES,
    _clean,
    edit_changes,
    format_amount,
    format_card_datetime,
    signed_amount,
)
from postback import COMPOSE_KEYBOARD_DATA, HELP_TOPICS

BRAND: Final = "#D81B72"
INCOME: Final = "#1F9E74"
HEADER_BG: Final = "#FBF1E6"
MUTED: Final = "#8A6F7B"
INK: Final = "#2B1A22"
STRUCK: Final = "#B9A7AF"
BUTTON_BG: Final = "#ECECF1"
DANGER: Final = "#E5484D"

_HEADINGS: Final = {
    "record": ("จดสำเร็จ ✅", "อย่าลืมตรวจสอบรายการที่จดด้วยนะครับ"),
    "edit": ("แก้ไขสำเร็จ ✏️", "หมูตุ๋นแก้ให้แล้วครับ ตรวจสอบอีกทีนะครับ"),
    "restore": ("เอาคืนสำเร็จ ↩️", "หมูตุ๋นเอารายการกลับมาให้แล้วครับ"),
    "delete": ("ลบสำเร็จ ❌", "รายการถูกลบเรียบร้อยแล้วครับ"),
}
# Quick-reply labels use the ref's words. LINE allows 20 characters (UTF-16 units), and
# "🔒 นโยบายข้อมูลส่วนตัว" is 22, so that chip carries its lock as an ``imageUrl`` icon instead.
_HELP_LABELS: Final = {
    "expense": "💸 จดรายจ่าย",
    "income": "🤑 จดรายรับ",
    "categories": "📊 หมวดและงบ",
    "privacy": "นโยบายข้อมูลส่วนตัว",
    "other": "❓ ปัญหาอื่นๆ",
}


@dataclass(frozen=True)
class MonthTotal:
    category_satang: int
    type_total_satang: int

    @property
    def percent(self) -> int:
        if self.type_total_satang <= 0 or self.category_satang <= 0:
            return 0
        share = Decimal(self.category_satang) * 100 / Decimal(self.type_total_satang)
        return int(share.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def transaction_card(
    variant: str,
    tx: Mapping[str, object],
    total: MonthTotal,
    *,
    liff_id: str | None,
    image_url: str | None,
    before: Mapping[str, object] | None = None,
) -> dict:
    """Card for a recorded, edited or restored transaction.

    ``before`` (edit only) is what the edit replaced; changed old values are struck through,
    since LINE cannot change the card the user saw before.
    """

    if variant not in ("record", "edit", "restore"):
        raise ValueError(f"unknown card variant: {variant}")
    if before is not None and variant != "edit":
        raise ValueError("only the edit card shows replaced values")
    buttons = []
    if liff_id:
        buttons.append(_icon_button("✎", INK, {"type": "uri", "label": "แก้ไข",
                                               "uri": f"https://liff.line.me/{liff_id}/transactions?edit={int(tx['id'])}"}))
    buttons.append(_icon_button("✕", DANGER, {"type": "postback", "label": "ลบ", "data": f"a=del&t={int(tx['id'])}"}))
    return _bubble(variant, tx, total, image_url, buttons=buttons, replaced=edit_changes(before, tx))


def deleted_card(tx: Mapping[str, object], total: MonthTotal, *, action_id: str, image_url: str | None) -> dict:
    """The ref's "ลบสำเร็จ" card (no row buttons), plus MooTun's small undo button."""

    card = _bubble("delete", tx, total, image_url, buttons=[])
    card["footer"] = {
        "type": "box",
        "layout": "horizontal",
        "paddingTop": "none",
        "paddingBottom": "12px",
        "paddingStart": "16px",
        "paddingEnd": "16px",
        "contents": [
            {"type": "filler"},
            {"type": "box", "layout": "vertical", "flex": 0, "cornerRadius": "14px", "backgroundColor": BUTTON_BG,
             "paddingStart": "12px", "paddingEnd": "12px", "paddingTop": "4px", "paddingBottom": "4px",
             "action": {"type": "postback", "label": "เอาคืน", "data": f"a=undo&id={action_id}"},
             "contents": [{"type": "text", "text": "↩ เอาคืน", "size": "xs", "color": INK}]},
        ],
    }
    return card


def compose_card() -> dict:
    """The rich menu "จด" tile's answer: examples, then a full-width [จดเลย] that opens the keyboard.

    The button's data is ``richmenu=compose``, which the webhook claims without a reply.
    """

    lead, *examples, outro = COMPOSE_PROMPT_LINES
    lines = [lead, *examples, outro]
    return {
        "type": "bubble",
        "size": "mega",
        "body": {
            "type": "box",
            "layout": "vertical",
            "spacing": "md",
            "paddingAll": "20px",
            "contents": [{"type": "text", "text": line, "size": "md", "color": INK, "wrap": True} for line in lines],
        },
        "footer": {
            "type": "box",
            "layout": "vertical",
            "paddingTop": "none",
            "contents": [{
                "type": "button",
                "style": "primary",
                "color": BRAND,
                "action": {"type": "postback", "label": "จดเลย", "data": COMPOSE_KEYBOARD_DATA,
                           "inputOption": "openKeyboard"},
            }],
        },
    }


def help_quick_reply(lock_icon_url: str | None = None) -> tuple[dict, ...]:
    """The ref's 5 Help chips; ``lock_icon_url`` (HTTPS PNG) shows the privacy chip's 🔒."""

    items = []
    for topic in HELP_TOPICS:
        item: dict = {"type": "action",
                      "action": {"type": "postback", "label": _HELP_LABELS[topic], "data": f"a=help&t={topic}"}}
        if topic == "privacy" and lock_icon_url:
            item["imageUrl"] = lock_icon_url
        items.append(item)
    return tuple(items)


def direction_quick_reply() -> tuple[dict, ...]:
    return _message_items("รายจ่าย", "รายรับ")


def confirm_quick_reply() -> tuple[dict, ...]:
    return _message_items("ยืนยัน", "ยกเลิก")


def _message_items(*labels: str) -> tuple[dict, ...]:
    return tuple({"type": "action", "action": {"type": "message", "label": label, "text": label}} for label in labels)


def _replaced_line(changes: list[str]) -> list[dict]:
    """"เดิม" followed by each replaced value struck through."""

    if not changes:
        return []
    spans: list[dict] = [{"type": "span", "text": "เดิม ", "color": MUTED}]
    for index, value in enumerate(changes):
        if index:
            spans.append({"type": "span", "text": " · ", "color": MUTED})
        spans.append({"type": "span", "text": value, "color": STRUCK, "decoration": "line-through"})
    return [{"type": "text", "text": "เดิม " + " · ".join(changes), "contents": spans, "size": "xs",
             "wrap": True, "maxLines": 3, "margin": "sm"}]


def _bubble(variant, tx, total, image_url, *, buttons: list[dict], replaced: list[str] | None = None) -> dict:
    """Ref order: header, pill "- category", date and time, item row, rule, category total."""

    income = str(tx.get("type")) == "income"
    kind = "รายรับ" if income else "รายจ่าย"
    accent = INCOME if income else BRAND
    category = _clean(tx.get("category"), "ไม่ระบุหมวด")
    note = _clean(tx.get("note"), "")
    item = note if note and note != "ไม่ระบุรายการ" else category
    title, subtitle = _HEADINGS[variant]

    header_contents: list[dict] = [{
        "type": "box",
        "layout": "vertical",
        "flex": 1,
        "justifyContent": "center",
        "spacing": "sm",
        "contents": [
            {"type": "text", "text": title, "weight": "bold", "size": "xl", "color": INK},
            {"type": "text", "text": subtitle, "size": "xs", "color": INK, "wrap": True},
        ],
    }]
    if image_url:
        header_contents.append({"type": "image", "url": image_url, "size": "80px", "flex": 0, "aspectMode": "fit",
                                "gravity": "bottom"})

    body = [
        {
            "type": "box",
            "layout": "horizontal",
            "spacing": "sm",
            "alignItems": "center",
            "contents": [
                {"type": "box", "layout": "vertical", "flex": 0, "backgroundColor": accent, "cornerRadius": "12px",
                 "paddingStart": "8px", "paddingEnd": "8px", "paddingTop": "2px", "paddingBottom": "2px",
                 "contents": [{"type": "text", "text": kind, "size": "xxs", "color": "#FFFFFF"}]},
                {"type": "text", "text": f"- {category}", "size": "md", "weight": "bold", "color": INK, "flex": 1,
                 "wrap": True, "maxLines": 1},
            ],
        },
        {"type": "text", "text": format_card_datetime(tx.get("date"), tx.get("created_at")), "size": "xs",
         "color": INK, "margin": "lg"},
        {
            "type": "box",
            "layout": "horizontal",
            "spacing": "sm",
            "alignItems": "center",
            "contents": [
                {"type": "text", "text": item, "size": "md", "color": INK, "flex": 1, "wrap": True, "maxLines": 2},
                {"type": "text", "text": signed_amount(tx), "size": "md", "flex": 0, "align": "end", "color": accent},
                *buttons,
            ],
        },
        *_replaced_line(replaced or []),
        {"type": "separator", "margin": "lg", "color": INK},
        _category_block(category, total, accent),
    ]
    return {
        "type": "bubble",
        "size": "mega",
        "header": {"type": "box", "layout": "horizontal", "backgroundColor": HEADER_BG, "paddingAll": "16px",
                   # The pig sits on the header's bottom edge, as the ref's mascot does.
                   "paddingBottom": "0px" if image_url else "16px", "contents": header_contents},
        "body": {"type": "box", "layout": "vertical", "spacing": "xs", "paddingAll": "16px", "contents": body},
    }


def _category_block(category: str, total: MonthTotal, accent: str) -> dict:
    """Category name on the left; its month total above a bar on the right.

    In the ref the bar is spending against the category budget. MooTun has no budgets
    yet, so the bar is always full and the ref's "รอบงบ" line is left out.
    """

    amount = format_amount(Decimal(total.category_satang) / 100)
    return {
        "type": "box",
        "layout": "horizontal",
        "margin": "lg",
        "alignItems": "center",
        "contents": [
            {"type": "text", "text": category, "size": "md", "color": INK, "flex": 4, "wrap": True, "maxLines": 2},
            {"type": "box", "layout": "vertical", "flex": 5, "spacing": "xs", "contents": [
                {"type": "text", "text": f"฿{amount}", "size": "md", "color": accent},
                {"type": "box", "layout": "vertical", "height": "6px", "backgroundColor": accent,
                 "cornerRadius": "3px", "contents": [{"type": "filler"}]},
            ]},
        ],
    }


def _icon_button(glyph: str, color: str, action: dict) -> dict:
    """The ref's grey square with a pencil or a red ✕."""

    return {"type": "box", "layout": "vertical", "flex": 0, "width": "36px", "height": "36px",
            "cornerRadius": "8px", "backgroundColor": BUTTON_BG, "justifyContent": "center", "action": action,
            "contents": [{"type": "text", "text": glyph, "size": "lg", "weight": "bold", "align": "center",
                          "color": color}]}
