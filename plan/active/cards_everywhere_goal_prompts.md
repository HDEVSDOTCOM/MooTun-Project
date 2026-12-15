# MooTun การ์ดทั้งระบบ: ลำดับ phase และ prompt สำหรับ `/goal`

สร้าง 2026-12-14 · ทำก่อน Phase 7 (Google Sheets) ของ `ux_refresh_goal_prompts.md`

## ทำไมต้องเปลี่ยน

แอดเพื่อนแล้วเจอข้อความยาว 1 ก้อน การ์ดขอใช้ AI ยาวอีก 1 ใบ และคำตอบ text ธรรมดา วัยรุ่นไม่อ่าน ป้านวลทักสั้นๆ แล้วให้เลื่อนการ์ดที่มีรูปดูเอง กดปุ่มเดียว LINE ขอสิทธิ์ครั้งเดียวก็พร้อมใช้ เป้าคือทุกคำตอบของหมูตุ๋นเป็นการ์ดสั้นที่มีหมู มี "..." ก่อนตอบ และตัดข้อความต้อนรับยาวทิ้ง

## สิ่งที่เจ้าของตัดสินแล้ว

- ท่าหมูใหม่: เจนร่างด้วย skill `imagine` ให้เหมือนตัวเดิม เจ้าของคัดก่อนใช้ ระหว่างรอใช้ 4 ท่าเดิมแทน
- ปุ่ม "เริ่มใช้งาน" บนการ์ดเลื่อนเปิดหน้าเริ่มต้นใน Mini App
- หน้าเริ่มต้นมี: หมวดที่ใช้บ่อย, ยอดเงินตั้งต้นบัญชีหลัก, เป้าออม, AI ช่วยอ่าน, รู้จักหมูตุ๋นจากไหน (ข้ามได้ทุกขั้น)
- การ์ดขอใช้ AI ไม่เด้งตอนแอดเพื่อนอีก โผล่ตอนบอทอ่านข้อความที่มีตัวเงินไม่ออก และเลือกได้ในหน้าเริ่มต้น
- กดยินยอมแล้วได้การ์ด "เปิดระบบ AI ของหมูตุ๋น พร้อมให้บริการแล้วครับ"

## ตาราง phase

เรียงให้ของที่ phase หลังต้องใช้เสร็จก่อนเสมอ หยุดที่ phase ไหนบอทก็ยังใช้งานได้ครบ

| ลำดับ | Phase | ได้อะไรเมื่อจบ | ต้องรอ | สถานะ |
|---|---|---|---|---|
| 0 | ท่าหมูชุดใหม่ | หมู 12 ท่าที่เจ้าของคัดแล้วใน `media/` | ทำคู่ขนานได้ตลอด | เสร็จ 2026-12-14 · ผ่านครบ 12 ท่ารอบแรก ไม่มีท่าใช้สำรอง · pytest 2,239 ผ่าน |
| 1 | ชุดการ์ดกลาง + การ์ด AI | template การ์ดสั้นมีหมู · การ์ด AI สั้นลง ไม่เด้งตอนแอดเพื่อน · ยินยอมแล้วได้การ์ด | — | เสร็จ 2026-12-14 · ข้อความแชตทั้งหมดเป็นภาษาทางการ · pytest 2,269 ผ่าน · validate ครบ 23 การ์ด · ยังไม่ได้ push ตัวอย่างเข้าแชต (ไม่มี `OWNER_LINE_USER_ID`) |
| 2 | หน้าเริ่มต้นใน Mini App | `/app/start` 5 ขั้น จบแล้วบอทตอบการ์ด "พร้อมใช้งานแล้ว" | Phase 1 | เสร็จ 2026-12-15 · ข้อความเป็นภาษาทางการ · pytest 2,328 ผ่าน · Vitest 260 ผ่าน · validate การ์ดผ่าน · ยังไม่มีปุ่มเปิดหน้านี้ (รอ Phase 3) · ยังไม่ได้ลองใน LINE จริง |
| 3 | ต้อนรับแบบการ์ดเลื่อน | แอดเพื่อนแล้วได้ "..." → การ์ดทักทาย → การ์ดเลื่อน 5 ใบ | Phase 1, 2 | เสร็จ 2026-12-15 · ภาพ `media/welcome-1..5` เจ้าของ OK แล้ว · ปุ่มเปิด `/app/start` · ข้อความเป็นภาษาทางการ (ตัด "ครับ" จากหัวการ์ดทักทาย) · pytest 2,343 ผ่าน · validate ครบทุกการ์ด · push ตัวอย่างเข้าแชตเจ้าของแล้ว (ไม่มีรูป เพราะไม่ได้ตั้ง base URL ในเครื่อง) · ยังไม่ได้ลองใน LINE จริงหลัง deploy |
| 4 | text ที่เหลือเป็นการ์ด | ไม่มีคำตอบ text เหลือในแชต | Phase 1 | เสร็จ 2026-12-15 · ทุกคำตอบเป็น Flex (เหลือแค่แถวแคชเก่าที่เล่นซ้ำเป็น text) · altText เป็นข้อความเดิม emoji ไม่เกิน 1 · pytest 2,360 ผ่าน (baseline 2,343) · validate ครบทุกการ์ด · push ตัวอย่าง p4-* 52 ใบเข้าแชตเจ้าของ เจ้าของ OK ทุกกลุ่ม (ยังไม่มีรูปหมูในตัวอย่าง) · ยังไม่ได้ลองใน LINE จริงหลัง deploy |
| 5 | ขัดเกลา + ทดสอบ LINE จริง | ท่าหมูจริงครบ ทดสอบ iOS/Android ทั้งธีม | ทุก phase | ยังไม่เริ่ม |

## งานที่เจ้าของทำ

