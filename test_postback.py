from __future__ import annotations

import pytest

from postback import (
    COMPOSE_DATA,
    COMPOSE_KEYBOARD_DATA,
    HELP_TOPICS,
    AiCancel,
    AiConsent,
    AiSave,
    ComposePrompt,
    DeleteTx,
    HelpTopic,
    Undo,
    parse_postback,
)

HEX = "0123456789abcdef0123456789abcdef"


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ("a=del&t=42", DeleteTx(42)),
        ("a=del&t=123456789", DeleteTx(123456789)),
        (f"a=undo&id={HEX}", Undo(HEX)),
        *[(f"a=help&t={topic}", HelpTopic(topic)) for topic in HELP_TOPICS],
        ("a=compose", ComposePrompt()),
        ("a=aic&v=1", AiConsent(True)),
        ("a=aic&v=0", AiConsent(False)),
        (f"a=ais&id={HEX}", AiSave(HEX)),
        (f"a=aix&id={HEX}", AiCancel(HEX)),
    ],
)
def test_parse_postback_accepts(data, expected):
    assert parse_postback(data) == expected


def test_help_topics_are_the_refs_five():
    assert HELP_TOPICS == ("expense", "income", "categories", "privacy", "other")


def test_compose_tile_and_keyboard_button_data_differ():
    assert parse_postback(COMPOSE_DATA) == ComposePrompt()
    assert parse_postback(COMPOSE_KEYBOARD_DATA) is None


@pytest.mark.parametrize(
    "data",
    [
        "a=compose&x=1",
        "a=compose&a=compose",
        "a=compose&t=1",
        " a=compose",
        "a=help&t=savings",
        "a=help&t=edit",
        "richmenu=compose",
        "richmenu=page2",
        "a=del&t=0",
        "a=del&t=1234567890",
        "a=del&t=-1",
        "a=del&t=007",
        "a=del&t=4&t=5",
        "a=del",
        "a=del&t=",
        "a=undo&id=XYZ",
        f"a=undo&id={HEX[:-1]}",
        f"a=undo&id={HEX.upper()}",
        "a=help&t=admin",
        "a=del&t=4&x=1",
        "a=nuke&t=1",
        "a=aic",
        "a=aic&v=",
        "a=aic&v=2",
        "a=aic&v=01",
        "a=aic&v=๑",
        "a=aic&v=true",
        "a=aic&v=1&v=1",
        f"a=aic&v=1&id={HEX}",
        f"a=ais&id={HEX}&a=aix",
        *[
            data
            for action in ("ais", "aix")
            for data in (
                f"a={action}",
                f"a={action}&id=",
                f"a={action}&id={HEX[:-1]}",
                f"a={action}&id={HEX}0",
                f"a={action}&id={HEX.upper()}",
                f"a={action}&id={HEX}&id={HEX}",
                f"a={action}&id={HEX}&v=1",
                f"a={action}&id={HEX}%0A",
            )
        ],
        "",
        "a=del&t=4" + "&" * 300,
        None,
        b"a=del&t=4",
        12,
    ],
)
def test_parse_postback_rejects(data):
    assert parse_postback(data) is None
