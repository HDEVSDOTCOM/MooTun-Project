"""Offline tests for the optional Anthropic benchmark."""

import json

import httpx
import pytest

import ai_parser
from benchmarks import evaluate_parser as benchmark


TX = {"kind": "transaction", "type": "expense", "amount_satang": 5000,
      "category": "อาหาร", "occurred_on": "2026-11-19"}
ABSTAIN = {"kind": "abstain"}
VALID = {"status": "ok", "transaction_type": "expense", "amount": "50",
         "category": "อาหาร", "occurred_on": "2026-11-19"}


class FakeClient:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.payloads = []

    def post(self, url, *, headers, json, timeout):
        self.payloads.append(json)
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        if isinstance(response, bytes):
            return httpx.Response(200, content=response)
        if isinstance(response, int):
            return httpx.Response(response)
        return httpx.Response(200, json={"content": [
            {"type": "tool_use", "name": ai_parser.TOOL_NAME, "input": response},
        ]})


@pytest.fixture
def corpus():
    def item(text, expected=ABSTAIN):
        return {"text": text, "expected": expected}

    return {"reference_date": "2026-11-20", "items": [
        item("ข้าว 50", {**TX, "occurred_on": "2026-11-20"}),  # already resolved
        item("ฟู่ 50", {"kind": "incomplete", "amount_satang": 5000}),
        item("hello"),  # unresolved but has no likely money
        item("เมื่อวานเสียไป 50 บาทกับกาแฟ", TX),
        item("ไม่ได้จ่าย 50"),
        item("พรุ่งนี้ซื้อข้าว 50"),
        item("จะจ่าย 60"),
        item("ไม่ซื้อกาแฟ 70"),
        item("ข้าว 40 ข้าว 80"),
        item("ไม่ได้จ่าย 90"),
    ]}


def test_ai_runs_rules_first_and_scores_against_gold(corpus, monkeypatch, capsys):
    fake = FakeClient([
        VALID,
        VALID,  # valid structure, but an incorrect proposal for a decoy
        {**VALID, "category": "invalid"},
        httpx.ReadTimeout("not displayed"),
        b"this malformed reply must not be displayed",
        {"status": ai_parser.UNSURE},
        503,
    ])
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-secret")
    monkeypatch.setattr(benchmark, "load_corpus", lambda path: corpus)
    assert benchmark.main(["--ai", "--json", "--repeat", "3"], ai_client=fake) == 0
    output = capsys.readouterr().out
    assert json.loads(output) == {
        "unresolved": 8, "unresolved_gold_single_transactions": 1,
        "eligible": 7, "attempted": 7, "proposed": 2, "correct": 1,
        "correct_pct_of_attempted": 100 / 7, "correct_pct_of_unresolved": 12.5,
        "unsure": 1, "invalid": 2, "timeouts": 1, "errors": 1,
    }
    assert len(fake.payloads) == 7
    context = fake.payloads[0]["messages"][0]["content"]
    assert "2026-11-20" in context
    assert "<message>\nเมื่อวานเสียไป 50 บาทกับกาแฟ\n</message>" in context
    assert "fake-secret" not in json.dumps(fake.payloads)
    assert "fake-secret" not in output


def test_ai_limit_caps_calls_but_counts_all_unresolved(corpus, monkeypatch, capsys):
    fake = FakeClient([VALID])
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-secret")
    monkeypatch.setattr(benchmark, "load_corpus", lambda path: corpus)
    assert benchmark.main(["--ai", "--ai-limit", "1"], ai_client=fake) == 0
    output = capsys.readouterr().out
    assert "AI proposed CORRECT (% of unresolved)" in output
    assert "12.50% (1/8)" in output
    assert "100.00% (1/1)" in output
    assert len(fake.payloads) == 1


def test_ai_zero_limit_does_not_call(corpus):
    fake = FakeClient([])
    report = benchmark.evaluate_ai(corpus, api_key="fake-secret", limit=0, client=fake)
    assert report["attempted"] == 0
    assert report["correct_pct_of_attempted"] is None
    assert report["correct_pct_of_unresolved"] == 0
    assert not fake.payloads


def test_ai_without_key_skips_before_loading_any_corpus(monkeypatch, capsys):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert benchmark.main(["--ai", "--corpus", "nonexistent.json"]) == 0
    assert capsys.readouterr().out == "AI mode skipped: no ANTHROPIC_API_KEY\n"


@pytest.mark.parametrize("args", [["--ai-limit", "1"], ["--ai", "--ai-limit", "-1"]])
def test_ai_limit_rejects_invalid_usage(args):
    with pytest.raises(SystemExit) as error:
        benchmark.main(args)
    assert error.value.code == 2
