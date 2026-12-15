"""Render the five welcome-carousel pictures (dev-only, needs Playwright's Chromium).

    python welcome_images.py            write media/welcome-<n>.<hash>.jpg for n = 1..5
    python welcome_images.py --only 3   just that one
    python welcome_images.py --sheet F  also write a contact sheet PNG to F (to look at all five)

Each picture is a brand-pink background, a phone mock that draws our chat (or the Mini App) with
HTML/CSS, and the pig in the pose that fits the topic. No heading text goes in the picture: the
card's heading and line are Flex text. Pillow has no raqm, so stacked Thai vowels would render
broken; Chromium shapes Thai correctly, which is why this renders HTML like ``icons/render.py``.
All five share one size (``flex.WELCOME_HERO_RATIO``), fit LINE's 1024 px image limit and stay under ``MAX_BYTES``.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from media import MEDIA_DIR, WELCOME_COUNT, _file_for  # noqa: E402

WIDTH, HEIGHT = 1040, 676  # layout size in CSS px, 20:13 like flex.WELCOME_HERO_RATIO
OUT_WIDTH, OUT_HEIGHT = 1000, 650  # saved size: LINE shows at most 1024x1024 px, still exactly 20:13
MAX_BYTES = 300 * 1024
# Card number -> pig pose (plan/active/cards_everywhere_goal_prompts.md, "การ์ดต้อนรับ").
POSES = {1: "record", 2: "edit", 3: "summary", 4: "ai", 5: "ready"}

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{width:%(w)dpx;height:%(h)dpx;overflow:hidden;position:relative;
  font-family:"Noto Sans Thai","Leelawadee UI","Tahoma","Segoe UI",sans-serif;color:#2B1A22;
  background:radial-gradient(120%% 120%% at 12%% 0%%,#F0449A 0%%,#D81B72 48%%,#A80F57 100%%)}
.ring{position:absolute;border-radius:50%%;background:rgba(255,255,255,.09)}
.dot{position:absolute;border-radius:50%%;background:rgba(255,255,255,.55)}
.phone{position:absolute;left:372px;top:46px;width:352px;height:760px;border-radius:50px;background:#17141a;
  padding:11px;box-shadow:0 30px 60px rgba(70,0,35,.45)}
.screen{width:100%%;height:100%%;border-radius:40px;overflow:hidden;background:#B9CBE6;position:relative}
.bar{height:62px;background:#fff;display:flex;align-items:flex-end;padding:0 16px 10px;gap:10px;
  font-weight:700;font-size:19px}
.bar i{display:block;width:12px;height:12px;border-left:3px solid #2B1A22;border-bottom:3px solid #2B1A22;
  transform:rotate(45deg);margin:0 4px 6px 0}
.avatar{width:34px;height:34px;border-radius:50%%;background:#FBF1E6;overflow:hidden;flex:0 0 34px}
.avatar img{width:100%%;height:100%%;object-fit:contain}
.chat{padding:16px 14px;display:flex;flex-direction:column;gap:12px}
.me{align-self:flex-end;background:#8BE35B;border-radius:20px 20px 4px 20px;padding:9px 16px;font-size:21px;
  line-height:1.3;max-width:250px}
.row{display:flex;gap:8px;align-items:flex-start}
.card{background:#fff;border-radius:18px;overflow:hidden;width:258px;box-shadow:0 2px 6px rgba(40,40,80,.18)}
.head{background:#FBF1E6;padding:12px 12px 0;display:flex;align-items:flex-end;gap:6px;min-height:62px}
.head b{flex:1;font-size:17px;padding-bottom:10px;line-height:1.2;display:flex;gap:7px;align-items:center}
.head img{width:58px;height:58px;object-fit:contain;flex:0 0 58px}
.ok{width:20px;height:20px;border-radius:50%%;background:#1F9E74;flex:0 0 20px;position:relative}
.ok:after{content:"";position:absolute;left:6px;top:3px;width:5px;height:10px;border:solid #fff;
  border-width:0 2.5px 2.5px 0;transform:rotate(45deg)}
.body{padding:11px 13px 13px;font-size:15px;line-height:1.35}
.pill{display:inline-block;border-radius:10px;padding:1px 9px;font-size:12px;font-weight:700;color:#fff;background:#E5484D}
.pill.in{background:#1F9E74}
.amt{font-size:22px;font-weight:700;color:#D81B72}
.muted{color:#8A6F7B;font-size:13px}
.line{display:flex;justify-content:space-between;align-items:center;padding:3px 0}
.btns{display:flex;gap:8px;padding:0 13px 13px}
.btn{flex:1;text-align:center;border-radius:9px;padding:8px 0;font-size:14px;font-weight:700;background:#ECECF1}
.btn.p{background:#D81B72;color:#fff}
.pig{position:absolute;filter:drop-shadow(0 16px 20px rgba(70,0,35,.35))}
.chip{position:absolute;background:#fff;border-radius:22px;padding:12px 22px;font-size:25px;font-weight:700;
  display:flex;gap:12px;align-items:center;box-shadow:0 10px 24px rgba(70,0,35,.3)}
.chip s{display:block;width:16px;height:16px;border-radius:50%%;background:#D81B72;text-decoration:none}
.bars{display:flex;gap:7px;align-items:flex-end;height:78px;padding-top:6px}
.bars span{flex:1;background:#F6A9CB;border-radius:5px 5px 0 0}
.bars span.hi{background:#D81B72}
.field{border:2px solid #E7D5DD;border-radius:12px;padding:9px 12px;margin-top:4px;font-size:21px;font-weight:700}
.tags{display:flex;flex-wrap:wrap;gap:7px;margin-top:6px}
.tag{border-radius:16px;padding:5px 13px;font-size:15px;background:#F5E9EF;color:#6B4A58}
.tag.on{background:#D81B72;color:#fff}
.steps{display:flex;gap:6px;margin:6px 0 12px}
.steps span{flex:1;height:6px;border-radius:3px;background:#EBDDE4}
.steps span.on{background:#D81B72}
"""


