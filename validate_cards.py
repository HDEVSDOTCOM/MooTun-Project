"""Validate the AI Flex cards with LINE without sending a chat message.

Run with `python validate_cards.py`. Credentials come from the process environment only.
Status codes are printed in order: consent, typical proposal, maximum-size proposal.
"""

from __future__ import annotations

import os
from datetime import date, time
from decimal import Decimal
from typing import Iterator

import httpx

from ai_parser import Proposal
from flex import ai_consent_card, ai_proposal_card
from messages import AI_CONSENT_LINES, AI_FREE_TIER_NOTICE, AI_CONSENT_TITLE, AI_PROPOSAL_TITLE, format_amount
from replies import Reply
from webapp_edit import MAX_DESCRIPTION

VALIDATE_REPLY_URL = "https://api.line.me/v2/bot/message/validate/reply"


def _card_replies(liff_id: str) -> Iterator[Reply]:
    # The free-tier variant is the longest one.
    yield Reply("\n".join((AI_CONSENT_TITLE, *AI_CONSENT_LINES, AI_FREE_TIER_NOTICE)),
                flex=ai_consent_card(notice=AI_FREE_TIER_NOTICE))
    proposals = (
        Proposal("expense", Decimal("65.50"), 6_550, "อาหาร", "ข้าวกะเพรา",
                 date(2026, 11, 20), None),
        Proposal("expense", Decimal("999999999.99"), 99_999_999_999, "อาหาร",
                 ("ค่าอาหารและเครื่องดื่ม " * MAX_DESCRIPTION)[:MAX_DESCRIPTION].rstrip().ljust(MAX_DESCRIPTION, "ก"),
                 date(2026, 11, 20), time(23, 59)),
    )
    for digit, proposal in enumerate(proposals, start=1):
        alt = f"{AI_PROPOSAL_TITLE}\nรายจ่าย {format_amount(proposal.amount)} บาท · {proposal.category}"
        card = ai_proposal_card(proposal, action_id=str(digit) * 32, liff_id=liff_id)
        yield Reply(alt, flex=card)


def main(*, transport: httpx.BaseTransport | None = None) -> int:
    token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
    if not token:
        print("NOT TRIED: no token")
        return 0

    # Use a syntactically valid sample when LIFF is unset so the Edit URI is always checked.
    liff_id = os.environ.get("MINIAPP_DEVELOPING_LIFF_ID", "").strip() or "1234567890-AbCdEf12"
    failed = False
    with httpx.Client(transport=transport, timeout=10.0, follow_redirects=False, trust_env=False) as client:
        for reply in _card_replies(liff_id):
            try:
                response = client.post(
                    VALIDATE_REPLY_URL,
                    headers={"Authorization": f"Bearer {token}"},
                    json={"messages": reply.to_messages()},
                )
            except (httpx.HTTPError, UnicodeError):
                # Request errors may contain credential material; no HTTP status was received.
                failed = True
                continue
            print(response.status_code)
            failed |= response.status_code != 200
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
