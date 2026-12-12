"""Render the SVG icons in this folder to PNG (dev-only, needs Playwright's Chromium).

Usage: python icons/render.py

LINE cards, quick replies and rich menus accept only PNG/JPEG, so the SVG files here are
the source and this writes the chat icons to ``media/icon-<name>.<hash>.png``.
``richmenu/build_images.py`` renders the menu icons straight from the same folder.
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CHAT_SIZE = 96

sys.path.insert(0, str(ROOT))
from media import ICONS, MEDIA_DIR  # noqa: E402


def render(names: list[str], size: int) -> dict[str, bytes]:
    """Each named SVG as a transparent ``size`` x ``size`` PNG."""

    images = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": size, "height": size})
        for name in names:
            svg = (HERE / f"{name}.svg").read_text(encoding="utf-8")
            page.set_content(f"<style>body{{margin:0}}svg{{display:block;width:{size}px;height:{size}px}}</style>{svg}")
            images[name] = page.screenshot(omit_background=True)
        browser.close()
    return images


def main() -> None:
    for name, data in render(list(ICONS), CHAT_SIZE).items():
        path = MEDIA_DIR / f"icon-{name}.{hashlib.sha256(data).hexdigest()[:8]}.png"
        for old in MEDIA_DIR.glob(f"icon-{name}.*.png"):
            old.unlink()
        path.write_bytes(data)
        print(f"{path.name}: {len(data)} bytes")


if __name__ == "__main__":
    main()
