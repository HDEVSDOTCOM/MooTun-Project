"""Allowed category styles shared by the API, cards and Mini App."""

from collections.abc import Mapping
from typing import Final

CategoryStyles = Mapping[str, Mapping[str, tuple[str, str]]]

DEFAULT_STYLE = {
    "อาหาร": ("food", "orange"),
    "เดินทาง": ("transport", "blue"),
    "ที่พัก": ("housing", "teal"),
    "บิลและบริการ": ("bills", "slate"),
    "การศึกษา": ("education", "indigo"),
    "สุขภาพ": ("health", "cyan"),
    "ชอปปิง": ("shopping", "violet"),
    "บันเทิง": ("entertainment", "amber"),
    "อื่นๆ": ("other", "grey"),
    "เงินเดือน": ("salary", "green"),
    "ขายของ": ("sales", "teal"),
    "งานพิเศษ": ("freelance", "blue"),
    "เงินได้รับ": ("received", "green"),
    "รายรับอื่นๆ": ("other-income", "grey"),
}

ICON_KEYS = (
    *(icon for icon, _hue in DEFAULT_STYLE.values()),
    "coffee", "pets", "gifts", "games", "clothes", "phone",
    "fitness", "travel", "music", "beauty", "groceries", "family",
)
HUE_KEYS = ("orange", "blue", "teal", "slate", "indigo", "cyan", "violet", "amber", "grey", "green")
FALLBACK_STYLE: Final = ("other", "grey")

# LINE cards render on light backgrounds; these match the Mini App's light hue tokens.
CHAT_HUE_COLORS: Final = {
    "orange": "#A84A16", "blue": "#245DB8", "teal": "#16716F", "slate": "#4B6177",
    "indigo": "#5547B7", "cyan": "#176C88", "violet": "#7E419D", "amber": "#8D5B0D",
    "grey": "#66616C", "green": "#216A40",
}


def resolve_category_style(name: str, kind: str, styles: CategoryStyles | None) -> tuple[str, str]:
    if styles is not None and name in styles.get(kind, {}):
        return styles[kind][name]
    return DEFAULT_STYLE.get(name, FALLBACK_STYLE)
