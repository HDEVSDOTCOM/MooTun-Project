"""Chat artwork served from /media: owner-supplied pig poses for card headers, plus
small quick-reply icons (``icon-<name>``) for chips whose label has no room for an emoji."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

MEDIA_DIR = Path(__file__).resolve().parent / "media"
POSES: Final = ("record", "edit", "delete", "restore")
ICONS: Final = ("lock",)
MEDIA_NAME = re.compile(r"(?:pig-(?:record|edit|delete|restore)|icon-(?:lock))\.[0-9a-f]{8}\.png")
# A pose without its own file borrows another one.
_FALLBACK: Final = {"restore": "record"}


def _file_for(stem: str) -> str | None:
    if not MEDIA_DIR.is_dir():
        return None
    names = sorted(
        path.name for path in MEDIA_DIR.glob(f"{stem}.*.png") if MEDIA_NAME.fullmatch(path.name)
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
    """Absolute HTTPS URL for a quick-reply icon, or None when the file or base URL is missing."""

    if not base_url or icon not in ICONS:
        return None
    return _url(base_url, _file_for(f"icon-{icon}"))