1. คัดท่าหมูตอน Phase 0 ถาม (ตอบในกล่องตัวเลือก)
2. ถ้าอยากเห็นการ์ดในแชตจริงก่อน merge: ใส่ `LINE_CHANNEL_ACCESS_TOKEN` และ `OWNER_LINE_USER_ID` (ของบัญชี LINE ทดสอบของตัวเอง) ใน `.env` ในเครื่อง ห้ามขึ้น git
3. ตรวจใน LINE Developers ว่า LIFF มี scope `chat_message.write` (หน้าเริ่มต้นใช้ส่งข้อความกลับแชต)
4. Phase 5: มือถือ iPhone และ Android กับบัญชี LINE ทดสอบที่ยังไม่เคยแอดหมูตุ๋น

## กติกาการ์ด

1. ทุกคำตอบของบอทเป็น Flex · `altText` คือข้อความสั้นที่อ่านรู้เรื่องในแจ้งเตือน ไม่เกิน 400 ตัวอักษร
2. หัวการ์ดไม่เกินราว 24 ตัวอักษร เนื้อไม่เกิน 2 บรรทัด ปุ่มไม่เกิน 2 ปุ่ม ของยาวย้ายไป Mini App
3. การ์ดเหตุการณ์ (สำเร็จ ถาม เตือน งง) มีหมู 80px ชิดขวาของหัวการ์ดแบบการ์ดจด · การ์ดรายการยาว (สรุป รายการล่าสุด บัญชี) ไม่ต้องมีหมู
4. ไม่มี emoji ในตัวการ์ด ใช้ไอคอน SVG จาก `icons/` (memory `svg-icons-not-emoji`) · altText มี emoji ได้ไม่เกิน 1 ตัว
5. น้ำเสียง (เจ้าของตัดสิน 2026-12-14 แทนข้อเดิม): ภาษาทางการที่เป็นธรรมชาติ ไม่ใช้ "ครับ" ใช้ "กรุณา" "ไม่สามารถ" "เรียบร้อยแล้ว" ได้ ยกเว้นหัวการ์ดเปิดระบบ AI ที่คงคำเดิม · ข้อความในกล่องของ phase ด้านล่างที่ยังเขียนแบบกันเอง ให้ปรับตามข้อนี้
6. 5 ชนิด: `success` `info` `ask` `warn` `oops` · ปุ่มหลักชมพู `BRAND` ปุ่มรองเทา `BUTTON_BG` ปุ่มอันตรายแดง `DANGER`
7. "..." ก่อนตอบทุก event ที่ตอบ ค้างอย่างน้อย `LOADING_MIN_SECONDS` (มีแล้วสำหรับ message/postback; Phase 3 เพิ่ม follow)
8. ปุ่มตัวอย่างเช่น "ข้าว 50" ห้ามส่งข้อความจริง ใช้ postback `richmenu=compose` + `inputOption: openKeyboard` + `fillInText` เพื่อเติมในคีย์บอร์ดเท่านั้น
9. ไม่มีไฟล์รูปหรือไม่มี base URL การ์ดยังครบและดูดี แค่ไม่มีรูป
10. ทุก template ผ่าน LINE validate (`POST /v2/bot/message/validate/reply`) ก่อน merge ด้วย `card_preview.py`

## ท่าหมู

ไฟล์ `media/pig-<ท่า>.<8 hex>.png` โปร่งใส 512×512 ไม่เกิน 200 KB · ไม่มีไฟล์ใช้ท่าสำรอง

| ท่า | ใช้กับ | สำรอง |
|---|---|---|
| `wave` โบกมือ | การ์ดทักทาย | record |
| `ready` ชูนิ้วโป้ง | พร้อมแล้ว ตั้งค่าเสร็จ | record |
| `ai` ใส่แว่นมีลายวงจรหรือหูฟัง | การ์ด AI ทุกใบ | record |
| `confused` งง มีเครื่องหมายคำถาม | อ่านไม่ออก | edit |
| `ask` เอียงหัวถาม | ถามต่อ (กี่บาท รายรับหรือจ่าย) | edit |
| `warn` ตกใจเหงื่อตก | ยืนยันลบ ลบทั้งหมด | delete |
| `oops` ขอโทษ ยกมือไหว้ | หมดเวลา ระบบมีปัญหา | delete |
| `summary` ถือกราฟแท่ง | การ์ดเลื่อนใบสรุป | record |
| `savings` หยอดเหรียญกระปุก | เป้าออม | record |
| `celebrate` ฉลอง มีพลุกระดาษ | ถึงเป้าออม | record |
| `help` ชี้ขึ้น ถือป้ายเปล่า | ช่วยเหลือ เสนอแนะ แจ้งปัญหา | edit |
| `privacy` กอดแม่กุญแจ | นโยบายข้อมูล | edit |

## การ์ดต้อนรับ

การ์ดเลื่อน 5 ใบ หัวข้อและบรรทัดรองเป็นตัวหนังสือ Flex (ไม่ฝังในภาพ) ภาพประกอบเป็นมือถือจำลองบนพื้นชมพู + หมู 1 ท่า ทุกใบมีปุ่ม "เริ่มใช้งาน (1 นาที)"

| ใบ | หัวข้อ | บรรทัดรอง | ในภาพ | ท่า |
|---|---|---|---|---|
| 1 | พิมพ์ปุ๊บ จดปั๊บ | พิมพ์ "ข้าว 50" หมูตุ๋นจัดหมวดให้เอง | แชต "ข้าว 50" แล้วการ์ดจดสำเร็จ | record |
| 2 | จดทีเดียวหลายอย่าง | บรรทัดละรายการ ใส่วันที่บรรทัดแรกได้ | ข้อความ 3 บรรทัดแล้วการ์ดจด | edit |
| 3 | รู้ทันทีว่าเหลือเท่าไร | พิมพ์ "สรุป" ดูยอดเดือนนี้ | การ์ดสรุปในแชต | summary |
| 4 | พิมพ์ไม่ชัดก็ยังเข้าใจ | เปิด AI ช่วยอ่านได้ ยืนยันก่อนบันทึกเสมอ | การ์ด "หมูตุ๋นเข้าใจว่า… ใช่ไหม" | ai |
| 5 | เริ่มได้ใน 1 นาที | ตั้งเงินตั้งต้น เป้าออม หมวดที่ใช้ | หน้าเริ่มต้นใน Mini App | ready |

