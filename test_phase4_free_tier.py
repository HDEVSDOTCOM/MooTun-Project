import pytest

import ai_parser
import app as app_module
from messages import AI_FREE_TIER_NOTICE

GEMINI = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"


@pytest.mark.parametrize("base, paid, warned", [
    (GEMINI, "", True), (GEMINI, "on", False), ("", "", False),
])
def test_consent_card_warns_only_on_the_free_gemini_tier(monkeypatch, base, paid, warned):
    monkeypatch.setenv("AI_BASE_URL", base)
    monkeypatch.setenv("AI_PAID_TIER", paid)
    assert ai_parser.is_free_tier() is warned
    reply = app_module._ai_consent_reply()
    assert (AI_FREE_TIER_NOTICE in reply.text) is warned
    assert (AI_FREE_TIER_NOTICE in str(reply.flex)) is warned
