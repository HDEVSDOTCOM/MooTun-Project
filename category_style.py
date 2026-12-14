"""Allowed category styles shared by the API, cards and Mini App."""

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
