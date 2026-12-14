"""Phase 4 Part B core: ai_parser payload, validator, money gate and HTTP call.

Every test uses a fake client. Nothing here calls the real Anthropic API.
"""

from __future__ import annotations

import inspect
import json
import logging
import secrets
import time
from datetime import date, datetime, time as dtime
from decimal import Decimal

import httpx
import pytest

import ai_parser
from messages import AI_CONSENT_LINES
from taxonomy import categories

NOW = datetime(2026, 12, 14, 12, 0)  # treated as Asia/Bangkok
TODAY = date(2026, 12, 14)


def _good(**overrides):
    result = {
        "status": "ok",
        "transaction_type": "expense",
        "amount": "120.50",
        "category": categories("expense")[0],
        "description": "ข้าวมันไก่",
        "occurred_on": "2026-12-13",
        "occurred_time": "12:30",
    }
    result.update(overrides)
    return result


def _api_body(tool_input) -> bytes:
    return json.dumps(
        {
            "id": "msg_test",
            "type": "message",
            "role": "assistant",
            "stop_reason": "tool_use",
            "content": [
                {"type": "tool_use", "id": "toolu_1", "name": ai_parser.TOOL_NAME, "input": tool_input}
            ],
        },
        ensure_ascii=False,
    ).encode()


class FakeResponse:
    def __init__(self, status_code: int, content: bytes):
        self.status_code = status_code
        self.content = content


class FakeClient:
    def __init__(self, *, status=200, content=None, delay=0.0, exc=None):
        self.status = status
        self.content = content if content is not None else _api_body(_good())
        self.delay = delay
        self.exc = exc
        self.calls: list[dict] = []

    def post(self, url, *, headers, json, timeout):  # noqa: A002 - httpx signature
        self.calls.append({"url": url, "headers": dict(headers), "json": json, "timeout": timeout})
        if self.delay:
            time.sleep(self.delay)
        if self.exc is not None:
            raise self.exc
        return FakeResponse(self.status, self.content)


# --------------------------------------------------------------------- payload


def test_build_payload_has_no_user_id_parameter():
    params = list(inspect.signature(ai_parser.build_payload).parameters)
    assert params == ["text", "today_thai", "categories", "account_names"]


def test_payload_never_contains_a_line_user_id():
    for _ in range(50):
        line_id = "U" + secrets.token_hex(16)
        payload = ai_parser.build_payload(
            "จ่ายค่าข้าว 50", ai_parser.thai_today(NOW), ai_parser.category_lists()
        )
        dumped = json.dumps(payload, ensure_ascii=False)
        assert line_id not in dumped
        assert line_id.lower() not in dumped.lower()
        assert line_id[1:] not in dumped


def test_payload_contents_are_only_text_date_and_categories():
    payload = ai_parser.build_payload("ข้าวมันไก่ห้าสิบบาท 50", ai_parser.thai_today(NOW), ai_parser.category_lists())
    assert set(payload) == {"model", "max_tokens", "temperature", "system", "tools", "tool_choice", "messages"}
    assert payload["model"] == ai_parser.MODEL_ID == "claude-haiku-4-5"
    assert payload["tool_choice"] == {"type": "tool", "name": ai_parser.TOOL_NAME}
    assert len(payload["messages"]) == 1
    content = payload["messages"][0]["content"]
    assert "ข้าวมันไก่ห้าสิบบาท 50" in content
    assert "2026-12-14" in content and "2569" in content
    for name in categories("expense") + categories("income"):
        assert name in content


def test_build_payload_rejects_empty_or_oversized_text():
    with pytest.raises(ValueError):
        ai_parser.build_payload("   ", "x", ai_parser.category_lists())
    with pytest.raises(ValueError):
        ai_parser.build_payload("ก" * (ai_parser.MAX_TEXT_CHARS + 1), "x", ai_parser.category_lists())


def test_thai_today_uses_bangkok_and_buddhist_era():
    assert ai_parser.thai_today(TODAY) == "วันจันทร์ที่ 14 ธันวาคม พ.ศ. 2569 (2026-12-14)"


# ------------------------------------------------------------------- validator


def test_valid_result_becomes_a_proposal_in_satang():
    proposal = ai_parser.validate_result(_good(), NOW)
    assert proposal is not None
    assert proposal.transaction_type == "expense"
    assert proposal.amount == Decimal("120.50")
    assert proposal.amount_satang == 12050
    assert proposal.occurred_on == date(2026, 12, 13)
    assert proposal.occurred_time == dtime(12, 30)
    assert proposal.description == "ข้าวมันไก่"


