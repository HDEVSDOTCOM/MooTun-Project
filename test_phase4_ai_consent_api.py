"""LIFF settings and read-only proposal handoff."""
from datetime import timedelta

import pytest

import webapp_routes as routes
from repository import AI_PROPOSAL_TTL, create_ai_proposal
from test_phase4_ai_storage import FakeProposal
from test_webapp import A, B, NOW, TOKEN_B, headers, web  # noqa: F401

CONSENT = "/api/me/ai-consent"
PROPOSALS = "/api/me/ai-proposals"


def test_settings_owner_and_revocation(web, monkeypatch):
    client, _, _ = web
    monkeypatch.setenv("AI_PARSER_ENABLED", "on")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-test-key")
    undecided = {"enabled": True, "provider": "api.anthropic.com", "consented": None, "decided_at": None}
    assert client.get(CONSENT, headers=headers()).json() == undecided
    enabled = client.put(CONSENT, headers=headers(), json={"consented": True})
    assert enabled.status_code == 200
    assert enabled.json() == {**undecided, "consented": True, "decided_at": routes.bangkok_timestamp(NOW)}
    assert client.get(CONSENT, headers=headers()).json() == enabled.json()
    assert client.get(CONSENT, headers=headers(TOKEN_B)).json() == undecided
    monkeypatch.setenv("AI_PARSER_ENABLED", "off")
    assert client.get(CONSENT, headers=headers()).json() == {**enabled.json(), "enabled": False}
    revoked = client.put(CONSENT, headers=headers(), json={"consented": False})
    assert revoked.json() == {**enabled.json(), "enabled": False, "consented": False}
    monkeypatch.setenv("AI_PARSER_ENABLED", "on")
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert client.get(CONSENT, headers=headers()).json() == revoked.json()


@pytest.mark.parametrize("body,field", [({}, "body"), ({"consented": True, "line_user_id": B}, "body"),
                                        ({"consented": "true"}, "consented"), ({"consented": 1}, "consented"),
                                        ({"consented": None}, "consented")])
def test_exact_boolean_body(web, body, field):
    client, _, _ = web
    response = client.put(CONSENT, headers=headers(), json=body)
    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_FIELD"
    assert response.json()["field"] == field
    assert client.get(CONSENT, headers=headers()).json()["consented"] is None


def test_rejects_missing_auth_query_and_oversized_body(web):
    client, _, _ = web
    assert client.get(CONSENT).status_code == 401
    assert client.put(CONSENT, json={"consented": True}).status_code == 401
    for method in ("GET", "PUT"):
        assert client.request(method, f"{CONSENT}?user_id={B}", headers=headers()).status_code == 400
    response = client.put(CONSENT, headers={**headers(), "Content-Type": "application/json"},
                          content=b" " * (routes.MAX_BODY_BYTES + 1))
    assert response.status_code == 422
    assert response.json()["code"] == "INVALID_FIELD"
    assert response.json()["field"] == "body"
    assert client.get(CONSENT, headers=headers()).json()["consented"] is None


def test_proposal_prefill_is_owner_scoped_and_does_not_consume(web, monkeypatch):
    client, _, _ = web
    action = create_ai_proposal(A, FakeProposal(), now=NOW)
    assert action is not None
    path = f"{PROPOSALS}/{action.action_id}"
    expected = {"transaction_type": "expense", "amount_baht": "85.50", "category": "อาหาร",
                "description": "ข้าวมันไก่", "occurred_on": "2026-12-14", "occurred_time": "12:30"}
    assert client.get(path).status_code == 401
    assert client.get(path, headers=headers(TOKEN_B)).status_code == 404
    assert client.get(path + "?unused=1", headers=headers()).status_code == 400
    assert client.get(f"{PROPOSALS}/invalid", headers=headers()).status_code == 422
    for _ in range(2):
        response = client.get(path, headers=headers())
        assert response.status_code == 200
        assert response.json() == expected
    monkeypatch.setattr(routes, "utc_now", lambda: NOW + AI_PROPOSAL_TTL)
    assert client.get(path, headers=headers()).status_code == 404
    monkeypatch.setattr(routes, "utc_now", lambda: NOW + timedelta(seconds=1))
    assert client.get(path, headers=headers()).json() == expected


def test_yes_does_not_follow_a_new_provider_but_no_does(web, monkeypatch):
    client, _, _ = web
    client.put(CONSENT, headers=headers(), json={"consented": True})
    monkeypatch.setenv("AI_BASE_URL", "https://api.maxplus-ai.cc")
    moved = client.get(CONSENT, headers=headers()).json()
    assert (moved["provider"], moved["consented"], moved["decided_at"]) == ("api.maxplus-ai.cc", None, None)
    client.put(CONSENT, headers=headers(), json={"consented": True})
    assert client.get(CONSENT, headers=headers()).json()["consented"] is True
    client.put(CONSENT, headers=headers(), json={"consented": False})
    monkeypatch.delenv("AI_BASE_URL")
    assert client.get(CONSENT, headers=headers()).json()["consented"] is False
