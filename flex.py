"""LINE Flex Message builders for chat cards and quick replies (pure JSON, no I/O).

The record / edit / delete cards copy the ref bot's layout (see
plan/active/ref_gap_audit.md, section 1) in MooTun's brand. Visible amounts always
come from ``messages.format_amount``; integer satang only feeds the category total.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Final, Mapping, Sequence
from urllib.parse import urlencode

from category_style import CHAT_HUE_COLORS, DEFAULT_STYLE, CategoryStyles, resolve_category_style
from messages import (
    AI_CONSENT,
    AI_PROPOSAL_TITLE,
    COMPOSE_PROMPT_LINES,
    _clean,
    edit_changes,
    format_amount,
    format_card_datetime,
    signed_amount,
)
from postback import COMPOSE_KEYBOARD_DATA, HELP_TOPICS

if TYPE_CHECKING:
    from ai_parser import Proposal

BRAND: Final = "#D81B72"
INCOME: Final = "#1F9E74"
HEADER_BG: Final = "#FBF1E6"
MUTED: Final = "#8A6F7B"
INK: Final = "#2B1A22"
STRUCK: Final = "#B9A7AF"
BUTTON_BG: Final = "#ECECF1"
DANGER: Final = "#E5484D"

# Card titles and chips carry SVG-drawn icons (``icons/``), never emoji. ``icons`` maps an
# icon name to its HTTPS PNG; a missing one leaves plain text.
_HEADINGS: Final = {
    "record": ("บันทึกสำเร็จ", "done", "กรุณาตรวจสอบรายการที่บันทึก"),
    "edit": ("แก้ไขสำเร็จ", "pencil", "กรุณาตรวจสอบรายการอีกครั้ง"),
    "restore": ("กู้คืนสำเร็จ", "restore", "นำรายการกลับมาเรียบร้อยแล้ว"),
    "delete": ("ลบสำเร็จ", "delete", "รายการถูกลบเรียบร้อยแล้ว"),
}
# Quick-reply labels use the ref's words (LINE allows 20 UTF-16 units) and icon names.
_HELP_CHIPS: Final = {
    "expense": ("บันทึกรายจ่าย", "expense"),
    "income": ("บันทึกรายรับ", "income"),
    "categories": ("หมวดและงบ", "chart"),
    "privacy": ("นโยบายข้อมูลส่วนตัว", "lock"),
    "other": ("ปัญหาอื่นๆ", "help"),
}
_NO_ICONS: Final[Mapping[str, str]] = {}
# Title icon of each notice card kind (``notice_card``).
NOTICE_ICONS: Final = {"success": "done", "info": "bulb", "ask": "help", "warn": "warn", "oops": "delete"}
NOTICE_MAX_LINES: Final = 2
NOTICE_MAX_BUTTONS: Final = 2
_BUTTON_COLORS: Final = {"primary": BRAND, "secondary": BUTTON_BG, "danger": DANGER}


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
    icons: Mapping[str, str] = _NO_ICONS,
    styles: CategoryStyles | None = None,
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
                                               "uri": f"https://liff.line.me/{liff_id}/transactions?edit={int(tx['id'])}"},
                                    icons.get("btn-edit")))
    buttons.append(_icon_button("✕", DANGER, {"type": "postback", "label": "ลบ", "data": f"a=del&t={int(tx['id'])}"},
                                icons.get("btn-delete")))
    return _bubble(variant, tx, total, image_url, icons, styles=styles, buttons=buttons,
                   replaced=edit_changes(before, tx))


def deleted_card(
    tx: Mapping[str, object],
    total: MonthTotal,
    *,
    action_id: str | None,
    image_url: str | None,
    icons: Mapping[str, str] = _NO_ICONS,
    styles: CategoryStyles | None = None,
) -> dict:
    """The ref's "ลบสำเร็จ" card (no row buttons), plus MooTun's small undo button.

    Without ``action_id`` (nothing to restore) the card has no undo button.
    """

    card = _bubble("delete", tx, total, image_url, icons, styles=styles, buttons=[])
    if action_id is None:
        return card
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
             "action": {"type": "postback", "label": "กู้คืน", "data": f"a=undo&id={action_id}"},
             "contents": [_with_icon({"type": "text", "text": "กู้คืน", "size": "xs", "color": INK},
                                     icons.get("btn-undo"), before=True)]},
        ],
    }
    return card


def compose_card() -> dict:
    """The rich menu "จด" tile's answer: examples, then a full-width [จดเลย] that opens the keyboard.

    The button's data is ``richmenu=compose``, which the webhook claims without a reply.
    """

    lead, *examples, outro = COMPOSE_PROMPT_LINES
    lines = [lead.removeprefix("🐷").strip(), *examples, outro]  # no emoji on a card; the altText keeps it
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
                "action": {"type": "postback", "label": "เริ่มบันทึก", "data": COMPOSE_KEYBOARD_DATA,
                           "inputOption": "openKeyboard"},
            }],
        },
    }


def notice_card(
    kind: str,
    title: str,
    lines: Sequence[str],
    *,
    pose_url: str | None = None,
    buttons: Sequence[dict] = (),
    footnote: str | None = None,
    link: tuple[str, str] | None = None,
    icons: Mapping[str, str] = _NO_ICONS,
    max_lines: int = NOTICE_MAX_LINES,
) -> dict:
    """The short event card: icon and title beside the pig, one or two lines, at most two buttons.

    ``max_lines`` is 2 for every card except a help topic, which keeps three.

    ``kind`` picks the title icon (``NOTICE_ICONS``), ``buttons`` come from ``notice_button``,
    ``footnote`` is the small print and ``link`` a ``(label, https uri)`` under it. Without
    ``pose_url`` or ``icons`` the card is complete, only without pictures.
    """

    if kind not in NOTICE_ICONS:
        raise ValueError(f"unknown notice kind: {kind}")
    if not 1 <= len(lines) <= max_lines:
        raise ValueError(f"a notice card has one to {max_lines} body lines")
    if len(buttons) > NOTICE_MAX_BUTTONS:
        raise ValueError("a notice card has at most two buttons")
    body = [{"type": "text", "text": line, "size": "sm", "color": INK, "wrap": True} for line in lines]
    if footnote:
        body.append({"type": "text", "text": footnote, "size": "xs", "color": MUTED, "wrap": True, "margin": "md"})
    if link:
        label, uri = link
        body.append({"type": "text", "text": label, "size": "sm", "color": BRAND, "decoration": "underline",
                     "margin": "md", "action": {"type": "uri", "label": label, "uri": uri}})
    card = {
        "type": "bubble",
        "size": "mega",
        "header": _header([_icon_title(title, icons.get(NOTICE_ICONS[kind]))], pose_url),
        "body": {"type": "box", "layout": "vertical", "spacing": "sm", "paddingAll": "16px", "contents": body},
    }
    if buttons:
        card["footer"] = _button_row(buttons)
    return card


def notice_button(label: str, *, data: str = "", uri: str = "", text: str = "", style: str = "primary",
                  fill_in: str = "") -> dict:
    """One footer button: a postback (``data``), link (``uri``) or message (``text``) action.

    ``fill_in`` makes a postback open the keyboard with that text typed in; it sends nothing.
    """

    if uri:
        action = {"type": "uri", "label": label, "uri": uri}
    elif text:
        action = {"type": "message", "label": label, "text": text}
    else:
        action = {"type": "postback", "label": label, "data": data}
        if fill_in:
            action |= {"inputOption": "openKeyboard", "fillInText": fill_in}
    return {"type": "button", "height": "sm", "style": "secondary" if style == "secondary" else "primary",
            "color": _BUTTON_COLORS[style], "action": action}


TRACK: Final = "#EFE6E9"


def savings_card(
    title: str,
    name: str,
    *,
    saved: Decimal,
    target: Decimal,
    due: str = "",
    kind: str = "success",
    pose_url: str | None = None,
    buttons: Sequence[dict] = (),
    icons: Mapping[str, str] = _NO_ICONS,
) -> dict:
    """A savings goal: the goal's name, a progress bar, the amounts and what is still missing.

    ``saved`` and ``target`` are baht; ``due`` is the already formatted deadline (or empty). The
    bar never passes 100 percent, even when the goal is exceeded.
    """

    if kind not in NOTICE_ICONS:
        raise ValueError(f"unknown notice kind: {kind}")
    saved, target = max(saved, Decimal(0)), max(target, Decimal(0))
    percent = 0 if target == 0 else int(min(Decimal(100), saved * 100 / target))
    remaining = max(target - saved, Decimal(0))
    fill = [{"type": "box", "layout": "vertical", "flex": percent, "backgroundColor": INCOME,
             "contents": [{"type": "filler"}]}] if percent else []
    rest = [{"type": "box", "layout": "vertical", "flex": 100 - percent, "backgroundColor": TRACK,
             "contents": [{"type": "filler"}]}] if percent < 100 else []
    status = (f"ยังขาดอีก ฿{format_amount(remaining)}" if remaining else "ออมถึงเป้าหมายแล้ว")
    body = [
        {"type": "text", "text": _clean(name, "เป้าหมายการออม"), "size": "md", "weight": "bold", "color": INK,
         "wrap": True, "maxLines": 2},
        {"type": "box", "layout": "horizontal", "height": "8px", "cornerRadius": "4px", "margin": "md",
         "contents": [*fill, *rest]},
        {"type": "box", "layout": "horizontal", "margin": "sm", "contents": [
            {"type": "text", "text": f"ออมแล้ว ฿{format_amount(saved)} จาก ฿{format_amount(target)}", "size": "sm",
             "color": INK, "flex": 1, "wrap": True},
            {"type": "text", "text": f"{percent}%", "size": "sm", "color": INCOME, "weight": "bold", "flex": 0},
        ]},
        {"type": "text", "text": status, "size": "sm", "color": INK if remaining else INCOME, "wrap": True},
    ]
    if due:
        body.append({"type": "text", "text": f"ภายใน {due}", "size": "xs", "color": MUTED, "wrap": True})
    card = {
        "type": "bubble",
        "size": "mega",
        "header": _header([_icon_title(title, icons.get(NOTICE_ICONS[kind]))], pose_url),
        "body": {"type": "box", "layout": "vertical", "spacing": "xs", "paddingAll": "16px", "contents": body},
    }
    if buttons:
        card["footer"] = _button_row(buttons)
    return card


WELCOME_HERO_RATIO: Final = "20:13"  # every welcome picture is rendered at this ratio (welcome_images.py)


def welcome_carousel(
    cards: Sequence[tuple[str, str, str | None]],
    *,
    images: Sequence[str | None],
    button: dict,
) -> dict:
    """The welcome carousel: one bubble per ``(title, line, footnote)``, each with the same pink button.

    ``images`` holds each card's picture URL (None for a missing file); a bubble without one gets a
    pink band at the top instead, so it still looks finished. The words are Flex text, never part of
    the picture.
    """

    if not 1 <= len(cards) <= 12:
        raise ValueError("a carousel holds one to twelve bubbles")
    bubbles = []
    for (title, line, footnote), image in zip(cards, images, strict=True):
        body: list[dict] = [
            {"type": "text", "text": title, "size": "lg", "weight": "bold", "color": INK, "wrap": True},
            {"type": "text", "text": line, "size": "sm", "color": MUTED, "wrap": True},
        ]
        if footnote:
            body.append({"type": "text", "text": footnote, "size": "xs", "color": MUTED, "wrap": True,
                         "margin": "md"})
        bubble: dict = {"type": "bubble", "size": "mega"}
        if image:
            bubble["hero"] = {"type": "image", "url": image, "size": "full", "aspectMode": "cover",
                              "aspectRatio": WELCOME_HERO_RATIO}
        else:
            bubble["header"] = {"type": "box", "layout": "vertical", "backgroundColor": BRAND, "paddingAll": "14px",
                                "contents": [{"type": "text", "text": "หมูตุ๋น", "size": "md", "weight": "bold",
                                              "color": "#FFFFFF"}]}
        bubble["body"] = {"type": "box", "layout": "vertical", "spacing": "sm", "paddingAll": "16px",
                          "contents": body}
        bubble["footer"] = {"type": "box", "layout": "vertical", "paddingTop": "none", "paddingAll": "16px",
                            "contents": [button]}
        bubbles.append(bubble)
    return {"type": "carousel", "contents": bubbles}


def _button_row(buttons: Sequence[dict]) -> dict:
    return {"type": "box", "layout": "horizontal", "spacing": "sm", "paddingTop": "none", "contents": list(buttons)}


def _icon_title(title: str, icon_url: str | None) -> dict:
    """A card title that wraps, with its icon in front when it can be served."""

    text = {"type": "text", "text": title, "size": "lg", "weight": "bold", "color": INK, "wrap": True}
    if not icon_url:
        return text
    icon = {"type": "icon", "url": icon_url, "size": "lg", "offsetTop": "2px"}
    return {"type": "box", "layout": "baseline", "spacing": "sm", "contents": [icon, {**text, "flex": 1}]}


def _header(contents: list[dict], image_url: str | None) -> dict:
    """The cream header of every event card: title block on the left, the pig on the right."""

    row: list[dict] = [{"type": "box", "layout": "vertical", "flex": 1, "justifyContent": "center",
                        "spacing": "sm", "contents": contents}]
    if image_url:
        row.append({"type": "image", "url": image_url, "size": "80px", "flex": 0, "aspectMode": "fit",
                    "gravity": "bottom"})
    # The pig sits on the header's bottom edge, as the ref's mascot does.
    return {"type": "box", "layout": "horizontal", "backgroundColor": HEADER_BG, "paddingAll": "16px",
            "paddingBottom": "0px" if image_url else "16px", "contents": row}


def ai_consent_card(
    *,
    liff_id: str | None = None,
    pose_url: str | None = None,
    footnote: str | None = None,
    icons: Mapping[str, str] = _NO_ICONS,
) -> dict:
    """Explain the external data transfer before asking for opt-in.

    ``footnote`` carries the free-tier warning; with a LIFF ID the card links to the full
    text in the Mini App's settings.
    """

    link = ("อ่านรายละเอียด", f"https://liff.line.me/{liff_id}/settings?section=ai") if liff_id else None
    return notice_card(
        AI_CONSENT.kind, AI_CONSENT.title, AI_CONSENT.lines, pose_url=pose_url, footnote=footnote, link=link,
        icons=icons,
        buttons=(notice_button("เปิดใช้งาน", data="a=aic&v=1"),
                 notice_button("ไม่ใช้งาน", data="a=aic&v=0", style="secondary")),
    )


def ai_proposal_card(
    proposal: Proposal,
    *,
    action_id: str,
    liff_id: str | None,
    pose_url: str | None = None,
    icons: Mapping[str, str] = _NO_ICONS,
    styles: CategoryStyles | None = None,
) -> dict:
    """Show a validated proposal, not a receipt; only the save postback can confirm it.

    AddSheet deep link contract: /transactions?ai=<action_id>. The Mini App looks up the
    live proposal by this opaque ID as the LIFF-verified owner. Do not put the proposal
    values or LINE user ID in the URI (privacy and LINE's URI length limit).
    """

    income = proposal.transaction_type == "income"
    kind = "รายรับ" if income else "รายจ่าย"
    when = format_card_datetime(proposal.occurred_on, proposal.occurred_time)
    buttons = [notice_button("บันทึก", data=f"a=ais&id={action_id}")]
    if liff_id:
        query = urlencode({"ai": action_id})
        buttons.append(notice_button("แก้ไข", uri=f"https://liff.line.me/{liff_id}/transactions?{query}",
                                     style="secondary"))
    buttons.append(notice_button("ยกเลิก", data=f"a=aix&id={action_id}", style="secondary"))
    lines = (
        f"{kind} {format_amount(proposal.amount)} บาท",
        f"หมวดหมู่: {proposal.category}",
        f"รายการ: {proposal.description or 'ไม่ระบุ'}",
        f"วันที่: {when}",
        "ยังไม่ได้บันทึก ข้อเสนอนี้ใช้ได้ภายใน 10 นาที",
    )
    # Longer than a notice card: the user checks every value before saving.
    card = {
        "type": "bubble",
        "size": "mega",
        "header": _header([_icon_title(AI_PROPOSAL_TITLE, icons.get("bulb"))], pose_url),
        "body": {"type": "box", "layout": "vertical", "spacing": "sm", "paddingAll": "16px",
                 "contents": [{"type": "text", "text": line, "size": "sm", "color": INK, "wrap": True}
                              for line in lines]},
        "footer": _button_row(buttons),
    }

    category_rows = card["body"]["contents"]
    # A very long description would push the buttons off screen; "แก้ไข" shows it in full.
    category_rows[2]["maxLines"] = 4
    category_rows[1], _ = _styled_category_label(
        category_rows[1], proposal.category, proposal.transaction_type, icons, styles,
    )
    return card


def help_quick_reply(icons: Mapping[str, str] = _NO_ICONS) -> tuple[dict, ...]:
    """The ref's 5 Help chips, each with its icon when it can be served."""

    items = []
    for topic in HELP_TOPICS:
        label, icon = _HELP_CHIPS[topic]
        item: dict = {"type": "action",
                      "action": {"type": "postback", "label": label, "data": f"a=help&t={topic}"}}
        if icons.get(icon):
            item["imageUrl"] = icons[icon]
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


def _with_icon(text: dict, url: str | None, *, before: bool = False) -> dict:
    """``text`` with an inline icon; LINE allows icons only inside a baseline box."""

    if not url:
        return text
    icon = {"type": "icon", "url": url, "size": text["size"], "offsetTop": "2px"}
    label = {**text, "flex": 0}
    return {"type": "box", "layout": "baseline", "spacing": "sm",
            "contents": [icon, label] if before else [label, icon]}


def _styled_category_label(
    label: dict, name: str, kind: str, icons: Mapping[str, str], styles: CategoryStyles | None,
) -> tuple[dict, str | None]:
    # Keep default receipt/proposal rows exactly as they were before custom categories.
    if name in DEFAULT_STYLE:
        return label, None
    icon, hue = resolve_category_style(name, kind, styles)
    color = CHAT_HUE_COLORS[hue]
    label = {**label, "color": color}
    if url := icons.get(f"category-{icon}"):
        label = {
            "type": "box", "layout": "horizontal", "flex": 1, "spacing": "sm", "alignItems": "center",
            "contents": [
                {"type": "image", "url": url, "size": "18px", "aspectMode": "fit", "flex": 0},
                {**label, "flex": 1},
            ],
        }
    return label, color


def _bubble(variant, tx, total, image_url, icons: Mapping[str, str], *, styles: CategoryStyles | None,
            buttons: list[dict], replaced: list[str] | None = None) -> dict:
    """Ref order: header, pill "- category", date and time, item row, rule, category total."""

    income = str(tx.get("type")) == "income"
    transfer = tx.get("type") == "transfer"
    kind = "โอน" if transfer else "รายรับ" if income else "รายจ่าย"
    accent = INCOME if income else BRAND
    category = _clean(tx.get("category"), "ไม่ระบุหมวด")
    note = _clean(tx.get("note"), "")
    item = note if note and note != "ไม่ระบุรายการ" else category
    title, title_icon, subtitle = _HEADINGS[variant]
    category_label, category_color = _styled_category_label(
        {"type": "text", "text": f"- {category}", "size": "md", "weight": "bold", "color": INK,
         "flex": 1, "wrap": True, "maxLines": 1},
        str(tx.get("category")), str(tx.get("type")), icons, styles,
    )

    header = _header([
        _with_icon({"type": "text", "text": title, "weight": "bold", "size": "xl", "color": INK},
                   icons.get(title_icon)),
        {"type": "text", "text": subtitle, "size": "xxs", "color": INK, "wrap": True},
    ], image_url)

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
                category_label,
            ],
        },
        {"type": "text", "text": format_card_datetime(tx.get("date"), tx.get("occurred_time")), "size": "xs",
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
        *([{"type": "text", "text": f"บัญชี · {tx['account_route']}", "size": "xs", "color": INK,
            "wrap": True}] if tx.get("account_route") else []),
        *_replaced_line(replaced or []),
    ]
    if not transfer:
        body.extend([
            {"type": "separator", "margin": "lg", "color": INK},
            _category_block(category, total, category_color or accent),
        ])
    return {
        "type": "bubble",
        "size": "mega",
        "header": header,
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


def _icon_button(glyph: str, color: str, action: dict, icon_url: str | None) -> dict:
    """The ref's grey square with a pencil or a red cross; ``glyph`` only without an icon URL."""

    content = ({"type": "image", "url": icon_url, "size": "20px", "aspectMode": "fit"} if icon_url else
               {"type": "text", "text": glyph, "size": "lg", "weight": "bold", "align": "center", "color": color})

    return {"type": "box", "layout": "vertical", "flex": 0, "width": "36px", "height": "36px",
            "cornerRadius": "8px", "backgroundColor": BUTTON_BG, "justifyContent": "center", "action": action,
            "contents": [content]}