ใบ 5 มีบรรทัดเล็ก "ข้อมูลแยกตามบัญชี LINE ลบได้ทุกเมื่อ"

## วิธีใช้

1. ให้ `git status` สะอาดก่อนเริ่มแต่ละ phase
2. คัดลอกกล่องของ phase (รวมบรรทัด `/goal`) ไปวางใน Claude Code ที่โฟลเดอร์นี้ ปล่อยทำจนผ่านด่านตรวจ
3. แต่ละกล่องยาวไม่เกิน 4,000 ตัวอักษร รายละเอียดร่วมอยู่ในหัวข้อด้านบนของไฟล์นี้
4. push ขึ้น main = Vercel deploy จึง push หลังผ่านด่านตรวจและเจ้าของตกลงเท่านั้น

---

## Phase 0: ท่าหมูชุดใหม่

```text
/goal MooTun Cards Phase 0: เจนรูปหมูตุ๋นท่าใหม่ 12 ท่าให้เหมือนตัวเดิม ให้เจ้าของคัด แล้วนำท่าที่ผ่านเข้า media/ พร้อมใช้ในการ์ด

### อ่านก่อน
- AGENTS.md ส่วน Artwork · media.py · plan/active/cards_everywhere_goal_prompts.md หัวข้อ "ท่าหมู"
- ดูรูปอ้างอิง media/pig-record.*.png, pig-edit, pig-delete, pig-restore ให้เห็นกับตา

### งาน
1. ใช้ skill imagine · ลักษณะที่ต้องคง: หมูชิบิสีชมพูอ่อน หัวโต หูด้านในชมพูเข้ม ตาดำกลม จมูกชมพู แก้มแดงระเรื่อ กีบน้ำตาลเข้ม หางขด แรเงานุ่ม ไม่มีเส้นขอบดำ พื้นหลังโปร่งใส เต็มตัวหน้าตรง · ถ้า skill รับรูปอ้างอิงได้ให้ส่ง pig-record ไปด้วย · ห้ามมีตัวหนังสือในรูป · prompt ห้ามมีข้อมูลผู้ใช้
2. เจนท่าละ 3 แบบ เก็บใน art-drafts/<ท่า>-<n>.png (เพิ่ม art-drafts/ ใน .gitignore)
3. ทำ art-drafts/index.html: แถวละท่า วาง 3 แบบเทียบกับ pig-record ขนาดเท่ากัน บนพื้น #FBF1E6 และ #1E1E1E (แชต LINE มืด) เปิดให้เจ้าของดูใน browser pane
4. ถามเจ้าของด้วย AskUserQuestion ทีละ 3-4 ท่า ตัวเลือก: แบบ 1 / แบบ 2 / แบบ 3 / เจนใหม่ · เจนใหม่ได้ไม่เกิน 2 รอบต่อท่า เกินนั้นปล่อยใช้ท่าสำรอง
5. ท่าที่ผ่าน: ตัดขอบโปร่งใส จัดกลาง ย่อเป็น 512×512 PNG ไม่เกิน 200 KB ตั้งชื่อ media/pig-<ท่า>.<8 ตัวแรกของ sha256 ไฟล์>.png แบบของเดิม
6. media.py: ถ้า Phase 1 ยังไม่ได้ทำ ให้เพิ่มชื่อท่าใน POSES, MEDIA_NAME และ _FALLBACK ตามตาราง "ท่าหมู" พร้อมเทสต์ media_url ของท่าใหม่และกรณีไม่มีไฟล์

### ห้ามพัง
- ไม่แตะ 4 ท่าเดิม · ไม่ commit art-drafts/ · ทุกไฟล์ใน media/ ต้องผ่าน MEDIA_NAME
- ภาพที่เจ้าของยังไม่เลือก ห้ามเข้า media/

### ด่านตรวจ
- pytest -q ผ่านทั้งหมด · TestClient ขอ /media/pig-<ท่าใหม่>... ได้ 200 และ content-type image/png
- เปิด index.html อีกครั้งพร้อมท่าที่เลือก ให้เจ้าของเห็นชุดสุดท้าย

### จบงาน
- อัปเดตตาราง phase ในไฟล์ prompt นี้ (ท่าที่ได้ / ท่าที่ใช้สำรอง)
- stage เฉพาะไฟล์ที่เกี่ยว (media/pig-*.png ใหม่, media.py, เทสต์, .gitignore, ไฟล์ prompt) commit แล้ว merge/push ตามกฎ
```

## Phase 1: ชุดการ์ดกลาง + การ์ด AI

