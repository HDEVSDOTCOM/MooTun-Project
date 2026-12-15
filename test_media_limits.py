"""Every file in media/ stays inside LINE's Flex image limits (Messaging API reference, image component):
JPEG or PNG, at most 1024 x 1024 px; 1 MB or less avoids display delays. Pose files are owner artwork at
512 x 512 and at most 200 KB (plan/active/cards_everywhere_goal_prompts.md, "ท่าหมู")."""

from __future__ import annotations

import pytest

import media

Image = pytest.importorskip("PIL.Image")
FILES = [p for p in sorted(media.MEDIA_DIR.glob("*")) if p.name != ".gitkeep"] if media.MEDIA_DIR.is_dir() else []

pytestmark = pytest.mark.skipif(not FILES, reason="media/ is not populated")


def test_every_media_file_has_a_served_name():
    assert [path.name for path in FILES if not media.MEDIA_NAME.fullmatch(path.name)] == []


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.name)
def test_file_is_inside_line_image_limits(path):
    assert path.stat().st_size <= 1024 * 1024
    with Image.open(path) as picture:
        assert picture.format == ("JPEG" if path.suffix == ".jpg" else "PNG")
        assert picture.width <= 1024 and picture.height <= 1024
        assert not getattr(picture, "is_animated", False)  # animated Flex images need `animated` and <= 300 KB


@pytest.mark.parametrize("pose", media.POSES)
def test_every_pose_has_its_own_file(pose):
    (path,) = sorted(media.MEDIA_DIR.glob(f"pig-{pose}.*.png"))
    assert path.stat().st_size <= 200 * 1024
    with Image.open(path) as picture:
        assert picture.size == (512, 512) and picture.mode == "RGBA"
    assert media.media_url(pose, "https://example.test").endswith(f"/media/{path.name}")
