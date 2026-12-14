import json

import httpx
import pytest

from validate_cards import main
from webapp_edit import MAX_DESCRIPTION


def test_no_token_does_not_contact_line(monkeypatch, capsys):
    monkeypatch.delenv("LINE_CHANNEL_ACCESS_TOKEN", raising=False)

    def unexpected(request):
        pytest.fail("no token must mean no HTTP call")

    assert main(transport=httpx.MockTransport(unexpected)) == 0
    assert capsys.readouterr() == ("NOT TRIED: no token\n", "")


@pytest.mark.parametrize("status", [200, 400, 307])
def test_only_status_codes_and_only_validation_requests(monkeypatch, capsys, status):
    token = "fake-token-never-print"
    monkeypatch.setenv("LINE_CHANNEL_ACCESS_TOKEN", token)
    monkeypatch.delenv("MINIAPP_DEVELOPING_LIFF_ID", raising=False)
    messages = []

    def validate(request):
        assert request.method == "POST"
        assert str(request.url) == "https://api.line.me/v2/bot/message/validate/reply"
        assert request.headers["Authorization"] == f"Bearer {token}"
        body = json.loads(request.content)
        assert set(body) == {"messages"}
        message, = body["messages"]
        assert message["type"] == "flex"
        assert token.encode() not in request.content
        messages.append(message)
        return httpx.Response(status, text=token, headers={"Location": "https://example.test/"})

    assert main(transport=httpx.MockTransport(validate)) == (status != 200)
    assert len(messages) == 6
    consent, typical, maximum, _receipt, accounts, account_receipt = [message["contents"] for message in messages]
    assert [item["action"]["data"] for item in consent["footer"]["contents"]] == ["a=aic&v=1", "a=aic&v=0"]
    assert typical["body"]["contents"][0]["text"] == "รายจ่าย 65.5 บาท"
    assert "999,999,999.99" in maximum["body"]["contents"][0]["text"]
    assert len(maximum["body"]["contents"][2]["text"].removeprefix("รายการ: ")) == MAX_DESCRIPTION
    assert maximum["body"]["contents"][3]["text"].endswith("23:59")
    assert [item["action"]["type"] for item in maximum["footer"]["contents"]] == ["postback", "uri", "postback"]
    assert accounts["header"]["contents"][0]["text"] == "บัญชี"
    assert any(block.get("text") == "บัญชี · เงินเก็บ" for block in account_receipt["body"]["contents"])
    assert capsys.readouterr() == (f"{status}\n" * 6, "")


def test_transport_error_does_not_print_exception(monkeypatch, capsys):
    token = "fake-error-token"
    monkeypatch.setenv("LINE_CHANNEL_ACCESS_TOKEN", token)

    def timed_out(request):
        raise httpx.ReadTimeout(token, request=request)

    assert main(transport=httpx.MockTransport(timed_out)) == 1
    assert capsys.readouterr() == ("", "")
