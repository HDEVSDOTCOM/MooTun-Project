"""Chat artwork served from /media: owner-supplied pig poses for card headers, small icons
(``icon-<name>``, drawn as SVG in ``icons/``) for card titles, card buttons and quick-reply
chips, and the welcome carousel's pictures (``welcome-<n>``, JPEG, made by ``welcome_images.py``)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

MEDIA_DIR = Path(__file__).resolve().parent / "media"
POSES: Final = (
    "record", "edit", "delete", "restore",
    # Event cards (plan/active/cards_everywhere_goal_prompts.md, "ท่าหมู").
    "wave", "ready", "ai", "confused", "ask", "warn", "oops", "summary", "savings", "celebrate",
    "help", "privacy",
)
ICONS: Final = (
    "done", "pencil", "restore", "delete",        # card titles
    "bulb", "warn",                               # notice card titles
    "btn-edit", "btn-delete", "btn-undo",         # card buttons
    "expense", "income", "chart", "lock", "help",  # Help chips
    "category-food", "category-transport", "category-housing", "category-bills", "category-education",
    "category-health", "category-shopping", "category-entertainment", "category-other", "category-salary",
    "category-sales", "category-freelance", "category-received", "category-other-income",
    # Extra icons a user can pick for their own categories (category_style.ICON_KEYS).
    "category-coffee", "category-pets", "category-gifts", "category-games", "category-clothes",
    "category-phone", "category-fitness", "category-travel", "category-music", "category-beauty",
    "category-groceries", "category-family",
)
WELCOME_COUNT: Final = 5
MEDIA_NAME = re.compile(
    rf"(?:(?:pig-(?:{'|'.join(POSES)})|icon-(?:{'|'.join(ICONS)}))\.[0-9a-f]{{8}}\.png"
    rf"|welcome-[1-{WELCOME_COUNT}]\.[0-9a-f]{{8}}\.jpg)"
)
# A pose without its own file borrows another one.
_FALLBACK: Final = {
    "restore": "record", "wave": "record", "ready": "record", "ai": "record", "summary": "record",
    "savings": "record", "celebrate": "record", "confused": "edit", "ask": "edit", "help": "edit",
    "privacy": "edit", "warn": "delete", "oops": "delete",
}


def _file_for(stem: str, suffix: str = "png") -> str | None:
    if not MEDIA_DIR.is_dir():
        return None
    names = sorted(
        path.name for path in MEDIA_DIR.glob(f"{stem}.*.{suffix}") if MEDIA_NAME.fullmatch(path.name)
    )
    return names[0] if names else None


def _url(base_url: str, name: str | None) -> str | None:
    return f"{base_url.rstrip('/')}/media/{name}" if name else None


def media_url(pose: str, base_url: str | None) -> str | None:
    """Absolute HTTPS URL for a pose, or None when artwork or base URL is missing."""

    if not base_url or pose not in POSES:
        return None
    name = _file_for(f"pig-{pose}") or (_file_for(f"pig-{_FALLBACK[pose]}") if pose in _FALLBACK else None)
    return _url(base_url, name)


def icon_url(icon: str, base_url: str | None) -> str | None:
    """Absolute HTTPS URL for a chat icon, or None when the file or base URL is missing."""

    if not base_url or icon not in ICONS:
        return None
    return _url(base_url, _file_for(f"icon-{icon}"))


def icon_urls(base_url: str | None) -> dict[str, str]:
    """Every chat icon that can be served, by name."""

    return {name: url for name in ICONS if (url := icon_url(name, base_url))}


def welcome_image_url(number: int, base_url: str | None) -> str | None:
    """Absolute HTTPS URL of welcome card ``number`` (1-5), or None when the file or base URL is missing."""

    if not base_url or not 1 <= number <= WELCOME_COUNT:
        return None
    return _url(base_url, _file_for(f"welcome-{number}", "jpg"))
