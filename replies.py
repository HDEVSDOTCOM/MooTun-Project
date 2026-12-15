"""A bot reply: plain text (also the Flex altText) plus optional card and quick replies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Mapping, Sequence

from flex import NOTICE_MAX_LINES, ai_consent_card, notice_button, notice_card, savings_card, welcome_carousel
from media import WELCOME_COUNT, icon_urls, media_url, welcome_image_url
from messages import (
    AI_CONSENT,
    AI_FREE_TIER_FOOTNOTE,
    ONBOARDING_COMMAND,
    ONBOARDING_USAGE,
    START_EXAMPLE,
    START_READY,
    WELCOME_ALT,
    WELCOME_CARDS,
    WELCOME_GREETING,
    WELCOME_START_BUTTON,
    WELCOME_TRY_BUTTON,
    Card,
    Notice,
)
from postback import COMPOSE_KEYBOARD_DATA

ALT_TEXT_LIMIT: Final = 400


@dataclass(frozen=True)
class Reply:
    text: str
    flex: dict | None = None
    quick_reply: tuple[dict, ...] = ()
    # A second message sent after this one.
    then: Reply | None = None

    def to_messages(self) -> list[dict]:
        if self.flex is None:
            message: dict = {"type": "text", "text": self.text}
        else:
            alt = self.text if len(self.text) <= ALT_TEXT_LIMIT else self.text[: ALT_TEXT_LIMIT - 1] + "…"
            message = {"type": "flex", "altText": alt, "contents": self.flex}
        messages = [message, *(self.then.to_messages() if self.then else ())]
        if self.quick_reply:
            # LINE shows only the last message's chips.
            messages[-1]["quickReply"] = {"items": list(self.quick_reply)}
        return messages


def notice_reply(
    kind: str,
    title: str,
    lines: Sequence[str],
    *,
    base_url: str | None,
    pose: str | None = None,
    buttons: Sequence[dict] = (),
    footnote: str | None = None,
    link: tuple[str, str] | None = None,
    icons: Mapping[str, str] | None = None,
    max_lines: int = NOTICE_MAX_LINES,
) -> Reply:
    """A ``flex.notice_card`` reply; its altText is the same words as plain text.

    ``base_url`` is where ``/media`` is served; None sends the card without pictures.
    """

    card = notice_card(
        kind, title, lines, pose_url=media_url(pose, base_url) if pose else None, buttons=buttons,
        footnote=footnote, link=link, icons=icon_urls(base_url) if icons is None else icons,
        max_lines=max_lines,
    )
    return Reply("\n".join((title, *lines, *((footnote,) if footnote else ()))), flex=card)


def card_reply(
    card: Card,
    *,
    base_url: str | None,
    alt: str | None = None,
    buttons: Sequence[dict] = (),
    quick_reply: Sequence[dict] = (),
    link: tuple[str, str] | None = None,
    max_lines: int = NOTICE_MAX_LINES,
) -> Reply:
    """A ``messages.Card`` as a reply. ``alt`` is the notification and replay text; it defaults to
    the card's own words. ``quick_reply`` is kept as it was before the text became a card."""

    reply = notice_reply(
        card.kind, card.title, card.lines, base_url=base_url, pose=card.pose, buttons=buttons,
        footnote=card.footnote, link=link, max_lines=max_lines,
    )
    return Reply(alt or reply.text, flex=reply.flex, quick_reply=tuple(quick_reply))


def ai_notice_reply(notice: Notice, *, base_url: str | None) -> Reply:
    """The card of one AI event (turned on, declined, cancelled, expired, limit reached)."""

    return notice_reply(*notice, pose="ai", base_url=base_url)


def start_ready_reply(*, base_url: str | None) -> Reply:
    """The answer to the start page's closing message; its button only fills in the keyboard."""

    button = notice_button("เริ่มบันทึก", data=COMPOSE_KEYBOARD_DATA, fill_in=START_EXAMPLE)
    return notice_reply(*START_READY, pose="ready", base_url=base_url, buttons=(button,))


def welcome_reply(*, base_url: str | None, liff_id: str | None) -> Reply:
    """A follow or "เริ่มใช้งาน": a greeting card, then five cards that scroll sideways.

    Each card's button opens the Mini App's start page; without a LIFF ID it fills in the keyboard
    with an example instead. Without pictures the cards are the same, just without the hero.
    """

    if liff_id:
        button = notice_button(WELCOME_START_BUTTON, uri=f"https://liff.line.me/{liff_id}/start")
    else:
        button = notice_button(WELCOME_TRY_BUTTON, data=COMPOSE_KEYBOARD_DATA, fill_in=START_EXAMPLE)
    carousel = welcome_carousel(
        WELCOME_CARDS,
        images=[welcome_image_url(number, base_url) for number in range(1, WELCOME_COUNT + 1)],
        button=button,
    )
    greeting = notice_reply(*WELCOME_GREETING, pose="wave", base_url=base_url)
    return Reply(greeting.text, flex=greeting.flex, then=Reply(WELCOME_ALT, flex=carousel))


def onboarding_usage_reply(*, base_url: str | None) -> Reply:
    """"เริ่มใช้งาน" with words after it: an ask card whose button sends the exact command."""

    button = notice_button(ONBOARDING_COMMAND, text=ONBOARDING_COMMAND)
    return notice_reply(*ONBOARDING_USAGE, pose="ask", base_url=base_url, buttons=(button,))


def ai_consent_reply(*, base_url: str | None, liff_id: str | None, free_tier: bool) -> Reply:
    footnote = AI_FREE_TIER_FOOTNOTE if free_tier else None
    text = "\n".join((AI_CONSENT.text, *((footnote,) if footnote else ())))
    card = ai_consent_card(liff_id=liff_id, pose_url=media_url("ai", base_url), footnote=footnote,
                           icons=icon_urls(base_url))
    return Reply(text, flex=card)


def as_reply(value: str | Reply) -> Reply:
    return value if isinstance(value, Reply) else Reply(value)