```text
/goal MooTun Cards Phase 1: สร้าง template การ์ดสั้นมีหมู แล้วใช้กับเรื่อง AI ทั้งหมด: เลิกแนบการ์ดขอใช้ AI ไปกับข้อความแรกและการแอดเพื่อน การ์ดขอใช้สั้นลงมีหมู กดยินยอมแล้วได้การ์ด "เปิดระบบ AI ของหมูตุ๋น พร้อมให้บริการแล้วครับ" ผ่านด่านตรวจแล้ว merge/push

### อ่านก่อน
- AGENTS.md (Phase 4B, chat cards) · plan/active/cards_everywhere_goal_prompts.md หัวข้อ "กติกาการ์ด" และ "ท่าหมู" · memory match-the-ref-exactly, svg-icons-not-emoji
- flex.py (_bubble, _ai_bubble, ai_consent_card, ai_proposal_card) · replies.py · media.py · messages.py (AI_*) · app.py (_ai_consent_reply, _unresolved_reply, _first_contact_consent, handle_postback ส่วน AI) · test_phase4_ai_flow.py
- branch cards/phase-1 · รัน pytest -q จดจำนวน baseline

### ส่วน A: template (commit แยก)
- flex.notice_card(kind, title, lines, *, pose_url=None, buttons=(), footnote=None) · kind คือ success/info/ask/warn/oops · หัวการ์ดแบบเดียวกับการ์ดจด (พื้น HEADER_BG ไอคอนหน้าชื่อ หมู 80px ชิดขวาล่าง) · เนื้อไม่เกิน 2 บรรทัด · ปุ่มไม่เกิน 2 · footnote ตัวเล็กสี MUTED
- helper ใน replies.py ให้ทุกที่สร้าง Reply แบบการ์ดเหมือนกัน
- media.py: เพิ่มท่าตามตาราง "ท่าหมู" ใน POSES พร้อม fallback ไปท่าเดิม (ยังไม่มีไฟล์ก็ใช้ได้)
- card_preview.py (dev เท่านั้น): สร้างตัวอย่างทุก template · --validate เรียก LINE validate · --push ส่งเข้าแชต OWNER_LINE_USER_ID · อ่าน token/ID จาก env ในเครื่อง ไม่มีก็บอกแล้วข้าม
- เทสต์: โครง JSON แต่ละ kind · ไม่มีรูปก็ยังเป็นการ์ดครบ · ไม่มี emoji ในตัวการ์ด (regex Extended_Pictographic)

### ส่วน B: การ์ด AI (commit แยก)
- เลิกแนบการ์ดยินยอมใน _first_contact_consent ทั้ง follow และข้อความแรก · การ์ดจะโผล่จาก _unresolved_reply ตอนเจอข้อความมีตัวเงินแต่อ่านไม่ออก (มีอยู่แล้ว) · โค้ดที่ไม่มีใครใช้ลบได้ แต่ห้ามลบตารางหรือคอลัมน์ · ปรับเทสต์ที่คาดการ์ดตอนแอดเพื่อน
- การ์ดขอใช้: หัว "ให้ AI ช่วยอ่านไหม?" ท่า ai · 2 บรรทัดที่ความหมายครบ: ส่งแค่ข้อความที่อ่านไม่ออก วันที่ และชื่อหมวด/บัญชี ให้ AI ภายนอก ไม่ส่ง LINE ID / ไม่บันทึกจนกว่าจะกดยืนยัน · is_free_tier() ต้องมี footnote สั้นที่ยังบอกครบ (ฟรี ผู้ให้บริการอาจเก็บไปพัฒนาและมีคนอ่าน อย่าส่งข้อมูลลับ 18 ปีขึ้นไป) · ปุ่ม [เปิด AI] [ไม่ใช้] · มี LIFF ให้มีลิงก์ "อ่านเพิ่ม" ไป /settings ส่วน AI ที่มีข้อความเต็ม (ไม่มีให้เพิ่ม)
- ยินยอม → success ท่า ai หัว "เปิดระบบ AI ของหมูตุ๋น พร้อมให้บริการแล้วครับ" + "ส่งข้อความเมื่อกี้มาอีกครั้งได้เลย" · ไม่ใช้ → info "จดได้ตามปกติ เปลี่ยนใจได้ในตั้งค่า"
- AI_SAVED, AI_CANCELLED, AI_EXPIRED, AI_LIMIT_NOTICE เป็นการ์ด (ถ้าบันทึกแล้วมีการ์ดจดอยู่แล้วให้คงไว้) · ai_proposal_card เพิ่มหมูท่า ai ที่หัว คงปุ่ม บันทึก/แก้/ยกเลิก
- altText ใช้ข้อความเดิมแบบสั้น

### ห้ามพัง
- ไม่ส่งอะไรให้ผู้ให้บริการก่อนยินยอม · ยินยอมผูกกับ provider host · ข้อความก่อนยินยอมต้องส่งซ้ำเอง ไม่ประมวลผลย้อนหลัง
- postback.py รับเฉพาะรูปแบบเดิม · ป้าย quick reply ไม่เกิน 20 UTF-16 · การ์ดยัง cache และ replay ได้

### ด่านตรวจ
1. pytest -q มากกว่า baseline และผ่านหมด
2. card_preview.py --validate ผ่านทุกการ์ด · ถ้ามี env ให้ --push เข้าแชตเจ้าของ
3. AskUserQuestion ให้เจ้าของดูการ์ด AI และ template ก่อน merge

### จบงาน
- AGENTS.md: เวลาที่การ์ดยินยอมโผล่ · notice_card · card_preview.py · อัปเดตตาราง phase
- commit แยกส่วน แล้ว merge/push ตามกฎ
```

## Phase 2: หน้าเริ่มต้นใน Mini App

