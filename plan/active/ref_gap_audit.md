# Ref gap audit: ป้านวล vs MooTun (2026-11-26)

**Owner rule (memory `match-the-ref-exactly`):** copy the ref's layout, order, flows and element placement
exactly, in MooTun's own brand: the pig mascot instead of the grandma, our colours, our name, and the pig's voice
(ครับ / น้องหมูตุ๋น instead of ค่ะ / ป้า / ลูก). The only kept extra so far is the struck-through old values on the
edit card, which the owner asked for.

**Evidence.** I watched these frames myself; this is not Gemini's description:

| File | Length | What it shows |
|---|---|---|
| `ref (1).mp4` | 32 s | Chat: first-time welcome, the "จดเลย" prompt card, recording `ข้าวมันไก่ 50`, the record card, the points card |
| `ref (2).mp4` | 67 s | First-time setup in the Mini App, then every Mini App tab |
| `lasted 2.11.69.mp4` | 4:47 | Rich menu, Help topics, the หมวด/งบ tab, Share, the edit page, the edit card, the delete card |

Folder: `ref-video-and-rich-menu-line/`, next to the repo.

Our side comes from `flex.py`, `richmenu_config.py` and `richmenu/page*.jpg`, `messages.HELP_TOPIC_TEXT`, and `frontend/src/routes/*`.

Gap size: **S** is copy or layout only. **M** needs new UI and API. **L** needs a new feature with schema.

## 1. Chat cards (`flex.py`)

Reference frame: `lasted 2.11.69.mp4` at 4:11 (record card) and 4:42 (edit and delete cards).

**Header**
- **Titles (S).**
  - Ref: "จดสำเร็จ ✅", "แก้ไขสำเร็จ ✏️", "ลบสำเร็จ ❌".
  - Ours: "จดแล้ว! ✅", "แก้แล้ว ✏️", "ลบแล้ว 🗑️".
- **Subtitles (S).**
  - Ref: "อย่าลืมตรวจสอบรายการที่จดด้วยนะคะ", "ป้าแก้ให้แล้วค่ะ ตรวจสอบอีกทีนะคะ", "รายการถูกลบเรียบร้อยแล้วค่ะ".
  - Ours: "อย่าลืมเช็กว่าถูกไหมนะครับ", "ตรวจอีกทีนะครับ", "กดเอาคืนได้ภายใน 10 นาที".
- **Header art.** Ref: the mascot peeks over the bottom-right edge of the beige header. Ours: the pig at 72 px, so this already matches.

**Row 1**
- Ref: pill "รายจ่าย", then "- อาหาร", and a **share button** (pink square) on the right.
- Ours: pill, then "· อาหาร", with no share button.
- Gap: the dash is S. The share button is M, because it needs the share page in section 3.

**Date line (S)**
- Ref: "1 พ.ย. 2569 22:42", with the full B.E. year and the time.
- Ours: "1 พ.ย. 69", with no time.
- The time would come from `created_at`, converted to Bangkok time.

**Item row (S)**
- Ref: name, then `-฿50` in pink, then a **pencil** in a grey square, then a **red ✕** in a grey square.
- Ours: name, then amount, then ✏️ and 🗑️ emoji.
- The owner chose 🗑️ on 2026-11-16, so this one needs their decision.

**Bottom block (S–M)**
- Ref: a separator, then the category name on the left, then `฿50` sitting above a pink bar, then a small right-aligned "รอบงบ: รายเดือน (วันที่ 1)".
- Ours: "อาหารเดือนนี้ ฿1,250", then a bar, then "40% ของรายจ่าย".
- The ref bar measures spending against the budget. Without budgets it is just full.

**Delete card**
- Ref: no buttons, no strikethrough, no undo. The category total updates (to ฿0).
- Ours: the amount is struck through, and there is a "เอาคืน" button.
- This needs the owner's decision, because undo is our own feature.

**Edit card**
- Ref: the same layout as the record card.
- Ours: the same, plus the "เดิม" strikethrough line, which the owner asked for, so it stays.

**Points card (L)**
- Ref: after every record, a card "+1 แต้ม / สะสมแล้ว N แต้ม" with a [แลกรางวัล] button.
- Ours: none.

## 2. Chat flows