def test_missing_date_means_today_and_missing_time_means_none():
    proposal = ai_parser.validate_result(_good(occurred_on=None, occurred_time=None, description=None), NOW)
    assert proposal is not None
    assert proposal.occurred_on == TODAY
    assert proposal.occurred_time is None
    assert proposal.description is None


def test_income_category_must_match_income_list():
    income = categories("income")[0]
    assert ai_parser.validate_result(_good(transaction_type="income", category=income), NOW) is not None
    assert ai_parser.validate_result(_good(transaction_type="income"), NOW) is None


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "not json {",
        b"\xff\xfe",
        "[]",
        [],
        42,
        {},
        {"status": "ok"},
        _good(extra="x"),
        _good(amount=120.5),
        _good(amount=120),
        _good(amount=None),
        _good(transaction_type=None),
        _good(category=None),
        _good(description=12),
        _good(occurred_on=20261213),
        _good(status="maybe"),
    ],
)
def test_malformed_results_are_rejected(raw):
    assert ai_parser.validate_result(raw, NOW) is None


def test_valid_json_string_is_accepted():
    assert ai_parser.validate_result(json.dumps(_good(), ensure_ascii=False), NOW) is not None


@pytest.mark.parametrize("kind", ["transfer", "EXPENSE", "รายจ่าย", "", "savings"])
def test_wrong_transaction_type_is_rejected(kind):
    assert ai_parser.validate_result(_good(transaction_type=kind), NOW) is None


@pytest.mark.parametrize("category", ["ของขวัญ", "food", "", " " + categories("expense")[0], "อื่น ๆ"])
def test_unknown_category_is_rejected(category):
    assert ai_parser.validate_result(_good(category=category), NOW) is None


@pytest.mark.parametrize(
    "amount",
    ["1e9", "1E3", "1000000000", "9999999999.99", "12.345", "-50", "-0.01", "0", "0.00", "NaN",
     "nan", "Infinity", "inf", "", "   ", "50 บาท", "฿50", "1,20", "12.", ".5", "0x10", "50/2"],
)
def test_bad_amounts_are_rejected(amount):
    assert ai_parser.validate_result(_good(amount=amount), NOW) is None


@pytest.mark.parametrize(
    ("amount", "satang"),
    [("999999999.99", 99_999_999_999), ("1,200.50", 120050), ("0.01", 1), ("๑๒๐", 12000)],
)
def test_good_amount_edges(amount, satang):
    proposal = ai_parser.validate_result(_good(amount=amount), NOW)
    assert proposal is not None and proposal.amount_satang == satang


@pytest.mark.parametrize(
    "occurred_on",
    ["2026-12-15", "2027-01-01", "1999-12-31", "2026-02-30", "14/12/2569", "2026-1-5", "", "เมื่อวาน"],
)
def test_bad_dates_are_rejected(occurred_on):
    assert ai_parser.validate_result(_good(occurred_on=occurred_on), NOW) is None


def test_date_range_matches_parse_occurred_on():
    assert ai_parser.validate_result(_good(occurred_on="2000-01-01"), NOW) is not None
    assert ai_parser.validate_result(_good(occurred_on="2026-12-14"), NOW) is not None


@pytest.mark.parametrize("occurred_time", ["25:00", "9:30", "12:60", "14.30", "บ่าย 2", "", 1430])
def test_bad_times_are_rejected(occurred_time):
    assert ai_parser.validate_result(_good(occurred_time=occurred_time), NOW) is None


@pytest.mark.parametrize(
    "raw",
    [
        {"status": "ไม่แน่ใจ"},
        _good(status="ไม่แน่ใจ"),
        _good(category="ไม่แน่ใจ"),
        _good(amount="ไม่แน่ใจ"),
        _good(transaction_type="ไม่แน่ใจ"),
    ],
)
def test_unsure_sentinel_yields_no_proposal(raw):
    assert ai_parser.validate_result(raw, NOW) is None


def test_unsafe_or_oversized_description_is_rejected():
    assert ai_parser.validate_result(_good(description="ข้าว\x00"), NOW) is None
    assert ai_parser.validate_result(_good(description="ก" * 501), NOW) is None


# ------------------------------------------------------------------ money gate


@pytest.mark.parametrize(
    "text",
    ["ข้าว 50", "จ่ายค่าเช่า 3,500 บาท", "ค่ารถ 12.50", "ซื้อของ๕๐", "ข้าว 50 บ่าย 2",
     "14:30 ข้าว 50", "โอนให้แม่ 2000"],
)
def test_likely_money_number_true(text):
    assert ai_parser.likely_money_number(text) is True


