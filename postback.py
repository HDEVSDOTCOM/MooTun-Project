"""Strict parser for postback data sent by MooTun's own cards, quick replies and rich menu.

Anything outside the exact formats below parses to ``None`` and is claimed with no
reply. That includes ``richmenu=...`` data: the menu's keyboard tiles and the
"จดเลย" button on the compose card use it so that opening the keyboard never
triggers a second reply.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final
from urllib.parse import parse_qs

# Order is the quick-reply order, matching the ref's Help menu.
HELP_TOPICS: Final = ("expense", "income", "categories", "privacy", "other")
MAX_DATA_LENGTH: Final = 300
COMPOSE_DATA: Final = "a=compose"
COMPOSE_KEYBOARD_DATA: Final = "richmenu=compose"

_TRANSACTION_ID = re.compile(r"[1-9][0-9]{0,8}")
_ACTION_ID = re.compile(r"[0-9a-f]{32}")


@dataclass(frozen=True)
class DeleteTx:
    transaction_id: int


@dataclass(frozen=True)
class Undo:
    action_id: str


@dataclass(frozen=True)
class HelpTopic:
    topic: str


@dataclass(frozen=True)
class ComposePrompt:
    """The rich menu's "จด" tile: answer with the "จดเลย" card."""


@dataclass(frozen=True)
class AiConsent:
    consented: bool


@dataclass(frozen=True)
class AiSave:
    action_id: str


@dataclass(frozen=True)
class AiCancel:
    action_id: str


PostbackCommand = DeleteTx | Undo | HelpTopic | ComposePrompt | AiConsent | AiSave | AiCancel


def parse_postback(data: object) -> PostbackCommand | None:
    if not isinstance(data, str) or not data or len(data) > MAX_DATA_LENGTH:
        return None
    try:
        fields = parse_qs(data, keep_blank_values=True, strict_parsing=True)
    except ValueError:
        return None
    if any(len(values) != 1 for values in fields.values()):
        return None
    values = {key: items[0] for key, items in fields.items()}
    action = values.get("a")
    if action == "del" and set(values) == {"a", "t"} and _TRANSACTION_ID.fullmatch(values["t"]):
        return DeleteTx(int(values["t"]))
    if action == "undo" and set(values) == {"a", "id"} and _ACTION_ID.fullmatch(values["id"]):
        return Undo(values["id"])
    if action == "help" and set(values) == {"a", "t"} and values["t"] in HELP_TOPICS:
        return HelpTopic(values["t"])
    if data == COMPOSE_DATA:
        return ComposePrompt()
    if action == "aic" and set(values) == {"a", "v"} and values["v"] in {"0", "1"}:
        return AiConsent(values["v"] == "1")
    if action in {"ais", "aix"} and set(values) == {"a", "id"} and _ACTION_ID.fullmatch(values["id"]):
        return AiSave(values["id"]) if action == "ais" else AiCancel(values["id"])
    return None