```text
/goal MooTun Cards Phase 2: สร้างหน้าเริ่มต้น /app/start ใน Mini App (5 ขั้น ข้ามได้ทุกขั้น ใช้ราว 1 นาที) จบแล้วส่งข้อความกลับแชต และบอทตอบการ์ด "พร้อมแล้ว!" ผ่านด่านตรวจแล้ว merge/push

### อ่านก่อน
- AGENTS.md (Mini App auth, write routes, Phase 5, Phase 6, Delete All) · plan/active/cards_everywhere_goal_prompts.md หัวข้อ "กติกาการ์ด" "ท่าหมู" · plan/active/ref_gap_audit.md หัวข้อ First-time setup
- webapp_routes.py (SPA_TABS, shell) · repository.py (หมวด บัญชี savings, Delete All) · app.py (EDIT_RECEIPT) · frontend/src: App.tsx, liff.ts, session.tsx, routes/Settings.tsx, components/AiConsentPrompt.tsx, CategoriesSheet.tsx, AccountsSheet.tsx, CategoryIcon.tsx, dev/fixtures.ts
- branch cards/phase-2 · baseline pytest -q, npm test, npm run build (--prefix frontend)

### Backend (commit แยก)
- ตารางใหม่ผ่าน create_all: hidden_default_categories(line_user_id, transaction_type, name, unique) และ onboarding_profiles(line_user_id PK, source null ได้, completed_at) · Delete All ลบทั้งคู่
- GET /api/me/onboarding (ReadOnlySession ไม่มี query) → {completed, source, ai_available}
- PUT /api/me/category-visibility body ตรง {expense_hidden, income_hidden} · ต้องเป็นหมวดเริ่มต้นของ type นั้น ห้ามซ่อน อื่นๆ และ รายรับอื่นๆ · 422 INVALID_FIELD ภาษาไทย · GET /api/me/categories เพิ่ม hidden ต่อ item
- POST /api/me/onboarding/complete {request_id, source} · source คือ friend school tiktok instagram facebook youtube line_search other หรือ null · idempotency web: แบบเดิม · ใช้ owner write lock ร่วมกับหมวดและบัญชี
- ซ่อนแค่จากตัวเลือกใน Mini App · ตัวอ่านกฎ AI และรายการเดิมไม่เปลี่ยน · แก้รายการที่อยู่หมวดที่ซ่อนยังเห็นค่าเดิม
- คำสั่งตรงตัว "ตั้งค่าหมูตุ๋นเสร็จแล้ว" ตอบก่อนอ่าน pending แบบ EDIT_RECEIPT: notice_card success ท่า ready "พร้อมแล้ว!" + "ลองพิมพ์ ข้าว 50 ดูเลย" ปุ่ม [จดเลย] (postback richmenu=compose + openKeyboard + fillInText "ข้าว 50")

### Frontend (commit แยก)
- /app/start เสิร์ฟ shell แต่ไม่ใช่แท็บ: TabBar ยังตรง SPA_TABS 5 แท็บ และหน้านี้ไม่มี TabBar กับปุ่ม +
- progress bar บนสุด · ปุ่ม [ถัดไป] ใหญ่ [ข้าม] ghost · ปุ่มสูง 44px ขึ้นไป · แต่ละขั้นมีหมู 1 ท่า
  1 หมวดที่ใช้บ่อย: แท็บรายจ่าย/รายรับ (รายรับสีเขียว) ไทล์ไอคอนหมวดแบบป้านวล แตะเปิดปิด มีดาวที่หมวดแนะนำ
  2 ตอนนี้มีเงินเท่าไร → opening balance บัญชีหลัก (PATCH /api/me/accounts/main, amount.ts)
  3 เป้าออมแรก ชื่อ+ยอด (PUT /api/me/savings)
  4 ให้ AI ช่วยอ่านไหม: ข้อความเต็มเดิม + free-tier notice · แสดงเมื่อ ai_available เท่านั้น
  5 รู้จักหมูตุ๋นจากไหน: ชิปเลือก 1
- บันทึกทันทีที่กดถัดไป ปิดแล้วกลับมาทำต่อได้ · เปิดซ้ำได้ ค่าเดิมเติมไว้
- หน้าจบ "พร้อมแล้ว!" ท่า ready ปุ่ม [ไปจดในแชต] → complete → liff.sendMessages("ตั้งค่าหมูตุ๋นเสร็จแล้ว") → liff.closeWindow() · ส่งไม่ได้ (นอก LINE หรือไม่มี scope) ให้ไปหน้าสรุปแทน ไม่ขึ้น error
- AiConsentPrompt เลิกเด้งทุกแท็บ เหลือในขั้น 4 และหน้าตั้งค่า
- ตัวเลือกหมวดใน AddSheet/EditSheet ซ่อนหมวดที่ซ่อน · /app/start?preview=1 ใช้ fixture
- Vitest: ข้ามทุกขั้นแล้วจบได้ · ไม่มี AI ไม่มีขั้น 4 · ซ่อน/เลิกซ่อนหมวด · sendMessages ล้มแล้วไปสรุป

### ห้ามพัง
- LIFF verify ทุก request · exact keys · body cap · เงินเป็น satang · หมวด custom ไม่ซ่อนผ่านทางนี้
- invariant ของ rules parser และ Delete All แบบผูกช่องทาง

### ด่านตรวจ
1. pytest -q, npm test, npm run build ผ่าน และมากกว่า baseline
2. preview 320 และ 375 px ทั้งสองธีม ถ่ายภาพทุกขั้น · card_preview.py --validate การ์ดพร้อมแล้ว
3. AskUserQuestion ให้เจ้าของดูภาพก่อน merge

### จบงาน
- AGENTS.md: route ใหม่ ตาราง คำสั่ง "ตั้งค่าหมูตุ๋นเสร็จแล้ว" · อัปเดตตาราง phase · commit/merge/push
```

## Phase 3: ต้อนรับแบบการ์ดเลื่อน