@pytest.mark.parametrize(
    "text",
    ["บ่าย 2", "14:30", "ตี 1", "นัด 8 โมง", "2 ทุ่ม", "0812345678", "2 คน", "สวัสดีครับ",
     "12/12/2569", "3 ชั่วโมง", "เวลา 14.30", "", "   ", "ห้อง 302", "1234567890", "0"],
)
def test_likely_money_number_false(text):
    assert ai_parser.likely_money_number(text) is False


def test_is_candidate_caps_length():
    assert ai_parser.is_candidate("ข้าว 50")
    assert not ai_parser.is_candidate("ข้าว 50 " + "ก" * ai_parser.MAX_TEXT_CHARS)


# --------------------------------------------------------------------- env


def test_kill_switch_and_key(monkeypatch):
    monkeypatch.delenv("AI_PARSER_ENABLED", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert not ai_parser.ai_enabled() and not ai_parser.ai_key_present() and not ai_parser.ai_available()
    for value in ("off", "true", "1", "yes", "onn"):
        monkeypatch.setenv("AI_PARSER_ENABLED", value)
        assert not ai_parser.ai_enabled()
    monkeypatch.setenv("AI_PARSER_ENABLED", " ON ")
    assert ai_parser.ai_enabled()
    assert not ai_parser.ai_available()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "   ")
    assert not ai_parser.ai_key_present()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    assert ai_parser.ai_available()


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("10", 7.0), ("7.5", 7.0), ("7", 7.0), ("2.5", 2.5), ("abc", 7.0), ("0", 7.0), ("-1", 7.0),
     ("nan", 7.0), ("inf", 7.0), (None, 7.0), (True, 7.0), (9, 7.0), (1, 1.0)],
)
def test_deadline_clamp(raw, expected):
    assert ai_parser.clamp_timeout(raw) == expected


def test_timeout_env(monkeypatch):
    monkeypatch.delenv("AI_TIMEOUT_SECONDS", raising=False)
    assert ai_parser.timeout_seconds() == 7.0
    monkeypatch.setenv("AI_TIMEOUT_SECONDS", "30")
    assert ai_parser.timeout_seconds() == 7.0
    monkeypatch.setenv("AI_TIMEOUT_SECONDS", "1.5")
    assert ai_parser.timeout_seconds() == 1.5


def test_limit_env(monkeypatch):
    monkeypatch.delenv("AI_DAILY_LIMIT_PER_USER", raising=False)
    monkeypatch.delenv("AI_MONTHLY_LIMIT_GLOBAL", raising=False)
    assert ai_parser.daily_limit_per_user() == 20
    assert ai_parser.monthly_limit_global() == ai_parser.DEFAULT_MONTHLY_LIMIT_GLOBAL
    monkeypatch.setenv("AI_DAILY_LIMIT_PER_USER", "5")
    assert ai_parser.daily_limit_per_user() == 5
    for bad in ("0", "-3", "abc", "๕", "1e3"):
        monkeypatch.setenv("AI_DAILY_LIMIT_PER_USER", bad)
        assert ai_parser.daily_limit_per_user() == 20


# ------------------------------------------------------------------ HTTP call


def _payload():
    return ai_parser.build_payload("ข้าว 50", ai_parser.thai_today(NOW), ai_parser.category_lists())


def test_call_model_success_sends_key_only_in_header():
    client = FakeClient()
    result = ai_parser.call_model(_payload(), client=client, timeout=1, api_key="sk-secret-123")
    assert result.outcome == "ok"
    assert result.tool_input == _good()
    assert len(client.calls) == 1
    call = client.calls[0]
    assert call["url"] == ai_parser.API_URL
    assert call["headers"]["x-api-key"] == "sk-secret-123"
    assert call["headers"]["anthropic-version"] == "2023-06-01"
    assert "sk-secret-123" not in json.dumps(call["json"], ensure_ascii=False)


