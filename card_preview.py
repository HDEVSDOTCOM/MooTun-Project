"""Dev only: a sample of every chat card, checked with LINE or sent to the owner's chat.

    python card_preview.py              list the samples
    python card_preview.py --validate   LINE's validate/reply for each card (sends nothing)
    python card_preview.py --push       send them to OWNER_LINE_USER_ID
    python card_preview.py --dump FILE  write the message objects as JSON

``--only PREFIX`` limits any of these to the sample names that start with it. The token, the
owner's user ID and the media base URL come from the environment (or ``.env``); neither the
token nor the ID is ever printed. ``--push`` uses the account's monthly push quota.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import date, time
from decimal import Decimal
from pathlib import Path
from typing import Iterator

import httpx
from dotenv import load_dotenv

from ai_parser import Proposal
from dashboard import DashboardCategory, GoalProgress, account_card, dashboard_carousel
from flex import (
    MonthTotal,
    ai_proposal_card,
    compose_card,
    deleted_card,
    notice_button,
    transaction_card,
)
from media import icon_urls, media_url
from messages import (
    AI_CANCELLED,
    AI_CONSENT_DECLINED,
    AI_CONSENT_GRANTED,
    AI_EXPIRED,
    AI_LIMIT_NOTICE,
    AI_PROPOSAL_TITLE,
    format_amount,
)
from replies import (
    Reply,
    ai_consent_reply,
    ai_notice_reply,
    notice_reply,
    onboarding_usage_reply,
    start_ready_reply,
    welcome_reply,
)
from repository import AccountBalance, DailyTotal, MonthComparison, PeriodTotals, RecordingStreak
from webapp_edit import MAX_DESCRIPTION

VALIDATE_REPLY_URL = "https://api.line.me/v2/bot/message/validate/reply"
PUSH_URL = "https://api.line.me/v2/bot/message/push"
# Messages in one push request, LINE's maximum. They count once against the push quota.
PUSH_BATCH = 5
# Used when nothing is configured: LINE's validator never fetches a sample LIFF ID or host.
SAMPLE_LIFF_ID = "1234567890-AbCdEf12"
SAMPLE_BASE_URL = "https://example.com"
DAY = date(2026, 11, 20)


def samples(*, liff_id: str, base_url: str | None) -> Iterator[tuple[str, Reply]]:
    """Every card template by name. ``base_url`` None builds them without pictures."""

    icons = icon_urls(base_url)

    def pose(name: str) -> str | None:
        return media_url(name, base_url)

    # Notice cards, one per kind: no button, one, two, and a long title with small print.
    yield "notice-success", notice_reply(
        "success", "เปิดใช้งานเรียบร้อยแล้ว", ["กรุณาส่งข้อความเพื่อเริ่มใช้งาน"], pose="ready", base_url=base_url)
    yield "notice-info", notice_reply(
        "info", "ข้อแนะนำ", ["บันทึกรายการย้อนหลังได้", 'โดยพิมพ์ "เมื่อวาน" ต่อท้ายรายการ'], pose="help", base_url=base_url,
        link=("อ่านรายละเอียด", f"https://liff.line.me/{liff_id}/settings"))
    yield "notice-ask", notice_reply(
        "ask", "เป็นรายรับหรือรายจ่าย", ["ข้าว 50 บาท"], pose="ask", base_url=base_url,
        buttons=(notice_button("รายจ่าย", text="รายจ่าย"),
                 notice_button("รายรับ", text="รายรับ", style="secondary")))
    yield "notice-warn", notice_reply(
        "warn", "ยืนยันการลบข้อมูลทั้งหมด", ["ข้อมูลจำนวน 120 รายการจะถูกลบถาวร", "และไม่สามารถกู้คืนได้"], pose="warn", base_url=base_url,
        buttons=(notice_button("ลบทั้งหมด", text="ยืนยัน", style="danger"),
                 notice_button("ยกเลิก", text="ยกเลิก", style="secondary")))
    yield "notice-oops", notice_reply(
        "oops", "ระบบเกิดการขัดข้อง", ["กรุณาลองทำรายการใหม่อีกครั้ง"], pose="oops", base_url=base_url,
        buttons=(notice_button("บันทึกรายการ", data="a=compose"),), footnote="รายการเดิมยังอยู่ครบถ้วน")

    yield "start-ready", start_ready_reply(base_url=base_url)
    yield "welcome", welcome_reply(base_url=base_url, liff_id=liff_id)
    yield "welcome-no-liff", welcome_reply(base_url=base_url, liff_id=None)
    yield "onboarding-usage", onboarding_usage_reply(base_url=base_url)
    yield "compose", Reply("กรุณาพิมพ์รายการ", flex=compose_card())

    tx = {"id": 1, "type": "expense", "amount": Decimal("65.50"), "category": "อาหาร",
          "note": "ข้าวกะเพรา", "date": DAY}
    total = MonthTotal(6_550, 13_100)
    for variant, image in (("record", "record"), ("edit", "edit"), ("restore", "restore")):
        before = {**tx, "amount": Decimal("50")} if variant == "edit" else None
        yield f"receipt-{variant}", Reply(f"การ์ด {variant}", flex=transaction_card(
            variant, tx, total, liff_id=liff_id, image_url=pose(image), before=before, icons=icons))
    yield "receipt-delete", Reply("ลบสำเร็จ", flex=deleted_card(
        tx, total, action_id="0" * 32, image_url=pose("delete"), icons=icons))
    category = "กาแฟร้านโปรด"
    yield "receipt-custom-category", Reply(f"บันทึกสำเร็จ · {category}", flex=transaction_card(
        "record", {**tx, "category": category, "note": "ลาเต้"}, MonthTotal(6_550, 6_550), liff_id=liff_id,
        image_url=pose("record"), icons=icons, styles={"expense": {category: ("coffee", "violet")}}))
    yield "receipt-account", Reply("บันทึกสำเร็จ · เงินเก็บ", flex=transaction_card(
        "record", {**tx, "type": "income", "category": "เงินได้รับ", "account_route": "เงินเก็บ"},
        MonthTotal(6_550, 6_550), liff_id=liff_id, image_url=pose("record"), icons=icons))

    accounts = [
        AccountBalance(None, "บัญชีหลัก", "cash", "other", "violet", 0, True, False, 0, 50_000),
        AccountBalance(1, "เงินเก็บ", "savings", "received", "teal", 0, False, False, 1, 20_000),
        AccountBalance(2, "บัตรเครดิต", "debt", "bills", "slate", 0, False, False, 2, -5_000),
    ]
    yield "accounts", Reply("ยอดบัญชี", flex=account_card(accounts, liff_id))
    yield "summary", Reply("สรุปเดือนนี้", flex=dashboard_carousel(
        month="เดือนพฤศจิกายน 2569", income=1_200_000, expense=456_700,
        comparison=MonthComparison(PeriodTotals(1_200_000, 456_700), PeriodTotals(1_000_000, 500_000)),
        categories=[DashboardCategory("อาหาร", 300_000, "expense"), DashboardCategory("เดินทาง", 156_700, "expense")],
        streak=RecordingStreak(5, DAY), salutation="สวัสดีตอนเย็น", advice=("บันทึกต่อเนื่องครบ 5 วันแล้ว",),
        goal=GoalProgress("ทริปปลายปี", 150_000, 500_000, date(2027, 1, 1)),
        daily=tuple(DailyTotal(DAY.replace(day=day), expense_satang=day * 1_000) for day in range(1, 31)),
        today=DAY, liff_id=liff_id, icons=icons, accounts=accounts))

    yield "ai-consent", ai_consent_reply(base_url=base_url, liff_id=liff_id, free_tier=False)
    # The free-tier variant is the longest one.
    yield "ai-consent-free", ai_consent_reply(base_url=base_url, liff_id=liff_id, free_tier=True)
    for name, notice in (("ai-granted", AI_CONSENT_GRANTED), ("ai-declined", AI_CONSENT_DECLINED),
                         ("ai-cancelled", AI_CANCELLED), ("ai-expired", AI_EXPIRED), ("ai-limit", AI_LIMIT_NOTICE)):
        yield name, ai_notice_reply(notice, base_url=base_url)
    proposals = (
        ("ai-proposal", Proposal("expense", Decimal("65.50"), 6_550, "อาหาร", "ข้าวกะเพรา", DAY, None)),
        ("ai-proposal-max", Proposal(
            "expense", Decimal("999999999.99"), 99_999_999_999, "อาหาร",
            ("ค่าอาหารและเครื่องดื่ม " * MAX_DESCRIPTION)[:MAX_DESCRIPTION].rstrip().ljust(MAX_DESCRIPTION, "ก"),
            DAY, time(23, 59))),
    )
    for digit, (name, proposal) in enumerate(proposals, start=1):
        alt = f"{AI_PROPOSAL_TITLE}\nรายจ่าย {format_amount(proposal.amount)} บาท · {proposal.category}"
        yield name, Reply(alt, flex=ai_proposal_card(proposal, action_id=str(digit) * 32, liff_id=liff_id,
                                                     pose_url=pose("ai"), icons=icons))


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def _failure(response: httpx.Response, *secrets: str) -> str:
    """LINE's own explanation of a refusal, with the credentials blanked out."""

    try:
        body = response.json()
        text = json.dumps({key: body[key] for key in ("message", "details") if key in body}, ensure_ascii=False)
    except (ValueError, TypeError):
        return ""
    for secret in secrets:
        if secret:
            text = text.replace(secret, "***")
    return "" if text == "{}" else f" {text}"