```text
/goal MooTun Cards Phase 3: เปลี่ยนคำตอบตอนแอดเพื่อนและคำสั่ง "เริ่มใช้งาน" เป็นการ์ดทักทาย 1 ใบ + การ์ดเลื่อน 5 ใบที่มีภาพประกอบและปุ่ม "เริ่มใช้งาน (1 นาที)" เปิด /app/start ตัดข้อความต้อนรับยาวเดิมทิ้ง ผ่านด่านตรวจแล้ว merge/push

### อ่านก่อน
- AGENTS.md · plan/active/cards_everywhere_goal_prompts.md หัวข้อ "กติกาการ์ด" "ท่าหมู" "การ์ดต้อนรับ" · ref_gap_audit.md หัวข้อ Welcome on follow
- ดูช่วงต้อนรับใน ref-video-and-rich-menu-line/ref (1).mp4 ด้วย skill see
- app.py (follow ใน _process_webhook_event, start_loading ใน line_webhook) · messages.format_onboarding_welcome/usage · test_onboarding.py · icons/render.py · richmenu/build_images.py · media.py
- branch cards/phase-3 · baseline pytest -q

### งาน
1. "..." ตอนแอดเพื่อน: เรียก start_loading กับ follow ที่ยังไม่เคยเห็นด้วย ล้มเหลวไม่ขวางคำตอบ
2. follow และ "เริ่มใช้งาน" ตอบ 2 message:
   - notice_card info ท่า wave หัว "สวัสดีครับ หมูตุ๋นเอง" บรรทัดเดียว "ช่วยจดรายรับรายจ่าย แค่พิมพ์ในแชต"
   - carousel 5 ใบตามตาราง "การ์ดต้อนรับ": hero ภาพประกอบ · หัวข้อตัวหนาและบรรทัดรองเป็นตัวหนังสือ Flex · ปุ่มชมพู "เริ่มใช้งาน (1 นาที)" → https://liff.line.me/<LIFF_ID>/start · ไม่มี LIFF ID ให้เป็น [ลองจดเลย] postback richmenu=compose + openKeyboard
3. "เริ่มใช้งาน" ที่มีคำต่อท้ายยังตอบวิธีใช้ แต่เป็นการ์ด ask
4. ภาพประกอบ: สคริปต์ dev welcome_images.py ใช้ Playwright Chromium แบบ icons/render.py (Pillow ไม่มี raqm วาดสระไทยซ้อนพัง) · render HTML ต่อใบ: พื้นชมพูแบรนด์ มือถือจำลองที่วาดแชตและการ์ดของเราตามจริงด้วย HTML/CSS + หมูท่าที่ตรงเรื่อง · ไม่มีตัวหนังสือหัวข้อในภาพ · ส่งออก JPEG สัดส่วนเดียวกันทุกใบ (ใส่ aspectRatio ให้ตรง) ไม่เกิน 300 KB · ชื่อ media/welcome-<n>.<8 hex>.jpg และขยาย MEDIA_NAME · ไม่มีไฟล์ bubble ยังสวยแบบไม่มี hero
5. ใบ 5 มีบรรทัดเล็ก "ข้อมูลแยกตามบัญชี LINE ลบได้ทุกเมื่อ"
6. ตรวจซ้ำว่าไม่มีการ์ด AI ต่อท้าย (Phase 1 ตัดแล้ว)
7. ลบ format_onboarding_welcome ที่ไม่มีใครใช้ ข้อความ altText ใหม่สั้นๆ เช่น "หมูตุ๋นมาแล้ว! เลื่อนดูว่าทำอะไรได้บ้าง"

### ห้ามพัง
- test_onboarding: dedupe, replay จาก cache, หลาย event ในก้อนเดียว, Delete All แล้วเริ่มใหม่ ยังผ่านโดยคาด flex แทน text
- reply ไม่เกิน 5 message · carousel ไม่เกิน 12 bubble · Delete All สำเร็จแล้วไม่ชวนอะไรต่อ
- คำ "เริ่มใช้งาน" ยังเป็นคำสั่งเดิมใน parser และ typo_match

### ด่านตรวจ
1. pytest -q ผ่านและมากกว่า baseline
2. card_preview.py --validate ชุดต้อนรับทั้งชุด · มี env ให้ --push เข้าแชตเจ้าของ
3. เปิดภาพประกอบทั้ง 5 ใบให้เจ้าของดู แล้ว AskUserQuestion ขอ OK คำและภาพก่อน merge

### จบงาน
- AGENTS.md: ต้อนรับใหม่ media/welcome-* สคริปต์ภาพ · อัปเดตตาราง phase · commit/merge/push
```

## Phase 4: text ที่เหลือเป็นการ์ด

