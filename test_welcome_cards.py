"""Cards Phase 3: the welcome greeting + five-card carousel, its loading dot and its pictures."""

from __future__ import annotations

import json
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

import app as app_module
import database
import media
from flex import WELCOME_HERO_RATIO
from messages import ONBOARDING_USAGE, WELCOME_ALT, WELCOME_CARDS, WELCOME_START_BUTTON, WELCOME_TRY_BUTTON
from models import ProcessedWebhookEvent
from postback import COMPOSE_KEYBOARD_DATA
from replies import onboarding_usage_reply, welcome_reply
from test_onboarding import USER, _follow_event, _post_event, onboarding_client  # noqa: F401
from test_webhook import _text_event

BASE = "https://mootoon.example"
LIFF = "2011960945-AbCdEf12"
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF]")
JPEG = b"\xff\xd8\xfffake"


@pytest.fixture
def art(tmp_path, monkeypatch):
    """A media folder holding the pig, a title icon and all five welcome pictures."""

    folder = tmp_path / "media"
    folder.mkdir()
    (folder / "pig-wave.0123abcd.png").write_bytes(b"png")
    for number in range(1, 6):
        (folder / f"welcome-{number}.{number:08x}.jpg").write_bytes(JPEG)
    monkeypatch.setattr(media, "MEDIA_DIR", folder)
    return folder


def _carousel(reply):
    assert reply.then is not None
    return reply.then.flex


def test_welcome_is_a_greeting_card_then_a_five_card_carousel(art):
    reply = welcome_reply(base_url=BASE, liff_id=LIFF)
    messages = reply.to_messages()
    assert [m["type"] for m in messages] == ["flex", "flex"] and len(messages) <= 5
    greeting, carousel = messages
    assert greeting["contents"]["type"] == "bubble" and carousel["contents"]["type"] == "carousel"
    assert carousel["altText"] == WELCOME_ALT and len(carousel["altText"]) <= 400
    # The greeting is a notice card: one line under the title, the waving pig on the right.
    texts = json.dumps(greeting["contents"], ensure_ascii=False)
    assert f"{BASE}/media/pig-wave.0123abcd.png" in texts
    assert len(carousel["contents"]["contents"]) == len(WELCOME_CARDS) == 5 <= 12
    assert greeting["altText"] and "ครับ" not in greeting["altText"]


def test_every_bubble_has_a_picture_words_as_text_and_the_start_button(art):
    bubbles = _carousel(welcome_reply(base_url=BASE, liff_id=LIFF))["contents"]
    for number, (bubble, card) in enumerate(zip(bubbles, WELCOME_CARDS, strict=True), start=1):
        assert bubble["hero"] == {
            "type": "image", "url": f"{BASE}/media/welcome-{number}.{number:08x}.jpg", "size": "full",
            "aspectMode": "cover", "aspectRatio": WELCOME_HERO_RATIO,
        }
        body = bubble["body"]["contents"]
        assert [t["text"] for t in body[:2]] == [card.title, card.line]
        assert body[0]["weight"] == "bold"
        button = bubble["footer"]["contents"]
        assert len(button) == 1 and button[0]["color"] == "#D81B72"
        assert button[0]["action"] == {
            "type": "uri", "label": WELCOME_START_BUTTON, "uri": f"https://liff.line.me/{LIFF}/start"}
        assert len(body) == (3 if number == 5 else 2)
    assert body[2]["text"] == "ข้อมูลแยกตามบัญชี LINE ลบได้ทุกเมื่อ"


def test_without_a_liff_id_the_button_opens_the_keyboard(art):
    bubbles = _carousel(welcome_reply(base_url=BASE, liff_id=None))["contents"]
    for bubble in bubbles:
        action = bubble["footer"]["contents"][0]["action"]
        assert action == {"type": "postback", "label": WELCOME_TRY_BUTTON, "data": COMPOSE_KEYBOARD_DATA,
                          "inputOption": "openKeyboard", "fillInText": "ข้าว 50"}


@pytest.mark.parametrize("base_url", [None, ""])
def test_without_a_base_url_or_files_the_cards_are_still_complete(art, base_url):
    for reply in (welcome_reply(base_url=base_url, liff_id=LIFF),):
        text = json.dumps(reply.to_messages(), ensure_ascii=False)
        assert "/media/" not in text and '"hero"' not in text
        bubbles = _carousel(reply)["contents"]
        assert len(bubbles) == 5 and all(b["header"]["backgroundColor"] == "#D81B72" for b in bubbles)
        assert all(b["footer"]["contents"][0]["action"]["uri"].endswith("/start") for b in bubbles)


def test_a_missing_picture_only_drops_that_hero(art):
    (art / "welcome-3.00000003.jpg").unlink()
    bubbles = _carousel(welcome_reply(base_url=BASE, liff_id=LIFF))["contents"]
    assert ["hero" in bubble for bubble in bubbles] == [True, True, False, True, True]