**Rich menu "จด" tile (S–M)**
- Ref: it sends a white Flex card "พิมพ์บอกป้าได้เลย เช่น / - ข้าวมันไก่ 50 / - เงินเดือน 20000 / ป้าจะจดและจัดประเภทให้อัตโนมัติค่ะ" with a full-width pink [จดเลย] button that opens the keyboard.
- Ours: the tile opens the keyboard directly, with no card.

**Help (S)**
- Ref: the text "สงสัยตรงไหนคะลูก เลือกหัวข้อจากเมนูด้านล่างได้เลยนะคะ 💕", plus 5 quick replies: 📌 จดรายจ่าย, 💰 จดรายรับ, 📊 หมวดและงบ, 🔒 นโยบายข้อมูลส่วนตัว, ❓ ปัญหาอื่นๆ.
- Each ref answer starts with "[📌 จดรายจ่าย]". The ❓ answer links a support LINE account with an "Add LINE friend" card.
- Ours: 6 topics (expense, income, savings, edit, privacy, other), no หมวดและงบ topic, and no `[topic]` prefix.

**Welcome on follow (M)**
- Ref: an English greeting bubble, then a carousel of 5 pink cards ("Once you're set up, just type", "Multiple Expenses at Once", "See exactly how much you have left this month", "Set a budget per category", "Setup takes under a minute"). Each card has a [Get started (1 min)] button that opens the Mini App's first-time setup.
- Ours: a greeting card then a 5-card carousel with a [เริ่มใช้งาน (1 นาที)] button that opens /app/start (cards phase 3).

**Several expenses in one message (M, parser)**
- Ref's carousel card 2 shows "15/08 / กะเพรา 50 / ชาไทย 45 / แกรป 39": a date line plus one item per line.
- Ours rejects it. Checked: `parse_command` returns `UnresolvedCommand(AMBIGUOUS, "พบจำนวนเงินมากกว่าหนึ่งค่า")`.

**Edit receipt**
- Ref: "Edit transaction:\n<id>|<id>".
- Ours: "แก้รายการ #id แล้ว".
- Same mechanism, just our own Thai wording. No change needed.

## 3. Share page (M)

- Ref: a LIFF page titled "Share Activity". It shows two swipeable sticker templates on a transparent background: pill + category + item + amount + the ป้านวล logo.
- The button reads [แชร์ให้เพื่อน] and changes to "กำลังแชร์..." while sharing (`liff.shareTargetPicker`).
- Ours: none.

## 4. Rich menu (`richmenu_config.py`, `richmenu/page1.jpg`)

**Layout**
- Ref: a big "จด รายรับ/รายจ่าย" tile, a 2×2 grid (สรุป, วิเคราะห์, หมวด/งบ, รายการ), and a bottom row with the "แปลงร่างเป็น Pro Max" promo plus **3** small tiles (ชวนเพื่อน, ตั้งค่า, Help).
- Ours: the same top. The bottom row has "เพิ่มเติม >" (switches to page 2) plus **2** small tiles (ตั้งค่า, Help).

**Tile actions (S)**
- Ref: สรุป, วิเคราะห์, หมวด/งบ and รายการ all open the matching Mini App tab.
- Ours: สรุป and รายการ send chat commands, and หมวด/งบ opens the analysis tab.

**Page 2:** ours has it (goals and tools). The ref has none; its savings live inside the Mini App.

## 5. Mini App (`frontend/`)

**Tab bar (S)**
- Ref: สรุป, วิเคราะห์, หมวด / งบ, รายการ, ตั้งค่า, each with an outline icon, the active one pink.
- Ours: สรุป, วิเคราะห์, รายการ, การออม, ตั้งค่า.
- The ref has no savings tab. Savings sit under วิเคราะห์ → เก็บออม.

**Loading (S)**
- Ref: a full-screen animated mascot (a dancing grandma), then skeleton cards.
- Ours: skeletons only. A dancing pig would need artwork.

**สรุป tab (M)**
- Ref order:
  1. Profile card (avatar, LINE name, tier badge).
  2. สรุป card with a date-range dropdown "1 ก.ย. - 30 ก.ย. 2569".
  3. "เหลือเก็บ ฿0.00" in green, with a toggle "รอบงบนี้ ⇄ / สะสม".
  4. รายจ่าย (pink) and รายรับ (green) tiles.
  5. [ดูเพิ่ม ⌄], which expands to per-category rows with bars, then [ย่อ ⌃].
  6. "รายการล่าสุด" with [ดูทั้งหมด].
- Ours: a สรุป card, a รายจ่ายตามหมวด card and a ล่าสุด card, with no profile and no เหลือเก็บ toggle.