def test_call_model_without_key_sends_nothing(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    client = FakeClient()
    result = ai_parser.call_model(_payload(), client=client, timeout=1)
    assert result.outcome == "no_key"
    assert client.calls == []


def test_call_model_timeout_is_bounded_and_single_attempt():
    client = FakeClient(delay=0.6)
    started = time.monotonic()
    result = ai_parser.call_model(_payload(), client=client, timeout=0.05, api_key="k")
    elapsed = time.monotonic() - started
    assert result.outcome == "timeout"
    assert result.tool_input is None
    assert elapsed < 0.5
    time.sleep(0.7)  # let the worker finish
    assert len(client.calls) == 1


def test_httpx_timeout_exception_is_a_timeout():
    client = FakeClient(exc=httpx.ReadTimeout("slow"))
    result = ai_parser.call_model(_payload(), client=client, timeout=1, api_key="k")
    assert result.outcome == "timeout" and len(client.calls) == 1


@pytest.mark.parametrize("status", [400, 401, 429, 500, 529])
def test_http_errors_fail_without_retry(status):
    client = FakeClient(status=status, content=b'{"type":"error"}')
    result = ai_parser.call_model(_payload(), client=client, timeout=1, api_key="k")
    assert result.outcome == "http_error"
    assert len(client.calls) == 1


def test_network_error_fails_without_retry():
    client = FakeClient(exc=httpx.ConnectError("down"))
    result = ai_parser.call_model(_payload(), client=client, timeout=1, api_key="k")
    assert result.outcome == "network_error" and len(client.calls) == 1


@pytest.mark.parametrize(
    "content",
    [
        b"not json",
        b"{}",
        json.dumps({"content": [{"type": "text", "text": "50 baht"}]}).encode(),
        json.dumps({"content": [{"type": "tool_use", "name": "other", "input": {}}]}).encode(),
        json.dumps({"content": [{"type": "tool_use", "name": ai_parser.TOOL_NAME, "input": "x"}]}).encode(),
    ],
    ids=["not-json", "empty", "text-only", "other-tool", "input-not-object"],
)
def test_malformed_api_bodies(content):
    result = ai_parser.call_model(_payload(), client=FakeClient(content=content), timeout=1, api_key="k")
    assert result.outcome == "malformed" and result.tool_input is None


def test_oversized_api_body_is_rejected():
    content = b"{" + b" " * (ai_parser.MAX_RESPONSE_BYTES + 1) + b"}"
    result = ai_parser.call_model(_payload(), client=FakeClient(content=content), timeout=1, api_key="k")
    assert result.outcome == "malformed"


# ------------------------------------------------------------------- propose


def test_propose_end_to_end_with_fake_client():
    proposal = ai_parser.propose("ข้าวมันไก่ 120.50 เมื่อวาน", NOW, client=FakeClient(), timeout=1, api_key="k")
    assert proposal is not None and proposal.amount_satang == 12050


def test_propose_does_not_call_when_no_money_number():
    client = FakeClient()
    assert ai_parser.propose("นัดเจอกันบ่าย 2", NOW, client=client, timeout=1, api_key="k") is None
    assert client.calls == []


@pytest.mark.parametrize(
    "tool_input",
    [_good(category="ไม่มีหมวดนี้"), _good(amount="1000000000"), _good(amount="12.345"), {"status": "ไม่แน่ใจ"}],
)
def test_propose_rejects_bad_ai_output(tool_input):
    client = FakeClient(content=_api_body(tool_input))
    assert ai_parser.propose("ข้าว 50", NOW, client=client, timeout=1, api_key="k") is None


def test_propose_timeout_returns_none():
    client = FakeClient(delay=0.5)
    assert ai_parser.propose("ข้าว 50", NOW, client=client, timeout=0.05, api_key="k") is None


def test_logs_hold_no_message_reply_or_key(caplog):
    message_marker = "ข้อความลับXYZ"
    reply_marker = "คำตอบลับQRS"
    key = "sk-ant-secret-key-777"
    client = FakeClient(content=_api_body(_good(description=reply_marker)))
    with caplog.at_level(logging.DEBUG):
        proposal = ai_parser.propose(f"{message_marker} 50", NOW, client=client, timeout=1, api_key=key)
        ai_parser.propose(f"{message_marker} 60", NOW, client=FakeClient(status=500), timeout=1, api_key=key)
    assert proposal is not None and proposal.description == reply_marker
    records = [r for r in caplog.records if r.name.startswith("mootoon.ai_parser")]
    assert len(records) == 2
    for record in caplog.records:
        rendered = record.getMessage() + repr(record.args)
        for marker in (message_marker, reply_marker, key, "ข้าวมันไก่"):
            assert marker not in rendered
    assert "result=pass" in records[0].getMessage() and "duration_ms=" in records[0].getMessage()
    assert "result=fail" in records[1].getMessage() and "outcome=http_error" in records[1].getMessage()


def test_parser_module_does_not_import_ai_parser():
    import parser as rules_parser

    source = inspect.getsource(rules_parser)
    assert "ai_parser" not in source
    assert "anthropic" not in source.lower()


# ------------------------------------------------------------- other providers


@pytest.mark.parametrize("base,expected", [
    (None, "https://api.anthropic.com/v1/messages"),
    ("https://api.maxplus-ai.cc", "https://api.maxplus-ai.cc/v1/messages"),
    ("https://api.maxplus-ai.cc/v1/", "https://api.maxplus-ai.cc/v1/messages"),
    ("http://api.maxplus-ai.cc", None),
    ("https://api.maxplus-ai.cc/x?", None),
    ("https://api.maxplus-ai.cc/x#", None),
    ("https://user@api.maxplus-ai.cc", None),
    ("https://api.maxplus-ai.cc?x=1", None),
    ("https://api.maxplus-ai.cc:abc", None),
    ("api.maxplus-ai.cc", None),
])
def test_base_url(monkeypatch, base, expected):
    monkeypatch.setenv("AI_PARSER_ENABLED", "on")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setenv("AI_API_KEY", "ccsk-test")
    if base is not None:
        monkeypatch.setenv("AI_BASE_URL", base)
    assert ai_parser.api_url() == expected
    assert ai_parser.ai_available() is (expected is not None)


def test_other_provider_gets_the_call(monkeypatch):
    monkeypatch.setenv("AI_BASE_URL", "https://api.maxplus-ai.cc")
    monkeypatch.setenv("AI_MODEL", "claude-sonnet-5")
    seen = []

    class Client:
        def post(self, url, *, headers, json, timeout):
            seen.append((url, headers["x-api-key"], json))
            raise RuntimeError("stop here")

    payload = ai_parser.build_payload("ข้าว 50", ai_parser.thai_today(), ai_parser.category_lists())
    ai_parser.call_model(payload, client=Client(), api_key="ccsk-test")
    url, key, sent = seen[0]
    assert (url, key) == ("https://api.maxplus-ai.cc/v1/messages", "ccsk-test")
    assert sent["model"] == "claude-sonnet-5" and "temperature" not in sent
    assert "บริการ AI ภายนอก" in AI_CONSENT_LINES[0]
    assert not any("Anthropic" in line or "maxplus" in line for line in AI_CONSENT_LINES)


def test_bad_base_url_never_calls_anyone(monkeypatch):
    monkeypatch.setenv("AI_BASE_URL", "http://insecure.example")
    result = ai_parser.call_model({}, client=None, api_key="ccsk-test")
    assert result.outcome == "bad_base_url"


def test_chat_completions_shape(monkeypatch):
    url = "https://api.maxplus-ai.cc/aws-quick/v1/chat/completions"
    monkeypatch.setenv("AI_BASE_URL", url + "/")
    monkeypatch.setenv("AI_MODEL", "some-model")
    assert ai_parser.api_url() == url
    arguments = {"status": "ok", "transaction_type": "expense", "amount": "50",
                 "category": ai_parser.category_lists()["expense"][0]}
    call = {"function": {"name": ai_parser.TOOL_NAME, "arguments": json.dumps(arguments)}}
    seen = []

    class Response:
        status_code = 200
        content = json.dumps({"choices": [{"message": {"tool_calls": [call]}}]}).encode()

    class Client:
        def post(self, target, *, headers, json, timeout):
            seen.append((target, headers, json))
            return Response()

    proposal = ai_parser.propose("ข้าว 50", client=Client(), api_key="ccsk-test")
    assert proposal is not None and proposal.amount_satang == 5000
    target, headers, sent = seen[0]
    assert target == url
    assert headers["authorization"] == "Bearer ccsk-test" and "x-api-key" not in headers
    assert [m["role"] for m in sent["messages"]] == ["system", "user"]
    assert sent["tool_choice"]["function"]["name"] == ai_parser.TOOL_NAME
    assert "system" not in sent and "temperature" not in sent


@pytest.mark.parametrize("body", [
    None, {}, {"choices": []}, {"choices": [{"message": {"content": "hi"}}]},
    {"choices": [{"message": {"tool_calls": [{"function": {"name": "other", "arguments": "{}"}}]}}]},
    {"choices": [{"message": {"tool_calls": [{"function": {"name": "record_transaction", "arguments": "["}}]}}]},
])
def test_chat_completions_rejects_other_answers(body):
    assert ai_parser.extract_function_arguments(body) is None


def test_custom_server_never_gets_the_anthropic_key(monkeypatch):
    monkeypatch.setenv("AI_PARSER_ENABLED", "on")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-anthropic")
    monkeypatch.setenv("AI_BASE_URL", "https://api.maxplus-ai.cc")
    assert ai_parser.api_key() == "" and ai_parser.ai_available() is False
    assert ai_parser.call_model({}).outcome == "no_key"
    monkeypatch.setenv("AI_API_KEY", "ccsk-test")
    assert ai_parser.api_key() == "ccsk-test" and ai_parser.ai_available() is True
    monkeypatch.delenv("AI_BASE_URL")
    assert ai_parser.api_key() == "sk-anthropic"
