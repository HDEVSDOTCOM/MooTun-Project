"""Rich menu definitions (pure data). See plan/active/phase2b_rich_menu_spec.md."""

from __future__ import annotations

import os
import re
from pathlib import Path

from postback import COMPOSE_DATA

CANVAS = (2500, 1686)

# Same env var app.py / webapp_auth.py read, so the rich menu, the flex cards and
# the mini app always point at the same LIFF app. The default is the Developing
# Mini App used by the owner, kept only for environments that set nothing.
DEFAULT_LIFF_ID = "2011960945-14GtwIlx"


def liff_id() -> str:
    """Return the configured LIFF ID, falling back to the Developing Mini App."""
    return os.environ.get("MINIAPP_DEVELOPING_LIFF_ID", "").strip() or DEFAULT_LIFF_ID


def tripfund_liff_id() -> str | None:
    """LIFF ID of TripFund, the group trip app on the same LINE bot; None when not linked."""
    value = os.environ.get("TRIPFUND_LIFF_ID", "").strip()
    return value if re.fullmatch(r"[0-9]+-[A-Za-z0-9_-]+", value) else None


LIFF_ID = liff_id()
NAME_PREFIX = "mootoon-"
ALIASES = {"page1": "mootoon-page1", "page2": "mootoon-page2"}
CHAT_BAR_TEXT = "เมนู"

_ASSETS = Path(__file__).resolve().parent / "richmenu"
IMAGE_PATHS = {"page1": _ASSETS / "page1.jpg", "page2": _ASSETS / "page2.jpg"}

# (x, y, width, height). Tile bounds from the owner art scaled by 2500/1527,
# gaps split at midpoints so the areas tile the whole canvas.
AREAS = {
    "BIG": (0, 0, 1375, 1067),
    "WIDE": (0, 1067, 1375, 619),
    "R1A": (1375, 0, 563, 539),
    "R1B": (1938, 0, 562, 539),
    "R2A": (1375, 539, 563, 520),
    "R2B": (1938, 539, 562, 520),
    "R3A": (1375, 1059, 563, 627),
    "R3B": (1938, 1059, 562, 627),
}
# With TripFund linked, page 1's wide tile gives its right side to the TripFund button.
TRIPFUND_AREAS = {
    "WIDE": (0, 1067, 790, 619),
    "TRIPFUND": (790, 1067, 585, 619),
}
TRIPFUND_IMAGE_PATH = _ASSETS / "page1-tripfund.jpg"


def page_areas(page: str) -> dict[str, tuple[int, int, int, int]]:
    """Tap areas of ``page``; page 1 has one more when TripFund is linked."""
    if page == "page1" and tripfund_liff_id():
        return {**AREAS, **TRIPFUND_AREAS}
    return AREAS


def image_paths() -> dict[str, Path]:
    """The art matching ``page_areas``."""
    if tripfund_liff_id():
        return {**IMAGE_PATHS, "page1": TRIPFUND_IMAGE_PATH}
    return IMAGE_PATHS


def _message(label: str, text: str) -> dict:
    return {"type": "message", "label": label, "text": text}


def _liff(label: str, tab: str, query: str = "", *, active_liff_id: str | None = None) -> dict:
    resolved = active_liff_id if active_liff_id is not None else liff_id()
    uri = f"https://liff.line.me/{resolved}/{tab}" + (f"?{query}" if query else "")
    return {"type": "uri", "label": label, "uri": uri}


def _keyboard(label: str, data: str, fill_in: str | None = None) -> dict:
    action = {"type": "postback", "label": label, "data": f"richmenu={data}", "inputOption": "openKeyboard"}
    if fill_in is not None:
        action["fillInText"] = fill_in
    return action


def _postback(label: str, data: str) -> dict:
    return {"type": "postback", "label": label, "data": data}


def _switch(label: str, page: str) -> dict:
    return {"type": "richmenuswitch", "label": label, "richMenuAliasId": ALIASES[page], "data": f"richmenu={page}"}


def build_pages(active_liff_id: str | None = None) -> dict[str, dict[str, dict]]:
    """Build both rich menu pages using the current LIFF ID (or an explicit override)."""
    resolved = active_liff_id if active_liff_id is not None else liff_id()
    return {
        "page1": {
            # As in the ref: the bot answers with the "จดเลย" card, whose button opens the keyboard.
            "BIG": _postback("จดรายรับรายจ่าย", COMPOSE_DATA),
            "WIDE": _switch("เพิ่มเติม", "page2"),
            "R1A": _liff("สรุป", "summary", active_liff_id=resolved),
            "R1B": _liff("วิเคราะห์", "analysis", active_liff_id=resolved),
            # Until budgets exist (Phase 2D), open analysis with the category card first.
            "R2A": _liff("หมวด/งบ", "analysis", "section=categories", active_liff_id=resolved),
            "R2B": _liff("รายการ", "transactions", active_liff_id=resolved),
            "R3A": _liff("ตั้งค่า", "settings", active_liff_id=resolved),
            "R3B": _message("Help", "ช่วยเหลือ"),
        },
        "page2": {
            "BIG": _liff("เป้าหมายการออม", "savings", active_liff_id=resolved),
            "WIDE": _switch("กลับหน้าแรก", "page1"),
            "R1A": _keyboard("สร้างเป้า", "goal", "ตั้งเป้า "),
            "R1B": _keyboard("ออม", "save", "ออม "),
            "R2A": _message("ลบล่าสุด", "ลบล่าสุด"),
            "R2B": _message("ส่งออกข้อมูล", "ส่งออกข้อมูล"),
            "R3A": _keyboard("เสนอแนะ", "feedback", "เสนอแนะ "),
            "R3B": _message("สรุปในแชท", "สรุปเดือนนี้"),
        },
    }


# Keys follow AREAS order. Message texts must stay valid parser commands (test_richmenu.py).
PAGES = build_pages(LIFF_ID)


def build_richmenu(page: str) -> dict:
    """Return the LINE rich menu object for ``page`` (raises KeyError if unknown)."""
    actions = build_pages()[page]
    if page == "page1" and (trip_id := tripfund_liff_id()):
        actions["TRIPFUND"] = {"type": "uri", "label": "หารค่าทริปกลุ่ม", "uri": f"https://liff.line.me/{trip_id}"}
    width, height = CANVAS
    return {
        "size": {"width": width, "height": height},
        "selected": True,
        "name": ALIASES[page],
        "chatBarText": CHAT_BAR_TEXT,
        "areas": [
            {"bounds": {"x": x, "y": y, "width": w, "height": h}, "action": actions[name]}
            for name, (x, y, w, h) in page_areas(page).items()
        ],
    }