**วิเคราะห์ tab (M)**
- Ref:
  - Sub-tabs: รายรับรายจ่าย / เก็บออม.
  - "ประวัติรายรับรายจ่าย" card: a [รายเดือน ⌄] dropdown, a period stepper "< มิ.ย. - พ.ย. 69 >", a bar chart with a legend, the caption "เอานิ้วจิ้มบนกราฟเพื่อดูค่าได้เลย", and monthly averages for รายจ่าย and รายรับ.
  - "รายจ่ายตามหมวด" card: an [สะสม ⌄] dropdown and a donut chart.
  - Two cards locked behind Pro.
- Ours: a history chart with a 3/6/12-month segmented control, and a category donut with an expense/income segmented control.

**หมวด / งบ tab (L): missing entirely**
- Ref:
  - รายจ่าย / รายรับ tabs.
  - "งบที่ตั้งไว้" with a ชนิดงบ dropdown (แยกหมวด / รวม).
  - A 50/30/20 tip card.
  - รอบงบ "รายเดือน (วันที่ 1)" with [ตั้งค่า].
  - [จัดเรียง], then category rows "งบ ไม่มีตั้งงบ >", then [+ เพิ่มหมวด].
  - Tapping a row opens a "ตั้งค่าหมวดและงบ" sheet: ลบหมวด, ชื่อหมวด, a งบรายจ่าย ฿ field, a 6-month history, and บันทึก.
- This needs budgets, a budget cycle and user-defined categories.

**รายการ tab (M)**
- Ref:
  - A date-range pill with a calendar icon.
  - A "คัดกรองประเภทรายการ" card (ทั้งหมด / รายจ่าย / รายรับ) with a [ส่งออก] button.
  - Links for "เลือกหลายรายการ" and "ตั้งรายการจดประจำ".
  - A floating pink [+] button.
- Ours: a month picker, filter chips, and rows grouped by day.
- Missing: export in the app, multi-select, recurring entries, and add from the app.

**Edit (M)**
- Ref: a **full page** titled "แก้ไขรายการ", with the tab bar still visible. The fields, top to bottom:
  1. รายละเอียด, with a pink trash button at the top right.
  2. ประเภทรายการ, as two big tiles (pink รายจ่าย / green รายรับ).
  3. หมวด dropdown.
  4. จำนวนเงิน, with a ฿ suffix.
  5. วันที่และเวลา.
  6. หลักฐาน, locked behind Pro Max.
  7. [บันทึก].
- After saving, a green toast "บันทึกรายการสำเร็จ" appears and the page closes back to the chat.
- Ours: a bottom sheet with a different field order, and a two-tap delete at the bottom.

**ตั้งค่า tab (M–L)**
- Ref sections, top to bottom:
  1. Profile card with [อัพเกรด].
  2. แต้มสะสม.
  3. Referral banner.
  4. การจด: หมวดและงบ, จัดหมวดด้วยความจำ (Pro), จดประจำ (Pro), ช่องทางชำระเงิน (Pro), ข้อความยืนยันหลังจด.
  5. การแจ้งเตือน: เตือนจดประจำวัน (Pro).
  6. สมาชิก: อัพเกรด, ประวัติการชำระเงิน.
  7. ทั่วไป: ภาษา, สกุลเงิน, โซนเวลา.
  8. ข้อมูล: ลบรายการทั้งหมด, in red.
- Ours: a list of chat commands.

**First-time setup (L)**
- Ref: a ไทย/EN toggle and a 4-step progress bar.
  1. Welcome, with feature cards.
  2. "รู้จักป้านวลจากช่องทางไหน?" survey.
  3. เลือกหมวด รายจ่าย: recommended categories are starred, and you can add your own.
  4. เลือกหมวด รายรับ, in green.
- Then a terms line, "พร้อมใช้งานแล้ว!", and [เริ่มต้นใช้งาน].
- Ours: none in the Mini App.

## 6. Paid and growth features in the ref

Pro / Pro Max tiers and their locks, อัพเกรด, payment history, points and rewards, and referral ("ชวนเพื่อนมาเป็น… รับเพิ่ม 30 วัน").
These are business features, not layout. The owner decides whether to copy them, leave them out, or show the layout without a paywall.

## Owner decisions (2026-11-26)

