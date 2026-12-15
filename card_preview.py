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
from dashboard import DashboardCategory, GoalProgress, account_card, batch_card, dashboard_carousel, recent_card
from flex import (
    MonthTotal,
    ai_proposal_card,
    compose_card,
    deleted_card,
    notice_button,
    savings_card,
    transaction_card,
)
from media import icon_urls, media_url
import messages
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
    card_reply,
    notice_reply,
    onboarding_usage_reply,
    start_ready_reply,
    welcome_reply,
)
from repository import AccountBalance, DailyTotal, MonthComparison, PeriodTotals, RecordingStreak
from postback import COMPOSE_KEYBOARD_DATA, HELP_TOPICS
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

    yield from _phase4_samples(liff_id=liff_id, base_url=base_url)
    yield from _phase7_samples(liff_id=liff_id, base_url=base_url)


def _phase7_samples(*, liff_id: str, base_url: str | None) -> Iterator[tuple[str, Reply]]:
    """Google Sheets: the link command and the longer Delete All warning."""

    link = notice_button(messages.SHEET_LINK_BUTTON, uri=f"https://liff.line.me/{liff_id}/settings?section=sheets")
    confirm = (notice_button("ยืนยัน", text="ยืนยัน", style="danger"),
               notice_button("ยกเลิก", text="ยกเลิก", style="secondary"))
    yield "p7-link", card_reply(messages.SHEET_LINK_CARD, base_url=base_url, buttons=(link,))
    check = notice_button(messages.SHEET_STOPPED_BUTTON, uri=f"https://liff.line.me/{liff_id}/settings?section=sheets")
    for reason in messages.SHEET_LINK_ERRORS:
        yield f"p7-stopped-{reason}", card_reply(
            messages.card_sheet_stopped(reason), base_url=base_url, buttons=(check,))
    yield "p7-delete-all-confirm", card_reply(
        messages.card_delete_all_confirmation(1250, sheet_linked=True), base_url=base_url, buttons=confirm)