```text
/goal MooTun Cards Phase 4: เปลี่ยนทุกคำตอบแชตที่ยังเป็น text เป็นการ์ดสั้นมีหมูตาม "กติกาการ์ด" จนไม่มี message type text เหลือ ผ่านด่านตรวจแล้ว merge/push

### อ่านก่อน
- AGENTS.md · plan/active/cards_everywhere_goal_prompts.md หัวข้อ "กติกาการ์ด" "ท่าหมู"
- messages.py ทั้งไฟล์ · app.py (handle_text_message, handle_postback, ค่าคงที่ reply เช่น PENDING_ACTION_RETRY_REPLY) · flex.py · replies.py · dashboard.py · test_chat_cards_webhook.py
- branch cards/phase-4 · baseline pytest -q

### ขั้นแรก: สำรวจ
หาทุกที่ที่คืน str ให้ผู้ใช้ (format_*, ค่าคงที่, f-string) เขียนตาราง "ผลสำรวจ text" ต่อท้ายไฟล์ prompt นี้: ฟังก์ชัน → kind → ท่า → ปุ่ม แล้วทำทีละกลุ่ม commit ละกลุ่ม

### กลุ่ม
1. อ่านไม่ออก และ FRIENDLY_REASONS → oops/ask ท่า confused + ปุ่มตัวอย่างแบบ fillInText (ห้ามส่งจริง) + [ช่วยเหลือ]
2. ถามต่อ (กี่บาท รายรับหรือจ่าย conflict followup ไม่ครบ ชื่อบัญชีไม่รู้จัก) → ask ท่า ask คง quick reply เดิมทั้งหมด
3. ยืนยันลบ ลบทั้งหมด ยกเลิก เอาคืน หมดเวลา → warn/info ท่า warn · ปุ่มเป็น message action ส่ง "ยืนยัน" และ "ยกเลิก" ตรงตัวเดิม · ลบทั้งหมดยังบอกจำนวนรายการและว่าเอาคืนไม่ได้
4. เป้าออม ตั้ง เพิ่ม ดู ไม่มีเป้า ถึงเป้า → การ์ดมีแถบความคืบหน้า ท่า savings/celebrate
5. รายการล่าสุด → การ์ดรายการไม่เกิน 10 แถว ไอคอนหมวด ยอดสีตามประเภท ไม่มีหมู
6. ยอดบัญชี → การ์ดบัญชี
7. ส่งออก CSV → ปุ่ม [ดาวน์โหลด] แบบ uri ไม่โชว์ลิงก์ดิบ บอกว่าใช้ได้ 10 นาที
8. เสนอแนะ แจ้งปัญหา (วิธีใช้ สำเร็จ รหัสอ้างอิง ยาวเกิน) → info/success ท่า help
9. ช่วยเหลือและ 5 หัวข้อ → การ์ดท่า help (privacy ใช้ท่า privacy) ย่อเหลือไม่เกิน 3 บรรทัด คง chips เดิม
10. ที่เหลือ: retry ของ OCC · batch error ต้องยังบอกเลขบรรทัด · ข้อความจำกัดต่างๆ

### หลักร่วม
- altText = ข้อความเดิม (ย่อได้) ใช้กับแจ้งเตือนและ replay · คง _with_help_chips
- เทสต์เดิมที่เช็ค text ให้เช็ค altText แทนโดยเข้มเท่าเดิม

### ห้ามพัง
- invariant ของ parser, pending, OCC, Delete All ผูกช่องทาง (ปุ่มยืนยันส่งข้อความเดิมเป๊ะ)
- altText ไม่เกิน 400 · ป้าย quick reply ไม่เกิน 20 UTF-16 · การ์ดสรุป (dashboard) และการ์ดจดเดิมคงหน้าตา

### เทสต์ใหม่
- ยิงอินพุตครอบทุกกลุ่มผ่าน webhook แล้ว assert ทุก message เป็น flex และไม่มี emoji ในตัวการ์ด
- เทสต์ไล่ชื่อ format_* ทุกตัวใน messages.py แล้วฟ้องถ้าตัวไหนยังคืน Reply ที่ไม่มีการ์ด หรือไม่มีใครใช้

### ด่านตรวจ
1. pytest -q ผ่านและมากกว่า baseline
2. card_preview.py --validate ทุก template · มี env ให้ --push ทุกกลุ่มเข้าแชตเจ้าของ
3. AskUserQuestion ให้เจ้าของดูทีละ 3-4 กลุ่มก่อน merge

### จบงาน
- AGENTS.md (คำตอบทุกแบบเป็นการ์ด) · อัปเดตตาราง phase · commit/merge/push
```

## Phase 5: ขัดเกลา + ทดสอบ LINE จริง

```text
/goal MooTun Cards Phase 5: ใส่ท่าหมูจริงที่เจ้าของคัดให้ครบทุกการ์ด ตรวจทั้งเส้นทางบน LINE จริง แก้ที่เจอ แล้วปิดงานการ์ดทั้งระบบ

### อ่านก่อน
- AGENTS.md · plan/active/cards_everywhere_goal_prompts.md ทั้งไฟล์ (ตาราง phase และผลสำรวจ text) · media.py · card_preview.py
- branch cards/phase-5 · baseline pytest -q, npm test, npm run build

### งาน
1. เทียบตาราง "ท่าหมู" กับไฟล์ใน media/ · ท่าที่ยังขาดใช้ท่าสำรองและรายงานเจ้าของ
2. ไม่บังคับ: หมูโบกมือแบบเคลื่อนไหว (APNG) บนการ์ดทักทาย · ตรวจขีดจำกัดขนาดและ animated ในเอกสาร LINE Messaging API ก่อน เกินให้ข้าม
3. ตรวจขนาดรูปทุกไฟล์ใน media/ และเวลาตอบ (ช้ากว่าเดิมไม่เกิน LOADING_MIN_SECONDS)
4. card_preview.py --validate ทุก template ทั้งระบบ
5. เขียน checklist ทดสอบมือถือลงไฟล์ prompt นี้ ให้เจ้าของติ๊ก บนบัญชี LINE ที่ยังไม่เคยแอด ทั้ง iPhone และ Android ทั้งธีมมืดและสว่าง:
   แอดเพื่อน → เห็น "..." → การ์ดทักทาย + การ์ดเลื่อน → เริ่มใช้งาน → LINE ขอสิทธิ์ → 5 ขั้น → การ์ดพร้อมแล้ว → จด "ข้าว 50" → พิมพ์มั่วที่มีตัวเลข → การ์ดขอใช้ AI → เปิด AI → การ์ดเปิดระบบ AI → ส่งซ้ำ → การ์ดเสนอ → บันทึก → ลบ → เอาคืน → ลบข้อมูลทั้งหมด → แอดใหม่
   ทุกจุดดู: อ่านง่าย ปุ่มกดง่าย หมูไม่ทับตัวหนังสือ แจ้งเตือนอ่านรู้เรื่อง
6. รอผลจากเจ้าของ แก้ที่เจอทีละข้อ commit ละเรื่อง

### ห้ามพัง
- ทุก invariant ใน AGENTS.md · ห้ามเปลี่ยนคำหรือ flow ที่เจ้าของ OK ไปแล้วใน Phase 1-4 โดยไม่ถาม

### ด่านตรวจ
- pytest -q, npm test, npm run build ผ่าน · validate ทุกการ์ด · checklist มือถือเจ้าของติ๊กครบ

### จบงาน
- AGENTS.md และ memory (บันทึกการตัดสินใจใหม่ถ้ามี) · ตาราง phase เป็น "เสร็จ" · commit/merge/push
```