def _post(client: httpx.Client, url: str, token: str, payload: dict) -> httpx.Response | None:
    try:
        return client.post(url, headers={"Authorization": f"Bearer {token}"}, json=payload)
    except (httpx.HTTPError, UnicodeError):
        # Request errors may contain credential material; no HTTP status was received.
        return None


def main(argv: list[str] | None = None, *, transport: httpx.BaseTransport | None = None) -> int:
    args = argparse.ArgumentParser(description="Sample every chat card.")
    args.add_argument("--validate", action="store_true", help="check each card with LINE (sends nothing)")
    args.add_argument("--push", action="store_true", help="send the cards to OWNER_LINE_USER_ID")
    args.add_argument("--dump", metavar="FILE", help="write the message objects as JSON")
    args.add_argument("--only", default="", metavar="PREFIX", help="only samples whose name starts with this")
    args.add_argument("--base-url", default="", help="where /media is served (default: PUBLIC_BASE_URL)")
    options = args.parse_args(argv)

    liff_id = _env("MINIAPP_DEVELOPING_LIFF_ID") or SAMPLE_LIFF_ID
    base = options.base_url or _env("PUBLIC_BASE_URL") or _env("RENDER_EXTERNAL_URL")

    def chosen(base_url: str | None) -> list[tuple[str, Reply]]:
        return [(name, reply) for name, reply in samples(liff_id=liff_id, base_url=base_url)
                if name.startswith(options.only)]

    if options.dump:
        messages = {name: reply.to_messages() for name, reply in chosen(base or None)}
        Path(options.dump).write_text(json.dumps(messages, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"wrote {len(messages)} samples")
    if not (options.validate or options.push):
        if not options.dump:
            print("\n".join(name for name, _ in chosen(base or None)))
        return 0

    token = _env("LINE_CHANNEL_ACCESS_TOKEN")
    if not token:
        print("NOT TRIED: no token")
        return 0

    failed = False
    with httpx.Client(transport=transport, timeout=10.0, follow_redirects=False, trust_env=False) as client:
        if options.validate:
            # A placeholder host keeps the image parts in the checked object.
            for name, reply in chosen(base or SAMPLE_BASE_URL):
                response = _post(client, VALIDATE_REPLY_URL, token, {"messages": reply.to_messages()})
                if response is None:
                    failed = True
                    print(f"{name} no response")
                    continue
                ok = response.status_code == 200
                failed |= not ok
                print(f"{name} {response.status_code}{'' if ok else _failure(response, token)}")
        if options.push:
            owner = _env("OWNER_LINE_USER_ID")
            if not owner:
                print("NOT PUSHED: no OWNER_LINE_USER_ID")
            elif failed:
                print("NOT PUSHED: validation failed")
            else:
                if not base:
                    print("no base URL: the cards are sent without pictures")
                if liff_id == SAMPLE_LIFF_ID:
                    print("no MINIAPP_DEVELOPING_LIFF_ID: Mini App links in these cards will not open")
                messages = [message for _, reply in chosen(base or None) for message in reply.to_messages()]
                for start in range(0, len(messages), PUSH_BATCH):
                    batch = messages[start:start + PUSH_BATCH]
                    response = _post(client, PUSH_URL, token, {"to": owner, "messages": batch})
                    ok = response is not None and response.status_code == 200
                    failed |= not ok
                    status = "no response" if response is None else response.status_code
                    detail = "" if ok or response is None else _failure(response, token, owner)
                    print(f"push {start + 1}-{start + len(batch)} {status}{detail}")
                    if not ok:
                        break
    return int(failed)


if __name__ == "__main__":
    load_dotenv()
    raise SystemExit(main())