def _phase4_samples(*, liff_id: str, base_url: str | None) -> Iterator[tuple[str, Reply]]:
    """The cards that replaced the text replies (cards plan, phase 4), group by group."""

    icons = icon_urls(base_url)
    tx = {"type": "expense", "amount": Decimal("65.50"), "category": "อาหาร", "note": "ข้าวกะเพรา", "date": DAY}
    confirm = (notice_button("ยืนยัน", text="ยืนยัน", style="danger"),
               notice_button("ยกเลิก", text="ยกเลิก", style="secondary"))
    cancel = (notice_button("ยกเลิก", text="ยกเลิก", style="secondary"),)
    example = notice_button(messages.UNKNOWN_EXAMPLE_BUTTON, data=COMPOSE_KEYBOARD_DATA, fill_in="ข้าว 50")
    help_button = notice_button("ช่วยเหลือ", text="ช่วยเหลือ", style="secondary")

    def card(card_value, **options):
        return card_reply(card_value, base_url=base_url, **options)

    # 1 unreadable
    yield "p4-unknown", card(messages.card_unknown(), buttons=(example, help_button))
    yield "p4-unknown-reason", card(messages.card_unknown("พบจำนวนเงินมากกว่าหนึ่งค่า"), buttons=(example, help_button))
    # 2 follow-up questions
    yield "p4-ask-amount", card(messages.card_pending_prompt(amount=None, description="ข้าว"))
    yield "p4-ask-direction", card(messages.card_pending_prompt(amount=Decimal("50"), description="ข้าว"))
    yield "p4-conflict", card(messages.PENDING_CONFLICT_CARD, buttons=cancel)
    yield "p4-followup", card(messages.INVALID_FOLLOWUP_CARD, buttons=cancel)
    yield "p4-account", card(messages.card_account_prompt("ไม่พบบัญชีชื่อ ส่วนตัว กรุณาเลือกบัญชีจากปุ่มด้านล่าง"))
    # 3 confirmations, cancels, restores and timeouts
    yield "p4-delete-confirm", card(messages.card_delete_confirmation(tx), buttons=confirm)
    yield "p4-delete-all-confirm", card(messages.card_delete_all_confirmation(1250), buttons=confirm)
    for name in ("DELETE_ALL_SUCCESS_CARD", "DELETE_ALL_CANCELLED_CARD", "DELETE_ALL_NO_DATA_CARD",
                 "DELETE_ALL_EXPIRED_CARD", "DELETE_EXPIRED_CARD", "DELETE_CANCELLED_CARD", "DELETE_MISSING_CARD",
                 "DELETE_NOT_CONFIRMED_CARD", "NOTHING_TO_DELETE_CARD", "NOTHING_TO_EDIT_CARD", "UNDO_EXPIRED_CARD",
                 "UNDO_UNAVAILABLE_CARD", "UNDO_COLLISION_CARD", "UNDO_BUTTON_EXPIRED_CARD", "ALREADY_DELETED_CARD",
                 "NOT_DELETED_CARD", "PENDING_CANCELLED_CARD", "RETRY_CARD"):
        yield f"p4-{name.removesuffix('_CARD').lower().replace('_', '-')}", card(getattr(messages, name))
    # 4 savings goal
    goal = {"name": "ซื้อหนังสือ", "due": "1 ม.ค. 70"}
    for name, title, saved, target, pose_name, kind in (
        ("created", "ตั้งเป้าหมายแล้ว", 0, 1500, "savings", "success"),
        ("added", "บันทึกเงินออมแล้ว", 100, 1500, "savings", "success"),
        ("view", "เป้าหมายการออม", 750, 1500, "savings", "info"),
        ("reached", "ถึงเป้าหมายแล้ว", 1500, 1500, "celebrate", "success"),
    ):
        yield f"p4-savings-{name}", Reply(title, flex=savings_card(
            title, goal["name"], saved=Decimal(saved), target=Decimal(target), due=goal["due"], kind=kind,
            pose_url=pose_for(pose_name, base_url), icons=icons))
    yield "p4-savings-none", card(messages.NO_SAVINGS_GOAL_CARD, buttons=(
        notice_button(messages.SAVINGS_EXAMPLE_BUTTON, data=COMPOSE_KEYBOARD_DATA, fill_in=messages.SAVINGS_EXAMPLE),))
    # 5 latest transactions and the batch answer (6, the account card, is "accounts" above)
    rows = [{**tx, "amount": Decimal(str(day * 10)), "date": DAY.replace(day=day),
             "type": "income" if day % 4 == 0 else "expense", "category": "เงินเดือน" if day % 4 == 0 else "อาหาร"}
            for day in range(12, 0, -1)]
    yield "p4-recent", Reply("รายการล่าสุด", flex=recent_card(rows, liff_id, icons))
    yield "p4-recent-empty", card(messages.RECENT_EMPTY_CARD)
    yield "p4-batch", Reply("บันทึกครบ 12 รายการแล้ว", flex=batch_card(rows, liff_id, icons))
    # 7 export
    yield "p4-export", card(messages.EXPORT_READY_CARD, buttons=(
        notice_button(messages.DOWNLOAD_BUTTON, uri="https://example.com/export/" + "A" * 43),))
    yield "p4-export-none", card(messages.EXPORT_NO_DATA_CARD)
    yield "p4-export-unavailable", card(messages.EXPORT_UNAVAILABLE_CARD)
    # 8 suggestions and problem reports
    feedback_example = notice_button(messages.FEEDBACK_EXAMPLE_BUTTON, data=COMPOSE_KEYBOARD_DATA,
                                     fill_in=messages.FEEDBACK_EXAMPLE)
    yield "p4-feedback", card(messages.FEEDBACK_INSTRUCTION_CARD, buttons=(feedback_example,))
    yield "p4-feedback-rating", card(messages.FEEDBACK_INVALID_RATING_CARD, buttons=(feedback_example,))
    yield "p4-feedback-long", card(messages.FEEDBACK_TOO_LONG_CARD)
    yield "p4-feedback-thanks", card(messages.card_feedback_success(5))
    yield "p4-report", card(messages.PROBLEM_INSTRUCTION_CARD)
    yield "p4-report-long", card(messages.PROBLEM_TOO_LONG_CARD)
    yield "p4-report-thanks", card(messages.card_problem_report_success("A1B2C3D4"))
    # 9 help
    yield "p4-help", card(messages.HELP_CARD)
    for topic in HELP_TOPICS:
        yield f"p4-help-{topic}", card(messages.card_help_topic(topic), max_lines=3)
    # 10 a bad line in a batch
    yield "p4-batch-error", card(messages.card_batch_error(3, "ข้าว ห้าสิบ", "รูปแบบจำนวนเงินไม่ถูกต้อง"))


def pose_for(name: str, base_url: str | None) -> str | None:
    return media_url(name, base_url)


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
