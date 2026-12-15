"""A bot reply: plain text (also the Flex altText) plus optional card and quick replies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Mapping, Sequence

from flex import ai_consent_card, notice_button, notice_card
from media import icon_urls, media_url
from messages import AI_CONSENT, AI_FREE_TIER_FOOTNOTE, START_EXAMPLE, START_READY, Notice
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
) -> Reply:
    """A ``flex.notice_card`` reply; its altText is the same words as plain text.

    ``base_url`` is where ``/media`` is served; None sends the card without pictures.
    """

    card = notice_card(
        kind, title, lines, pose_url=media_url(pose, base_url) if pose else None, buttons=buttons,
        footnote=footnote, link=link, icons=icon_urls(base_url) if icons is None else icons,
    )
    return Reply("\n".join((title, *lines, *((footnote,) if footnote else ()))), flex=card)


def ai_notice_reply(notice: Notice, *, base_url: str | None) -> Reply:
    """The card of one AI event (turned on, declined, cancelled, expired, limit reached)."""

    return notice_reply(*notice, pose="ai", base_url=base_url)


def start_ready_reply(*, base_url: str | None) -> Reply:
    """The answer to the start page's closing message; its button only fills in the keyboard."""

    button = notice_button("เริ่มบันทึก", data=COMPOSE_KEYBOARD_DATA, fill_in=START_EXAMPLE)
    return notice_reply(*START_READY, pose="ready", base_url=base_url, buttons=(button,))


def ai_consent_reply(*, base_url: str | None, liff_id: str | None, free_tier: bool) -> Reply:
    footnote = AI_FREE_TIER_FOOTNOTE if free_tier else None
    text = "\n".join((AI_CONSENT.text, *((footnote,) if footnote else ())))
    card = ai_consent_card(liff_id=liff_id, pose_url=media_url("ai", base_url), footnote=footnote,
                           icons=icon_urls(base_url))
    return Reply(text, flex=card)


def as_reply(value: str | Reply) -> Reply:
    return value if isinstance(value, Reply) else Reply(value)
