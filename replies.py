"""A bot reply: plain text (also the Flex altText) plus optional card and quick replies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Mapping, Sequence

from flex import notice_card
from media import icon_urls, media_url

ALT_TEXT_LIMIT: Final = 400


@dataclass(frozen=True)
class Reply:
    text: str
    flex: dict | None = None
    quick_reply: tuple[dict, ...] = ()

    def to_messages(self) -> list[dict]:
        if self.flex is None:
            message: dict = {"type": "text", "text": self.text}
        else:
            alt = self.text if len(self.text) <= ALT_TEXT_LIMIT else self.text[: ALT_TEXT_LIMIT - 1] + "…"
            message = {"type": "flex", "altText": alt, "contents": self.flex}
        if self.quick_reply:
            message["quickReply"] = {"items": list(self.quick_reply)}
        return [message]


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


def as_reply(value: str | Reply) -> Reply:
    return value if isinstance(value, Reply) else Reply(value)