def test_no_emoji_in_cards_and_no_ai_card_follows(art):
    reply = welcome_reply(base_url=BASE, liff_id=LIFF)
    for message in reply.to_messages():
        assert not EMOJI.search(json.dumps(message["contents"], ensure_ascii=False))
        assert len(EMOJI.findall(message["altText"])) <= 1
    text = json.dumps(reply.to_messages(), ensure_ascii=False)
    assert "a=aic" not in text and "AI" not in WELCOME_ALT
    assert reply.then.then is None


def test_usage_card_is_an_ask_card_with_the_exact_command(art):
    reply = onboarding_usage_reply(base_url=BASE)
    (message,) = reply.to_messages()
    assert message["type"] == "flex" and message["altText"] == ONBOARDING_USAGE.text
    button = message["contents"]["footer"]["contents"][0]["action"]
    assert button == {"type": "message", "label": "เริ่มใช้งาน", "text": "เริ่มใช้งาน"}


# -- the webhook ---------------------------------------------------------------------------


def test_follow_replies_with_the_two_messages(onboarding_client):  # noqa: F811
    client, engine, replies = onboarding_client
    assert _post_event(client, _follow_event("f1")).status_code == 200
    assert replies == [("reply-f1", WELCOME_ALT, "test-access-token")]
    with Session(engine) as session:
        assert session.get(ProcessedWebhookEvent, "f1").reply_sent is True


def test_follow_shows_loading_once_and_a_failure_never_blocks_the_reply(onboarding_client, monkeypatch):  # noqa: F811
    client, engine, replies = onboarding_client
    started = []

    async def broken(user_id, token, **_):
        started.append(user_id)
        raise RuntimeError("loading API down")

    monkeypatch.setattr(app_module, "start_loading", broken)
    for _ in range(2):
        assert _post_event(client, _follow_event("f1")).status_code == 200
    assert started == [USER]  # the redelivery is not "first seen", so no second dot
    assert len(replies) == 1


def test_typed_command_also_shows_loading(onboarding_client, monkeypatch):  # noqa: F811
    client, engine, replies = onboarding_client
    started = []

    async def record(user_id, token, **_):
        started.append(user_id)

    monkeypatch.setattr(app_module, "start_loading", record)
    body = _text_event("t1", USER, "เริ่มใช้งาน")
    assert _post_event(client, body).status_code == 200
    assert started == [USER] and replies[-1][1] == WELCOME_ALT


def test_follow_reply_is_at_most_five_messages_and_carries_help_chips_last(onboarding_client):  # noqa: F811
    client, engine, replies = onboarding_client
    recorder_messages = []
    original = app_module.reply_messages

    async def capture(token, messages, access):
        recorder_messages.append(messages)
        await original(token, messages, access)

    app_module.reply_messages = capture
    try:
        assert _post_event(client, _follow_event("f9")).status_code == 200
    finally:
        app_module.reply_messages = original
    (sent,) = recorder_messages
    assert len(sent) == 2 <= 5
    assert "quickReply" not in sent[0] and "quickReply" in sent[1]


# -- the pictures --------------------------------------------------------------------------


def test_welcome_names_and_url():
    for good in ("welcome-1.0123abcd.jpg", "welcome-5.89abcdef.jpg"):
        assert media.MEDIA_NAME.fullmatch(good)
    for bad in ("welcome-0.0123abcd.jpg", "welcome-6.0123abcd.jpg", "welcome-1.0123abcd.png",
                "welcome-1.0123ABCD.jpg", "welcome-1.jpg"):
        assert not media.MEDIA_NAME.fullmatch(bad)
    assert media.welcome_image_url(1, None) is None
    assert media.welcome_image_url(6, BASE) is None


def test_media_route_serves_welcome_as_jpeg(art, tmp_path, monkeypatch):
    database.configure_database(f"sqlite:///{tmp_path / 'm.db'}")
    monkeypatch.setenv("ENVIRONMENT", "test")
    with TestClient(app_module.app) as client:
        response = client.get("/media/welcome-2.00000002.jpg")
        assert response.status_code == 200 and response.content == JPEG
        assert response.headers["content-type"] == "image/jpeg"
        assert client.get("/media/welcome-2.00000002.png").status_code == 404


def test_committed_pictures_share_one_size_and_stay_small():
    """The real files: same aspect ratio as the cards say, no more than 300 KB each."""

    image = pytest.importorskip("PIL.Image")
    files = sorted(media.MEDIA_DIR.glob("welcome-*.jpg")) if media.MEDIA_DIR.is_dir() else []
    if not files:
        pytest.skip("welcome pictures are not rendered yet")
    assert len(files) == 5 and all(media.MEDIA_NAME.fullmatch(path.name) for path in files)
    width, height = (int(part) for part in WELCOME_HERO_RATIO.split(":"))
    sizes = set()
    for path in files:
        assert path.stat().st_size <= 300 * 1024, path.name
        with image.open(path) as picture:
            sizes.add(picture.size)
            assert picture.format == "JPEG"
    assert len(sizes) == 1
    ((w, h),) = sizes
    assert w * height == h * width
    assert w <= 1024 and h <= 1024  # LINE does not show a Flex image beyond 1024 x 1024 px