1. **Delete: ref look, keep undo.** The red ✕ button and the "ลบสำเร็จ ❌" card follow the ref exactly. We keep our small "เอาคืน" button at the bottom of the delete card, so a mis-tap can be undone within 10 minutes.
2. **Paid parts: leave them out.** Copy every screen's layout, but drop the Pro / Pro Max locks, อัพเกรด, payment history, points with แลกรางวัล, and referral. When a feature sits behind a ref lock, we build it free later or skip it.
3. **First batch: chat cards + Help + the จด tile.** It covers:
   - Section 1: the record, edit and delete cards. Titles and subtitles in the pig's voice, "- หมวด", a date with the time, pencil and red ✕ buttons in grey squares, and the bottom block. Show the "รอบงบ" line only once budgets exist.
   - Section 2: the "จดเลย" prompt card, and Help with the ref's wording style and 5 topics.
   - Section 4: the rich menu tiles open the Mini App tabs.

Later, in order: Mini App tabs and the edit page (M), budgets and the หมวด/งบ tab (L), first-time setup (L), the share page (M), and several items in one message (M).

Frames to re-cut when building: `lasted 2.11.69.mp4` at 4:11 (record card), 4:18 (edit page), 4:42 (edit and delete cards). Use `ffmpeg -ss <s> -i "<clip>" -frames:v 1 -vf scale=585:-2 out.jpg`.

## Batch 1 status (2026-11-26, branch `claude/match-ref-cards`)

Done in code and tests; nothing deployed.

- Cards: ref titles and subtitles in the pig's voice, pill then "- หมวด", "1 พ.ย. 2569 22:42" from `created_at` (date alone when it is missing or falls on another Bangkok day), ✎ and red ✕ in grey squares, a dark rule, then the category name with its month total over a full bar. No "รอบงบ" line until budgets exist. The delete card has no row buttons and no strikethrough, plus our small "↩ เอาคืน" at the bottom right. The edit card keeps the struck "เดิม" line.
- "จด" tile: sends `a=compose`; the bot answers with the white "จดเลย" card, whose button (`richmenu=compose`, `openKeyboard`) gets no reply. That card carries no Help chips, as in the ref.
- Help: the ref's one-line lead-in and 5 topics, each answer opening with `[<topic>]`, with the ref's examples ("ชาบู 300" now parses as อาหาร). Chips use the ref's words. "🔒 นโยบายข้อมูลส่วนตัว" is 22 UTF-16 units, over LINE's 20, so that chip's label is "นโยบายข้อมูลส่วนตัว" and its lock is a quick-reply `imageUrl` icon (`media/icon-lock.*.png`, sent when `RENDER_EXTERNAL_URL` is set). The ref's support-account link is replaced by "เสนอแนะ" until the owner gives a support LINE account.
- Visual check: the cards were drawn with a local approximation of LINE's Flex layout next to the ref frames, because the LINE Flex Simulator needs a login. Order, colours and alignment match. The header subtitle and the last line of the "จดเลย" card wrap to two lines because "ครับ" is longer than "คะ". Still to check on a real phone after deploy.
- Rich menu page 1: สรุป and รายการ now open the Mini App tabs. **Needs the "Deploy rich menu" workflow** before users see the new tile actions; the images are unchanged.

Still different from the ref on purpose: no share button, no points card, no "รอบงบ" line (all later phases or paid).

Owner decisions on Batch 1 (2026-11-26):
- "ปัญหาอื่นๆ" keeps "เสนอแนะ" in place of the ref's support link and "Add LINE friend" card until MooTun has a support LINE account.
- The real-phone check of the cards happens after merge and deploy.

LINE Flex Simulator check (2026-11-29, owner's login): the record, edit, delete and "จดเลย" cards render in LINE's own renderer in the ref's order and colours. As a single bubble (how the bot sends them) the subtitle and the item row fit on one line, like the ref; the two-line wrapping seen earlier came from the local approximation and from carousel width. With the deployed art URL (`mootoon-line-bot.onrender.com/media/pig-record.*.png`) the pig renders in the header like the ref's mascot. With the pig present, the subtitle first wrapped to two lines (the ref's fits one). Fixed by setting the subtitle to `xxs` and dropping the first ครับ from the edit subtitle ("หมูตุ๋นแก้ให้แล้ว ตรวจสอบอีกทีนะครับ"). The record, edit, delete and restore headers then all fit one line next to their 80px pig in the Simulator, like the ref (the "จดเลย" card has no header). Confirm on a real phone after deploy.