def _data_uri(path: Path, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


def _pig(pose: str) -> str:
    name = _file_for(f"pig-{pose}") or _file_for("pig-record")
    if name is None:
        raise SystemExit(f"no pig artwork in {MEDIA_DIR}")
    return _data_uri(MEDIA_DIR / name, "image/png")


def _bot(card: str, avatar: str) -> str:
    return f'<div class="row"><div class="avatar"><img src="{avatar}"></div>{card}</div>'


def _record_card(pig: str, title: str, body: str, buttons: str = "") -> str:
    return (f'<div class="card"><div class="head"><b><span class="ok"></span>{title}</b>'
            f'<img src="{pig}"></div><div class="body">{body}</div>{buttons}</div>')


def _scene(number: int) -> dict:
    """The phone's content, the floating chip and the pig's placement for one card."""

    pig = _pig(POSES[number])
    record = _pig("record")
    if number == 1:
        chat = ('<div class="me">ข้าว 50</div>' + _bot(_record_card(record, "บันทึกสำเร็จ", (
            '<div class="line"><span class="pill">รายจ่าย</span><span class="muted">อาหาร</span></div>'
            '<div class="line"><span>ข้าว</span><span class="amt">฿50</span></div>'
            '<div class="muted">15 พ.ย. 2569 12:30</div>'), '<div class="btns"><div class="btn">แก้ไข</div>'
            '<div class="btn">ลบ</div></div>'), record))
        chip = "อาหาร"
    elif number == 2:
        chat = ('<div class="me" style="font-size:19px;line-height:1.45">15/11<br>กะเพรา 50<br>ชาไทย 45<br>แกรป 39</div>'
                + _bot(_record_card(_pig("edit"), "บันทึกสำเร็จ", (
                    '<div class="line"><span>กะเพรา</span><b>฿50</b></div>'
                    '<div class="line"><span>ชาไทย</span><b>฿45</b></div>'
                    '<div class="line"><span>แกรป</span><b>฿39</b></div>'
                    '<div class="line" style="border-top:1px solid #EEE;margin-top:4px;padding-top:6px">'
                    '<span class="muted">รวม 3 รายการ</span><span class="amt" style="font-size:19px">฿134</span></div>')),
                    record))
        chip = "3 รายการ"
    elif number == 3:
        chat = ('<div class="me">สรุป</div>' + _bot(
            '<div class="card"><div class="head"><b>สรุปเดือนนี้</b><img src="%s"></div><div class="body">'
            '<div class="muted">คงเหลือ</div><div class="amt" style="font-size:30px">฿12,450</div>'
            '<div class="line"><span><span class="pill in">รับ</span> ฿20,000</span>'
            '<span><span class="pill">จ่าย</span> ฿7,550</span></div>'
            '<div class="bars"><span style="height:35%%"></span><span style="height:55%%"></span>'
            '<span style="height:30%%"></span><span class="hi" style="height:90%%"></span>'
            '<span style="height:48%%"></span><span style="height:65%%"></span><span style="height:40%%"></span>'
            '</div></div></div>' % _pig("summary"), record))
        chip = "คงเหลือ ฿12,450"
    elif number == 4:
        chat = ('<div class="me" style="font-size:19px">ลาเต้ หกสิบห้าบาท</div>' + _bot(
            '<div class="card"><div class="head"><b>ตรวจสอบรายการ</b><img src="%s"></div><div class="body">'
            '<div class="muted">หมูตุ๋นเข้าใจว่า</div>'
            '<div class="line"><span class="pill">รายจ่าย</span><span class="muted">กาแฟ</span></div>'
            '<div class="line"><span>ลาเต้</span><span class="amt">฿65</span></div></div>'
            '<div class="btns"><div class="btn p">บันทึก</div><div class="btn">ยกเลิก</div></div></div>'
            % _pig("ai"), record))
        chip = "AI ช่วยอ่าน"
    else:
        chat = ""
        chip = "1 นาที"
    return {"chat": chat, "chip": chip, "pig": pig}


def _start_screen(pig: str) -> str:
    """The Mini App's start page as the phone's screen (card 5)."""

    return (
        '<div style="background:#FFF9F4;height:100%;padding:62px 18px 0">'
        '<div class="steps"><span class="on"></span><span class="on"></span><span></span><span></span>'
        '<span></span></div>'
        '<div style="font-size:23px;font-weight:700;margin-bottom:6px">เงินตั้งต้นของบัญชีหลัก</div>'
        '<div class="muted" style="margin-bottom:8px">ข้ามได้ ตั้งภายหลังได้</div>'
        '<div class="field">฿ 5,000</div>'
        '<div style="font-size:18px;font-weight:700;margin-top:20px">หมวดหมู่ที่ใช้บ่อย</div>'
        '<div class="tags"><span class="tag on">อาหาร</span><span class="tag on">เดินทาง</span>'
        '<span class="tag">ที่พัก</span><span class="tag on">กาแฟ</span><span class="tag">ช้อปปิ้ง</span>'
        '<span class="tag">สุขภาพ</span></div>'
        '<div style="margin-top:26px;background:#D81B72;color:#fff;border-radius:14px;text-align:center;'
        'padding:13px 0;font-size:20px;font-weight:700">ถัดไป</div>'
        '<div style="margin-top:10px;text-align:center;color:#8A6F7B;font-size:16px">ข้ามขั้นนี้</div></div>'
    )


def _html(number: int) -> str:
    scene = _scene(number)
    avatar = _pig("record")
    if number == 5:
        screen = f'<div class="bar" style="position:absolute;left:0;right:0;top:0"><b>เริ่มต้นใช้งาน</b></div>{_start_screen(scene["pig"])}'
    else:
        screen = (f'<div class="bar"><i></i><div class="avatar"><img src="{avatar}"></div>หมูตุ๋น</div>'
                  f'<div class="chat">{scene["chat"]}</div>')
    pig_left = 70 if number % 2 else 52
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>{CSS % {"w": WIDTH, "h": HEIGHT}}</style></head>
<body>
<div class="ring" style="width:520px;height:520px;left:-170px;top:-190px"></div>
<div class="ring" style="width:420px;height:420px;right:-120px;bottom:-190px"></div>
<div class="dot" style="width:16px;height:16px;left:330px;top:66px"></div>
<div class="dot" style="width:10px;height:10px;left:905px;top:120px"></div>
<div class="dot" style="width:12px;height:12px;left:850px;top:560px"></div>
<div class="phone"><div class="screen">{screen}</div></div>
<img class="pig" src="{scene["pig"]}" style="left:{pig_left}px;top:318px;width:340px;transform:rotate(-5deg)">
<div class="chip" style="left:735px;top:{210 + 18 * (number % 3)}px"><s></s>{scene["chip"]}</div>
</body></html>"""


def render(numbers: list[int]) -> dict[int, bytes]:
    images = {}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=OUT_WIDTH / WIDTH)
        for number in numbers:
            page.set_content(_html(number))
            page.wait_for_timeout(150)  # fonts and data images settle
            for quality in range(90, 40, -5):
                data = page.screenshot(type="jpeg", quality=quality)
                if len(data) <= MAX_BYTES:
                    break
            else:
                raise SystemExit(f"welcome-{number}: still {len(data)} bytes at the lowest quality")
            images[number] = data
        browser.close()
    return images


def main(argv: list[str] | None = None) -> None:
    args = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    args.add_argument("--only", type=int, choices=range(1, WELCOME_COUNT + 1), help="render just this card")
    args.add_argument("--sheet", metavar="FILE", help="also write all rendered pictures as one PNG sheet")
    options = args.parse_args(argv)
    numbers = [options.only] if options.only else list(range(1, WELCOME_COUNT + 1))
    images = render(numbers)
    for number, data in images.items():
        path = MEDIA_DIR / f"welcome-{number}.{hashlib.sha256(data).hexdigest()[:8]}.jpg"
        for old in MEDIA_DIR.glob(f"welcome-{number}.*.jpg"):
            old.unlink()
        path.write_bytes(data)
        print(f"{path.name}: {len(data)} bytes")
    if options.sheet:
        cells = "".join(f'<img src="{_data_uri(next(MEDIA_DIR.glob(f"welcome-{n}.*.jpg")), "image/jpeg")}" '
                        f'style="width:520px;margin:6px">' for n in numbers)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page(viewport={"width": 1100, "height": 1000})
            page.set_content(f'<body style="margin:0;background:#222">{cells}</body>')
            page.screenshot(path=options.sheet, full_page=True)
            browser.close()
        print(f"sheet: {options.sheet}")


if __name__ == "__main__":
    main()
