import json

import httpx
import pytest

from card_preview import PUSH_URL, VALIDATE_REPLY_URL, main, samples
from webapp_edit import MAX_DESCRIPTION

BASE = "https://mootun.example"
NAMES = [name for name, _ in samples(liff_id="1-a", base_url=None)]
# A sample may be several messages (the welcome greeting, then its carousel); a push counts each one.
MESSAGE_COUNT = sum(len(reply.to_messages()) for _, reply in samples(liff_id="1-a", base_url=None))


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in ("LINE_CHANNEL_ACCESS_TOKEN", "OWNER_LINE_USER_ID", "MINIAPP_DEVELOPING_LIFF_ID",
                 "PUBLIC_BASE_URL", "RENDER_EXTERNAL_URL"):
        monkeypatch.delenv(name, raising=False)


def unexpected(request):
    pytest.fail("no HTTP call expected")


@pytest.mark.parametrize("flags", [["--validate"], ["--push"], ["--validate", "--push"]])
def test_no_token_does_not_contact_line(capsys, flags):
    assert main(flags, transport=httpx.MockTransport(unexpected)) == 0
    assert capsys.readouterr() == ("NOT TRIED: no token\n", "")


def test_listing_and_dump_need_no_token(tmp_path, capsys):
    assert main([], transport=httpx.MockTransport(unexpected)) == 0
    assert capsys.readouterr().out.splitlines() == NAMES
    path = tmp_path / "cards.json"
    assert main(["--dump", str(path)], transport=httpx.MockTransport(unexpected)) == 0
    dumped = json.loads(path.read_text(encoding="utf-8"))
    assert list(dumped) == NAMES
    assert "/media/" not in path.read_text(encoding="utf-8")  # no base URL: no pictures


@pytest.mark.parametrize("status", [200, 400, 307])
def test_validate_sends_every_sample_and_never_prints_the_token(monkeypatch, capsys, status):
    token = "fake-token-never-print"
    monkeypatch.setenv("LINE_CHANNEL_ACCESS_TOKEN", token)
    contents = []

    def validate(request):
        assert request.method == "POST"
        assert str(request.url) == VALIDATE_REPLY_URL
        assert request.headers["Authorization"] == f"Bearer {token}"
        body = json.loads(request.content)
        assert set(body) == {"messages"}
        assert 1 <= len(body["messages"]) <= 5
        for message in body["messages"]:
            assert message["type"] == "flex" and 0 < len(message["altText"]) <= 400
        assert token.encode() not in request.content
        contents.append(body["messages"][-1]["contents"])
        return httpx.Response(status, json={"message": token}, headers={"Location": "https://example.test/"})

    assert main(["--validate"], transport=httpx.MockTransport(validate)) == (status != 200)
    out = capsys.readouterr()
    assert token not in out.out + out.err
    assert [line.split()[:2] for line in out.out.splitlines()] == [[name, str(status)] for name in NAMES]
    maximum = contents[NAMES.index("ai-proposal-max")]
    assert "999,999,999.99" in maximum["body"]["contents"][0]["text"]
    assert len(maximum["body"]["contents"][2]["text"].removeprefix("รายการ: ")) == MAX_DESCRIPTION
    assert maximum["body"]["contents"][3]["text"].endswith("23:59")
    assert [item["action"]["type"] for item in maximum["footer"]["contents"]] == ["postback", "uri", "postback"]


def test_transport_error_does_not_print_exception(monkeypatch, capsys):
    token = "fake-error-token"
    monkeypatch.setenv("LINE_CHANNEL_ACCESS_TOKEN", token)

    def timed_out(request):
        raise httpx.ReadTimeout(token, request=request)

    assert main(["--validate", "--only", "notice-ask"], transport=httpx.MockTransport(timed_out)) == 1
    assert capsys.readouterr() == ("notice-ask no response\n", "")


def test_push_without_an_owner_id_sends_nothing(monkeypatch, capsys):
    monkeypatch.setenv("LINE_CHANNEL_ACCESS_TOKEN", "t")
    assert main(["--push"], transport=httpx.MockTransport(unexpected)) == 0
    assert capsys.readouterr().out == "NOT PUSHED: no OWNER_LINE_USER_ID\n"


def test_push_batches_five_messages_and_never_prints_the_owner(monkeypatch, capsys):
    monkeypatch.setenv("LINE_CHANNEL_ACCESS_TOKEN", "t")
    monkeypatch.setenv("OWNER_LINE_USER_ID", "U-owner-secret")
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE)
    batches = []

    def push(request):
        assert str(request.url) == PUSH_URL
        body = json.loads(request.content)
        assert body["to"] == "U-owner-secret"
        batches.append(body["messages"])
        return httpx.Response(200)

    assert main(["--push", "--only", "notice-"], transport=httpx.MockTransport(push)) == 0
    assert [len(batch) for batch in batches] == [5]
    assert BASE in json.dumps(batches)
    out = capsys.readouterr().out
    # No LIFF ID is set here, so the push says its Mini App links are only samples.
    assert "U-owner-secret" not in out and out == (
        "no MINIAPP_DEVELOPING_LIFF_ID: Mini App links in these cards will not open\npush 1-5 200\n")
    batches.clear()
    assert main(["--push"], transport=httpx.MockTransport(push)) == 0
    assert [len(batch) for batch in batches] == [5] * (MESSAGE_COUNT // 5) + ([MESSAGE_COUNT % 5] if MESSAGE_COUNT % 5 else [])


def test_a_refused_card_stops_the_push(monkeypatch, capsys):
    monkeypatch.setenv("LINE_CHANNEL_ACCESS_TOKEN", "t")
    monkeypatch.setenv("OWNER_LINE_USER_ID", "U-owner")

    def refuse(request):
        assert str(request.url) == VALIDATE_REPLY_URL
        return httpx.Response(400, json={"details": [{"property": "messages[0]"}]})

    assert main(["--validate", "--push", "--only", "compose"], transport=httpx.MockTransport(refuse)) == 1
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("compose 400 ") and "messages[0]" in lines[0]
    assert lines[1] == "NOT PUSHED: validation failed"