## ผลสำรวจ text (Phase 4)

สำรวจ 2026-12-15 ก่อนเริ่ม: ทุกจุดใน `app.py` ที่คืน `str` หรือ `Reply` ไม่มี Flex · altText ของทุกการ์ดคือข้อความเดิมของ `messages.format_*` (ตัด emoji ให้เหลือไม่เกิน 1 ตัว) ส่วนตัวการ์ดใช้คำสั้นใน `messages.Card`

| กลุ่ม | ข้อความเดิม (ที่มา) | kind | ท่า | ปุ่ม |
|---|---|---|---|---|
| 1 | อ่านไม่ออก (`format_unknown_message`, `FRIENDLY_REASONS`) | oops (ทั่วไป) · ask (มีเหตุผล) | confused | [ลองพิมพ์ ข้าว 50] fillInText · [ช่วยเหลือ] |
| 2 | ถามจำนวนเงิน / รายรับหรือรายจ่าย (`format_pending_transaction_prompt`) | ask | ask | ไม่มีปุ่ม คง quick reply [รายจ่าย][รายรับ] |
| 2 | ข้อมูลไม่ตรง / ตอบไม่ครบ (`format_pending_conflict`, `format_invalid_followup`) | ask | ask | [ยกเลิก] ส่ง "ยกเลิก" |
| 2 | ชื่อบัญชีไม่รู้จัก (`_account_prompt`) | ask | ask | quick reply ชื่อบัญชีเดิมทั้งหมด |
| 3 | ยืนยันลบ (`format_delete_confirmation_prompt`) | warn | warn | [ยืนยัน] แดง · [ยกเลิก] ส่งข้อความเดิม + คง quick reply |
| 3 | ยืนยันลบทั้งหมด (`format_delete_all_confirmation_prompt`) | warn | warn | เหมือนข้างบน · บอกจำนวนรายการและเอาคืนไม่ได้ |
| 3 | ยังไม่ได้ยืนยันลบ · ยกเลิกลบ · ไม่พบรายการ · กู้คืนหมดเวลา · ชนกัน · ไม่มีอะไรให้ลบ | warn / info / oops | warn · restore · oops · delete · ask | [ยืนยัน][ยกเลิก] เฉพาะ "ยังไม่ได้ยืนยัน" |
| 3 | หมดเวลาคำสั่งลบ (`PENDING_ACTION_EXPIRED_REPLY`, `format_delete_all_expired`) | oops | oops | [ลบล่าสุด] / [ลบข้อมูลทั้งหมด] ส่งคำสั่งเดิม |
| 3 | ลบทั้งหมดสำเร็จ · ยกเลิก · ไม่มีข้อมูล | success / info | delete · restore · help | — |
| 3 | ลบสำเร็จแบบไม่มีเอาคืน (`_deleted_reply` ไม่มี action) | การ์ดลบเดิม ไม่มีปุ่มเอาคืน | delete | — |
| 4 | เป้าออม ตั้ง / เพิ่ม / ดู / ถึงเป้า (`format_savings_*`) | success / info | savings · celebrate | แถบความคืบหน้า (`flex.savings_card`) |
| 4 | ยังไม่มีเป้า (`format_no_savings_goal`) | info | savings | [ลองตั้งเป้าหมาย] fillInText |
| 5 | รายการล่าสุด (`format_recent_transactions`) | การ์ดรายการ ≤10 แถว ไอคอนหมวด ยอดสีตามประเภท | ไม่มีหมู | [ดูรายการทั้งหมด] LIFF |
| 5 | รายการล่าสุดว่าง | info | ask | [ลองพิมพ์ ข้าว 50] |
| 6 | ยอดบัญชี | การ์ดบัญชีเดิม (`dashboard.account_card`) | ไม่มีหมู | [ดูบัญชี] LIFF |
| 7 | ส่งออก CSV (`format_export_link`) | success | ready | [ดาวน์โหลด] uri · ไม่โชว์ลิงก์ · ใช้ได้ 10 นาที |
| 7 | ไม่มีรายการ · ส่งออกไม่ได้ | info / oops | ask / oops | — |
| 8 | เสนอแนะ วิธีใช้ / คะแนนผิด / ยาวเกิน / สำเร็จ | info / ask / success | help | [ลองพิมพ์ เสนอแนะ 5] fillInText |
| 8 | แจ้งปัญหา วิธีใช้ / ยาวเกิน / สำเร็จพร้อมรหัสอ้างอิง | info / ask / success | help | — |
| 9 | ช่วยเหลือ (`format_help_message`) | info | help | quick reply 5 หัวข้อเดิม |
| 9 | หัวข้อช่วยเหลือ 5 หัวข้อ (`HELP_TOPIC_TEXT`) | info (≤3 บรรทัด) | help · privacy | chips 5 หัวข้อ (เติมตอนส่ง) |
| 10 | ส่งซ้ำ (OCC, `PENDING_ACTION_RETRY_REPLY`) | warn | oops | — |
| 10 | แบตช์ผิดบรรทัด (`format_batch_error`) | ask | confused | quick reply ชื่อบัญชีถ้าชื่อไม่รู้จัก · หัวการ์ดบอกเลขบรรทัด |
| 10 | แบตช์สำเร็จ (`format_batch_confirmation`) | การ์ดรายการ + ยอดรวม | ไม่มีหมู | [ดูรายการทั้งหมด] LIFF |
| 10 | ยกเลิกรายการค้าง · ไม่มีรายการให้แก้ไข | info | restore · ask | — |
