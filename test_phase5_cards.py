import json
from datetime import datetime, timezone
from decimal import Decimal

import httpx
import pytest

from ai_parser import Proposal
from app import _dashboard_reply, _transaction_reply
from category_style import DEFAULT_STYLE
from flex import MonthTotal, ai_proposal_card, deleted_card, transaction_card
from media import icon_urls
from repository import add_transaction, create_user_category, load_category_styles
from taxonomy import categories
from test_repository import db_session  # noqa: F401
from card_preview import main

BASE = "https://mootun.example"
NOW = datetime(2026, 11, 20, 3, tzinfo=timezone.utc)
NAME = "กาแฟร้านโปรด"
OWNER, OTHER = "U-owner", "U-other"
TX = {"id": 1, "type": "expense", "amount": Decimal("65.50"), "category": NAME,
      "note": "ลาเต้", "date": NOW.date()}


def walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def assert_style(card, icon, color, *, base=BASE):
    nodes = list(walk(card))
    assert any(node.get("url") == icon_urls(base)[f"category-{icon}"] for node in nodes)
    assert any(color in (node.get("backgroundColor"), node.get("color")) for node in nodes)


def test_receipt_and_dashboard_use_owner_and_direction_styles(db_session, monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE)
    for owner, kind, icon, hue in (
        (OWNER, "expense", "coffee", "violet"), (OWNER, "income", "gifts", "teal"),
        (OTHER, "expense", "pets", "green"),
    ):
        create_user_category(owner, transaction_type=kind, name=NAME, icon=icon, hue=hue,
                             keywords=[], session=db_session)
    expense = add_transaction(OWNER, "expense", "65.50", NAME, occurred_on=NOW.date(), session=db_session)
    income = add_transaction(OWNER, "income", "10", NAME, occurred_on=NOW.date(), session=db_session)
    assert_style(_transaction_reply("record", "saved", OWNER, expense, db_session).flex, "coffee", "#7E419D")
    assert_style(_transaction_reply("edit", "edited", OWNER, income, db_session).flex, "gifts", "#16716F")
    category_card = _dashboard_reply(OWNER, NOW, db_session).flex["contents"][2]
    first, second = category_card["body"]["contents"]
    assert_style(first, "coffee", "#7E419D")
    assert_style(second, "gifts", "#16716F")
    assert load_category_styles(OTHER, session=db_session)["expense"][NAME] == ("pets", "green")


def test_deleted_and_ai_cards_use_custom_style():
    total = MonthTotal(6_550, 6_550)
    icons = icon_urls(BASE)
    styles = {"expense": {NAME: ("coffee", "violet")}}
    assert_style(deleted_card(TX, total, action_id="0" * 32, image_url=None, icons=icons, styles=styles),
                 "coffee", "#7E419D")
    proposal = Proposal("expense", TX["amount"], 6_550, NAME, TX["note"], NOW.date(), None)
    assert_style(ai_proposal_card(proposal, action_id="0" * 32, liff_id=None, icons=icons, styles=styles),
                 "coffee", "#7E419D")


def test_unknown_category_uses_other_grey(db_session, monkeypatch):
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE)
    create_user_category(OTHER, transaction_type="expense", name=NAME, icon="coffee", hue="violet",
                         keywords=[], session=db_session)
    item = add_transaction(OWNER, "expense", "65.50", NAME, occurred_on=NOW.date(), session=db_session)
    assert_style(_transaction_reply("record", "saved", OWNER, item, db_session).flex, "other", "#66616C")
    assert_style(_dashboard_reply(OWNER, NOW, db_session).flex["contents"][2], "other", "#66616C")


@pytest.mark.parametrize("kind", ["expense", "income"])
def test_default_receipt_layout_is_unchanged(kind, db_session):
    for name in categories(kind):
        tx = {**TX, "type": kind, "category": name}
        options = {"liff_id": None, "image_url": None, "icons": icon_urls(BASE)}
        styles = load_category_styles(OWNER, session=db_session)
        assert styles[kind][name] == DEFAULT_STYLE[name]
        receipt = transaction_card("record", tx, MonthTotal(6_550, 6_550), styles=styles, **options)
        assert receipt == transaction_card("record", tx, MonthTotal(6_550, 6_550), **options)
        label = receipt["body"]["contents"][0]["contents"][1]
        assert (label["type"], label["text"], label["color"]) == ("text", f"- {name}", "#2B1A22")


def test_validate_reply_checks_custom_receipt(monkeypatch, capsys):
    monkeypatch.setenv("LINE_CHANNEL_ACCESS_TOKEN", "test-token")
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE)
    requests = []

    def validate(request):
        requests.append(json.loads(request.content)["messages"][0]["contents"])
        return httpx.Response(200)

    assert main(["--validate", "--only", "receipt-custom"], transport=httpx.MockTransport(validate)) == 0
    card, = requests
    assert_style(card, "coffee", "#7E419D")
    assert capsys.readouterr().out == "receipt-custom-category 200\n"
