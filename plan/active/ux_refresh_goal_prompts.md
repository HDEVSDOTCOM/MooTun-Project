# MooTun UX Refresh: ลำดับ phase และชุด prompt สำหรับ `/goal`

สร้าง 2026-12-13 · แผนแม่บทที่ทุก prompt อ้างถึง: `plan/active/ux_refresh_design_brief.md`

## ตาราง phase

เรียงจากสิ่งที่คนวิจารณ์และสิ่งที่คนใน LINE เห็นทุกวันก่อน งานที่ต้องเพิ่มตารางในฐานข้อมูลอยู่ท้าย หยุดที่ phase ไหนแอปก็ยังใช้งานได้ครบ

| ลำดับ | Phase | ระดับ | ได้อะไรเมื่อจบ | สถานะ |
|---|---|---|---|---|
| 1 | หน้าตาใหม่ + dark mode | P0 | การ์ดหลักสีประจำแท็บ ยอดเงินตัวหนา ไอคอนและสีประจำหมวด รายจ่ายแดง · ธีมมืดโกโก้อมพลัม ตามเครื่องหรือเลือกเอง | หน้าสรุปพร้อมรีวิว G1 · รอทดสอบ LINE บน iOS/Android (G2) |
| 2 | Dashboard ในแชต | P0 | พิมพ์ `สรุป` หรือกด rich menu แล้วได้การ์ดเลื่อน (ยอดเดือน หมวด หมูตุ๋นบอก เป้าออม ปฏิทิน) | ทำการ์ดและข้อมูลใช้ร่วมกันแล้ว · LINE validate ผ่าน · รอเจ้าของทดสอบแชตจริง (G3) ก่อน merge |
| 3 | Mini App น่าใช้ | P1 | ปุ่ม + กลางแถบล่างทุกหน้า ปุ่มลัด คำทักทายและคำแนะนำ ปฏิทินรายวัน กราฟเทียบเดือนก่อน เช็กลิสต์ สตรีค | ทำเสร็จ รอ merge/ทดสอบ LINE จริง · Vitest 148 → 192 ผ่าน · รอรัน pytest ชุดเต็มใน final review |
| 4 | จดง่ายขึ้น + AI ช่วยอ่าน | P1 | ใส่เวลาได้ บอทจำคำจากที่ผู้ใช้แก้ จับคำพิมพ์ผิดแบบปลอดภัย · Claude Haiku ช่วยอ่านเมื่อกฎไม่เข้าใจ (ยินยอมก่อน ยืนยันก่อนบันทึก) | ยังไม่เริ่ม |
| 5 | หมวดหมู่สร้างเอง | P2 | เพิ่ม/แก้/ลบหมวดของตัวเอง เลือกไอคอนและสี ใส่คำที่ใช้จับหมวด | ส่วน A, ไอคอน การ์ดแชต และเอกสารเสร็จ · รอ Mini App และด่านตรวจก่อน merge |
| 6 | บัญชีแยกกระเป๋า | P2 | บัญชีเงินเก็บ ค่ากิน หนี้ มียอดของตัวเอง โอนระหว่างบัญชีได้ จด "ได้เงิน 200 เข้าเงินเก็บ" ได้ | ยังไม่เริ่ม |
| 7 | Google Sheets | P2 | แชร์ชีตให้บอทแล้วทุกรายการไหลเข้าชีตเอง หลายคนใช้ชีตเดียวกันได้ (งานเงินโรงเรียน) · ส่งออกลงชีต | เสร็จและ merge แล้ว · **G4 ยังค้าง** (เจ้าของใส่ `GOOGLE_SERVICE_ACCOUNT_JSON` แล้วลองชีตจริง 2 บัญชี) |

**ผลตรวจ Phase 3 (ก่อน merge)** · Baseline จาก `4739ed2` ก่อนเริ่ม Part A

| คำสั่ง | Baseline | หลังทำ |
|---|---|---|
| `pytest -q` | ผ่าน 1,654 เทสต์ + 206 subtests | เทสต์ที่เกี่ยวข้องกับ API ผ่าน 130 เทสต์ (`test_webapp_insights.py`, `test_webapp_reads.py`, `test_insights.py`, `test_repository.py`); รอผลชุดเต็มจาก final review |
| `npm test --prefix frontend` | ผ่าน 148 เทสต์ (16 ไฟล์) | ผ่าน 192 เทสต์ |
| `npm run build --prefix frontend` | — | ผ่าน |

ตรวจหน้าและปุ่มใน preview ที่ 320 และ 375 px ทั้งสองธีมแล้ว; การตรวจนี้ใช้ข้อมูลจำลอง ไม่ใช่การทดสอบใน LINE จริง

## งานที่เจ้าของทำได้เลย (ไม่ต้องรอ phase)

1. เตรียม iPhone และ Android ที่ลง LINE ไว้ลองธีมมืดใน Mini App → phase 1
2. พอ phase 2 ขอ ก็รัน workflow "Deploy rich menu" แบบไม่ติ๊ก dry run → phase 2
3. สร้าง API key ที่ console.anthropic.com ตั้งเพดานค่าใช้จ่ายรายเดือนในบัญชี แล้วใส่ `ANTHROPIC_API_KEY` บน Vercel → phase 4
4. Google Cloud: สร้างโปรเจกต์ เปิด Google Sheets API สร้าง service account ดาวน์โหลดไฟล์ JSON แล้วใส่ทั้งก้อนใน `GOOGLE_SERVICE_ACCOUNT_JSON` บน Vercel → phase 7
5. เตรียม Google Sheet ทดสอบ 1 ไฟล์ และบัญชี LINE ทดสอบ 2 บัญชี → phase 7

## วิธีใช้

1. ให้ `git status` สะอาดก่อนเริ่มแต่ละ phase
2. คัดลอกกล่องของ phase ที่จะทำ (รวม `/goal` บรรทัดแรก) ไปวางในแชต แล้วปล่อยให้ทำจนผ่านด่านตรวจและ push
3. ทำตามลำดับ 1 → 7 · prompt แต่ละกล่องยาวไม่เกิน 8,000 ตัวอักษร รายละเอียดเต็มอยู่ในแผนแม่บท
4. รูปเรฟอยู่ `ref-fintech/` ในเครื่องเท่านั้น (ไม่ขึ้น git) ถ้าไม่มีก็แตกจาก `C:\Users\heart\Downloads\ref Mootun.rar` หรือทำต่อได้เลย เพราะแผนแม่บทเขียนแนวไว้เป็นคำแล้ว
5. push ขึ้น main = Vercel deploy จึง push หลังผ่านด่านตรวจเท่านั้น

---

## Phase 1 (P0): หน้าตาใหม่ + dark mode

```text
/goal MooTun UX Refresh Phase 1: เปลี่ยนหน้าตา Mini App ให้มีลำดับชั้นชัด (การ์ดหลักสีประจำแท็บ ยอดเงินตัวหนา ไอคอนและสีประจำหมวด รายจ่ายสีแดง ปุ่มแบ่งระดับ) และเพิ่ม dark mode โทนโกโก้อมพลัม ให้เสร็จ ผ่านด่านตรวจทุกด่าน แล้ว merge เข้า main และ push

### 1. อ่านก่อนแก้โค้ด
1. AGENTS.md · plan/active/ux_refresh_design_brief.md หัวข้อ 1 (ข้อตกลง), 3 (สาเหตุ), 4 (เรฟ), 5 (token), 6 (component) ถ้าขัดกับ prompt นี้ให้ยึด brief
2. memory match-the-ref-exactly: คงโครงของป้านวล (แท็บ ลำดับบล็อก flow แก้/ลบ) แต่หน้าตาเปลี่ยนได้ · memory svg-icons-not-emoji
3. โค้ด: frontend/src/index.css (@theme), main.tsx (ฟอนต์), components/ui.tsx (Card, CardTitle, Segmented, ปุ่ม), TabBar.tsx, TransactionRow.tsx, MonthPicker.tsx, AddSheet.tsx, EditSheet.tsx, TransactionSheetFields.tsx, routes/ ทุกแท็บ, charts.ts, money.ts, session.tsx, frontend/index.html (meta theme-color), taxonomy.py (categories(): รายจ่าย 9 รายรับ 5), icons/*.svg, frontend/src/test/screens.test.tsx
4. ถ้ามี ref-fintech/ ดู Cleo AI iOS Budget 1–6, Neo Financial iOS 341, Aave iOS 92, Stake iOS Manage 3–4, Revolut Web 48
5. สร้าง branch ui-refresh/phase-1 · รัน pytest -q, npm test --prefix frontend, npm run build --prefix frontend จดจำนวนเทสต์ baseline

### 2. ส่วน A: token + ธีม + ฟอนต์ + ที่ดูหน้าจอ (commit แยก)
- index.css: token ตามความหมายทั้งสว่างและมืดตามหัวข้อ 5 (canvas, card, inset, hero ของสรุป/วิเคราะห์/การออม พร้อมสีตัวหนังสือบน hero, ink/ink-2/muted, line, brand, income/income-ink, expense/expense-ink, หมวด 14 สีพร้อมสีพื้นอ่อน) · มืดอยู่ใต้ [data-theme="dark"]
- ธีม: ตั้งค่ามี Segmented "ระบบ / สว่าง / มืด" เก็บใน localStorage key mootun:theme (จำแค่ธีม ไม่ใช่ข้อมูลการเงิน แก้ข้อความความเป็นส่วนตัวในหน้าตั้งค่าให้ตรง) · ตั้ง data-theme ใน main.tsx ก่อน render ห้าม inline script ใน index.html · ระบบ = ตาม prefers-color-scheme และฟังการเปลี่ยนระหว่างใช้งาน · ไม่รู้ = สว่าง · ค่าแปลกใน localStorage = ระบบ · meta theme-color ตามธีม
- charts.ts อ่านสีจาก CSS variable แล้ววาดใหม่เมื่อธีมเปลี่ยน · ค้นสีที่ hard-code ใน frontend/src (#…, rgba( ในคลาสและ style) แทนด้วย token ทั้งหมด
- ฟอนต์ IBM Plex Sans Thai เพิ่ม 600/700 (thai + latin) ใช้ family เดียว
- preview สำหรับ dev: เปิดหน้าด้วยข้อมูลปลอมได้เฉพาะ import.meta.env.DEV (เช่น /app/summary?preview=1 ข้าม LIFF ใช้ fixture ใน src/dev/) · build จริงต้องไม่มีโค้ดหรือ fixture นี้ (ค้นใน webapp/dist ยืนยัน) · ใช้ถ่ายภาพหน้าจอด้วย Playwright

### 3. ส่วน B: component + ทุกแท็บ (commit แยก)
- component ตามหัวข้อ 6: HeroCard (สีตามแท็บ มีไทล์ขาวซ้อน), Amount (เครื่องหมาย −/+ เสมอ รายจ่ายแดง รายรับเขียว น้ำหนัก 700 สตางค์เล็กราว 0.6em คงเหลือติดลบเป็นแดงพร้อมคำ), CategoryIcon (กล่องสีอ่อน + ไอคอน 14 หมวด หมวดที่ไม่รู้จักใช้ไอคอนอื่นๆ), DeltaPill (↗/↘ + คำไทย เช่น "มากกว่าเดือนก่อน 12%"), ShareBar (แท่งเดียวแบ่งสีตามหมวด + legend), EmptyState (รูปหมูที่มี + ข้อความ + ปุ่มไปต่อ), ปุ่ม 4 ระดับ (หลัก pill ชมพู, tonal, ghost, อันตราย) · Segmented เปลี่ยนเป็น pill ตัวที่เลือกเป็นสีทึบ
- ไอคอนหมวด 14 แบบวาดเป็น SVG ใน icons/ แล้วทำเป็น React component จาก path เดียวกัน
- นำร่องหน้าสรุปก่อน: hero ชมพู (คงเหลือตัวใหญ่ + ไทล์รายจ่าย/รายรับ) · หมวดมีไอคอน แถบสีของหมวด และ ShareBar · รายการล่าสุดมีไอคอนหมวด · ถ่ายภาพก่อน/หลังที่ 375px ทั้งสองธีม แล้วหยุดรอเจ้าของตกลง (G1) ก่อนทำแท็บอื่น
- หลังเจ้าของตกลง: วิเคราะห์ (hero พลัม กราฟใช้สี token หมวดมีไอคอนและสี), รายการ (แถวมีไอคอน ยอดสีตามประเภท ยอดรวมรายวัน), การออม (hero มินต์ วงแหวน ออมแล้ว/เหลือ), ตั้งค่า (กลุ่มเมนูชัด ลบทั้งหมดเป็นปุ่มอันตราย), sheet เพิ่ม/แก้ (ไทล์รายจ่ายแดง/รายรับเขียวแบบป้านวล), TabBar
- เส้นประเหลือเฉพาะการ์ดหลักหน้าสรุป (ลายใบเสร็จ) ที่อื่นใช้ระยะห่างหรือเส้นทึบจาง
- เทสต์: Amount (เครื่องหมาย สี ติดลบ) · CategoryIcon หมวดไม่รู้จัก · ธีม (ระบบ/สว่าง/มืด จำได้หลังเปิดใหม่ ค่าแปลก) · เทสต์ contrast อ่าน token จาก index.css คำนวณ WCAG คู่ที่ใช้จริงทั้งสองธีม รวมบน hero (ตัวหนังสือ ≥ 4.5, ไอคอนและขอบ ≥ 3)

### 4. ห้ามพัง
- ยอดเงินแสดงจากสตริงของ API ผ่าน money.ts เท่านั้น ห้ามคำนวณด้วย float · แท็บใน TabBar ต้องตรง SPA_TABS ใน webapp_routes.py · ไม่แตะ backend
- สีแท็บใช้กับ hero เท่านั้น ปุ่ม ลิงก์ และสีเงินเหมือนกันทุกแท็บ · ชมพูแบรนด์ = ปุ่มหลัก ไม่ใช้กับยอดรายจ่าย · ไม่สื่อด้วยสีอย่างเดียว มีเครื่องหมายและคำเสมอ
- บรรทัดไทย ≥ 1.6 · ปุ่ม ≥ 44px · reduced motion · 320px ไม่ล้น · ไอคอน SVG ไม่ใช้ emoji

### 5. ด่านตรวจ (ผ่านทั้งหมดก่อน merge)
1. pytest -q · npm test --prefix frontend (มากกว่า baseline ผ่านหมด) · npm run build --prefix frontend
2. ภาพหน้าจอทุกแท็บและ sheet เพิ่ม/แก้ ที่ 320 และ 375px ทั้งสองธีม ก่อน/หลัง ดูเองทุกภาพ: ไม่ล้น สระและวรรณยุกต์ที่ 600/700 ไม่ถูกตัด ตัวหนังสือไม่กลืนพื้น
3. G1 เจ้าของตกลงหน้าสรุป · G2 เจ้าของเปิดใน LINE iOS และ Android: ธีมตามเครื่องไหม สลับแล้วจำไหม (ทำไม่ได้ให้จดว่าค้าง ไม่นับว่าผ่าน)

### 6. ปิดงาน
- AGENTS.md (ธีม, token, preview dev, component ใหม่) · แก้สถานะ phase 1 ใน plan/active/ux_refresh_goal_prompts.md
- stage เฉพาะไฟล์ของงาน (ภาพหน้าจอไม่ commit) · commit ข้อความสั้นแบบ feat(webapp): … ไม่มีบรรทัด Co-Authored-By หรือ Generated with
- merge ui-refresh/phase-1 เข้า main → git pull --rebase --autostash → git push → ลบ branch → git status ต้องสะอาด
- รายงานท้าย: จำนวนเทสต์ก่อน/หลัง · ผลลองบนมือถือ · สิ่งที่ยังไม่ได้ลอง
```

---

## Phase 2 (P0): Dashboard ในแชต

```text
/goal MooTun UX Refresh Phase 2: ทำ dashboard ในแชต LINE ให้พิมพ์ "สรุป" หรือกด rich menu แล้วได้การ์ดเลื่อน (ยอดเดือน หมวด หมูตุ๋นบอก เป้าออม) และสร้างฟังก์ชันข้อมูลรายวันกับสตรีคที่ phase 3 จะใช้ต่อ ให้เสร็จ ผ่านด่านตรวจทุกด่าน แล้ว merge เข้า main และ push

### 1. อ่านก่อนแก้โค้ด
1. AGENTS.md (chat cards, Flex, rich menu, webhook, cache การตอบ) · brief หัวข้อ 1, 5 (สี), 7 (กฎคำแนะนำ)
2. memory match-the-ref-exactly: การ์ดจด/แก้/ลบคงแบบป้านวล ไม่แตะ
3. โค้ด: parser.py (CommandKind.MONTHLY_SUMMARY, คำ "สรุปเดือนนี้", _NON_ITEM_PREFIXES), app.py (ทางของ MONTHLY_SUMMARY, _with_help_chips, LOADING_MIN_SECONDS), flex.py (_bubble, _category_block, MonthTotal), replies.py, messages.py (format_monthly_summary, format_amount), media.py (ICONS, icon_urls), icons/render.py, repository.py (monthly_summary, category_totals, monthly_totals_series, list_month_transactions, get_savings_goal), richmenu_config.py (R1A, R3B), test_flex.py, test_chat_cards_webhook.py, test_richmenu.py, line_fakes.py
4. ถ้ามี ref-fintech/ ดู Cleo AI iOS Budget 1–2, PayPal iOS Home 2–4, Origin Web Spending 1, Stake iOS Manage 3
5. สร้าง branch ui-refresh/phase-2 · รัน pytest -q จด baseline

### 2. ส่วน A: ข้อมูลอ่านอย่างเดียว + คำแนะนำ (commit แยก)
- repository.py เพิ่ม fn อ่านอย่างเดียวที่ทั้งแชตและ Mini App ใช้: ยอดจ่าย/รับรายวันของเดือนนั้นและเดือนก่อน (satang วันตามเวลาไทย) · สตรีค = จำนวนวันติดกันที่ผู้ใช้จด (วันของ created_at ตามเวลาไทย) นับถึงวันนี้หรือเมื่อวาน · ยอดเดือนนี้เทียบเดือนก่อน ณ วันที่เดียวกัน
- insights.py ใหม่ เป็นฟังก์ชันล้วนไม่แตะ DB: รับข้อมูลจาก fn ข้างบน คืนคำทักทายตามเวลาไทย (เช้า/บ่าย/เย็น/ดึก) และคำแนะนำ 0–2 ข้อตามกฎหัวข้อ 7 · เสียงหมูตุ๋น สั้น · ข้อมูลไม่พอก็ไม่พูด · คาดการณ์ทั้งเดือนต้องบอกว่าเป็นค่าประมาณ
- เทสต์: เดือน 28/29/30/31 วัน · รอยต่อเที่ยงคืนเวลาไทย · สตรีคขาด/ต่อ · กฎแต่ละข้อตอนข้อมูลพอ/ไม่พอ · ยอด satang ตรงเป๊ะ

### 3. ส่วน B: การ์ด dashboard + rich menu (commit แยก)
- "สรุปเดือนนี้" (คำเดิม) และ "สรุป" (คำใหม่ ต้องตรงตัวทั้งข้อความ) ตอบเป็น Flex carousel · altText ใช้ข้อความสรุปเดิมจาก format_monthly_summary
- ใบ 1 ยอดเดือน: hero ชมพู คงเหลือตัวใหญ่ · รายจ่าย "−฿" แดง · รายรับ "+฿" เขียว · ป้ายเทียบเดือนก่อน ณ วันเดียวกัน (↗/↘ + คำ) · คำทักทาย
- ใบ 2 หมวด: 5 อันดับแรก ไอคอน PNG + แถบสีของหมวด วาดด้วย box คู่ใช้ flex ratio (ห้ามใช้ width %) ยอด 0 ไม่วาด
- ใบ 3 หมูตุ๋นบอก: สตรีค + คำแนะนำจาก insights.py
- ใบ 4 เป้าออม (มีเป้าเท่านั้น): ความคืบหน้า + ต้องออมเดือนละเท่าไรถึงทันกำหนด
- ปฏิทิน: ลองใบ 5 เป็นตาราง 7 คอลัมน์ ช่องเข้มตามยอดจ่าย ใส่ได้ก็ต่อเมื่อเดือนที่แย่สุด (6 สัปดาห์) ผ่าน validate และอ่านออกบนจอ 375px · ไม่ผ่านก็ใช้แถบ 7 วันล่าสุดแทน
- ทุกใบมีปุ่มเปิดแท็บ Mini App ที่ตรงกัน (ลิงก์ LIFF แบบใน richmenu_config) · ไม่มี LIFF ID = ปุ่ม message
- ไอคอนหมวด 14 แบบจาก phase 1 render เป็น PNG ด้วย icons/render.py เพิ่มชื่อใน media.ICONS · ไม่มีไฟล์ก็ไม่ใส่รูป
- สีในการ์ดใช้ค่าชุดเดียวกับ token ธีมสว่าง (การ์ด LINE ไม่มี dark mode)
- rich menu: R1A (สรุป หน้า 1) เปลี่ยนจากเปิดแท็บเป็น message "สรุปเดือนนี้" ให้ dashboard อยู่ในแชต ส่วนปุ่มในการ์ดพาไป Mini App · deploy เป็นงานเจ้าของ (G3)
- เทสต์: โครง carousel · payload ใหญ่สุด (ชื่อหมวดยาว ยอด 9 หลัก เดือน 6 สัปดาห์) · ไม่มีรายการ/ไม่มีเป้า · สีตรงตาราง · webhook ส่งซ้ำได้การ์ดเดิมจาก cache · quick reply ตามกฎเดิม · "สรุป" นำหน้าข้อความอื่นต้องไม่กลายเป็นรายการ

### 4. ห้ามพัง
- การ์ดจด/แก้/ลบไม่เปลี่ยนแบบ · parser ห้ามเดา · HMAC ก่อนเขียน dedupe เดิม · เงินเป็น satang
- fn ใหม่ใน repository อ่านอย่างเดียว ใช้ session ตามแบบเดิม · label quick reply ≤ 20 หน่วย UTF-16 · ไม่ใช้ emoji ในการ์ด · ข้อความไทยสั้น ตรง

### 5. ด่านตรวจ (ผ่านทั้งหมดก่อน merge)
1. pytest -q (มากกว่า baseline) · npm test และ npm run build --prefix frontend ยังผ่าน
2. Flex ทุกแบบส่ง POST https://api.line.me/v2/bot/message/validate/reply ได้ 200 (ใช้ channel token ของเจ้าของจาก env ไม่ส่งข้อความจริง ไม่ log token) · ไม่มี token ในเครื่องก็จดว่ายังไม่ได้ลอง
3. python richmenu_deploy.py --dry-run ผ่าน
4. G3 เจ้าของรัน workflow Deploy rich menu (ไม่ติ๊ก dry run) แล้วลองกดสรุปในแชตจริง

### 6. ปิดงาน
- AGENTS.md (คำสั่งสรุป, insights.py, ไอคอนใหม่, R1A) · PRODUCT_SPEC.md (คำสั่งสรุป) · แก้สถานะ phase 2 ใน plan/active/ux_refresh_goal_prompts.md
- stage เฉพาะไฟล์ของงาน · commit ข้อความสั้นแบบ feat(chat): … ไม่มีบรรทัด Co-Authored-By หรือ Generated with
- merge เข้า main → git pull --rebase --autostash → git push → ลบ branch → git status สะอาด
- รายงานท้าย: เทสต์ก่อน/หลัง · ผล validate · สิ่งที่ยังไม่ได้ลองในแชตจริง
```

---

## Phase 3 (P1): Mini App น่าใช้

```text
/goal MooTun UX Refresh Phase 3: เพิ่มของที่ทำให้ Mini App น่าใช้ (ปุ่ม + กลางแถบล่างทุกหน้า ปุ่มลัด คำทักทายและคำแนะนำจากหมูตุ๋น ปฏิทินรายจ่ายรายวัน กราฟยอดสะสมเทียบเดือนก่อน เช็กลิสต์เริ่มต้น สตรีค) ให้เสร็จทั้งสองธีม ผ่านด่านตรวจทุกด่าน แล้ว merge เข้า main และ push

### 1. อ่านก่อนแก้โค้ด
1. AGENTS.md (/api/me, ReadOnlySession, owner_with_query, SPA_TABS) · brief หัวข้อ 4, 6, 7
2. โค้ด: webapp_routes.py (route GET เดิม), webapp_auth.py, insights.py และ fn รายวัน/สตรีคใน repository.py จาก phase 2, frontend/src/api.ts, session.tsx (useMe), components/TabBar.tsx, AddSheet.tsx, routes/Summary.tsx, Analysis.tsx, Transactions.tsx, Savings.tsx (pacePlan), charts.ts, src/dev/ (preview จาก phase 1), test_webapp_reads.py
3. ถ้ามี ref-fintech/ ดู Origin Web Spending 1–5, PayPal iOS Home 1, Stake iOS Manage 2, X iOS 699, Cleo AI iOS Budget 1–2, Quicken Web Dashboard 4–6
4. สร้าง branch ui-refresh/phase-3 · รัน pytest -q, npm test --prefix frontend จด baseline

### 2. ส่วน A: API อ่านอย่างเดียว (commit แยก)
- GET /api/me/analytics/daily?month=YYYY-MM → ยอดจ่าย/รับรายวันของเดือนนั้นและเดือนก่อน เป็นสตริงทศนิยมแบบ route เดิม (satang ใช้วาดเท่านั้น)
- GET /api/me/insights → คำทักทาย คำแนะนำ 0–2 ข้อ สตรีค และเช็กลิสต์ 3 ข้อ (จดรายการแรก, ตั้งเป้าออม, จดติดกัน 3 วัน)
- เรียก fn จาก phase 2 ห้ามเขียน logic ซ้ำ · ReadOnlySession · query allowlist ต่อ route · เดือนผิดรูปแบบได้ 422 ข้อความไทย
- เทสต์แบบใน test_webapp_reads.py: เห็นเฉพาะข้อมูลตัวเอง · query แปลก · เดือนว่าง · ไม่มีการเขียน DB

### 3. ส่วน B: หน้าจอ (commit แยก)
- TabBar: ปุ่ม + ยกกลางแถบ (ระหว่างแท็บ 2 กับ 3) เปิด AddSheet ได้ทุกหน้า · เอา FAB เดิมในหน้ารายการออก · บันทึกแล้วรีเฟรชข้อมูลหน้าที่เปิดอยู่ · แท็บยังครบ 5 ตาม SPA_TABS · เนื้อหาท้ายหน้าไม่โดนปุ่มบัง
- หน้าสรุป: คำทักทาย + InsightCard ใต้ hero · ปุ่มลัด 4 ปุ่ม จดจ่าย (เปิด AddSheet แบบรายจ่าย) / จดรับ (แบบรายรับ) / ออม (ไปแท็บการออม) / ส่งออก CSV (POST /api/me/export เดิม) · เช็กลิสต์ "x/3" ซ่อนเมื่อครบ · StreakChip
- หน้าวิเคราะห์: ปฏิทินเดือน (ช่องเข้มตามยอดจ่าย แตะวันแล้วเห็นยอดและไปหน้ารายการที่เลื่อนถึงวันนั้น) · กราฟเส้นยอดสะสมเดือนนี้ (เส้นทึบ) เทียบเดือนก่อน (เส้นประ) ลงทะเบียน chart.js เพิ่มเฉพาะที่ใช้ · ประโยคกำกับว่า ณ วันนี้ใช้มากกว่า/น้อยกว่าเดือนก่อนเท่าไร
- หน้าการออม: การ์ดเป้าแบบ Quicken (ออมแล้ว / เหลือ / ออมเดือนละเท่าไรถึงทัน)
- เพิ่ม fixture ของ daily และ insights ใน preview dev
- เทสต์: ปุ่ม + เปิด sheet ได้ทุกแท็บ · เช็กลิสต์ซ่อนเมื่อครบ · ปฏิทินเดือน 28–31 วันและวันแรกของสัปดาห์ถูก · ปุ่มลัดพาไปถูกที่ · ไม่มีข้อมูลก็ไม่แสดงคำแนะนำ

### 4. ห้ามพัง
- ยอดที่แสดงเป็นสตริงจาก API ไม่คำนวณ float · route ใหม่ไม่เขียน DB · ผู้ใช้อื่นกับ id ที่ไม่มีได้ 404 เดียวกัน
- สีตาม token ทั้งสองธีม · ปุ่มทุกปุ่มทำงานจริง ทำไม่ได้ให้ซ่อน · reduced motion · 320px ไม่ล้น · ไอคอน SVG

### 5. ด่านตรวจ (ผ่านทั้งหมดก่อน merge)
1. pytest -q · npm test --prefix frontend (มากกว่า baseline) · npm run build --prefix frontend
2. ภาพหน้าจอสรุป วิเคราะห์ รายการ การออม และ sheet จากปุ่ม + ที่ 320 และ 375px ทั้งสองธีม ผ่าน preview ดูเองทุกภาพ
3. ทุกปุ่มใหม่กดแล้วไปถึงปลายทางจริง

### 6. ปิดงาน
- AGENTS.md (route ใหม่, ปุ่ม + กลาง, preview fixture) · แก้สถานะ phase 3 ใน plan/active/ux_refresh_goal_prompts.md
- stage เฉพาะไฟล์ของงาน · commit ข้อความสั้น ไม่มีบรรทัด Co-Authored-By หรือ Generated with
- merge เข้า main → git pull --rebase --autostash → git push → ลบ branch → git status สะอาด
```

---

## Phase 4 (P1): จดง่ายขึ้น + AI ช่วยอ่าน

**สถานะบน `ui-refresh/phase-4` (ก่อน final review):**

- **ส่วน A — เสร็จ:** เวลาแบบระบุชัด คำที่จำจากการแก้หมวด และการจับคำพิมพ์ผิดแบบไม่เดา
- **ส่วน B — โค้ดเสร็จ:** Claude Haiku ช่วยเสนอเฉพาะเมื่อกฎอ่านไม่ได้และผู้ใช้ยินยอมแล้ว ต้องกดบันทึกเอง ฟีเจอร์ปิดโดยค่าเริ่มต้น
- **ด่าน 2 — ผ่าน:** `python validate_cards.py` ส่งการ์ดตัวอย่างไปที่ LINE `validate/reply` ได้ HTTP 200 ทั้งสามกรณี (การ์ดยินยอม การ์ดยืนยันทั่วไป และการ์ดยืนยันขนาดสูงสุด) ไม่ได้ส่งข้อความไปยังแชตจริง
- **G4 — PENDING (เจ้าของระบบ):** ตั้ง `ANTHROPIC_API_KEY` เป็น secret และเปิด `AI_PARSER_ENABLED=on` บน Vercel แล้วทดสอบข้อความจริง 5 แบบในแชต ค่าเริ่มต้น `AI_TIMEOUT_SECONDS=3.5` ยังไม่ได้วัดกับ Anthropic จริง หากยังไม่มี key สามารถ merge ได้หลังด่านอื่นผ่าน โดยคงฟีเจอร์ปิดไว้ หากต้องการปิดให้ตั้ง `AI_PARSER_ENABLED=off` แล้ว redeploy
- **ด่าน 1 และการ merge/push:** รอ final review; ผลก่อนเริ่มงานอยู่ใน [phase4_baseline.md](phase4_baseline.md)

```text
/goal MooTun UX Refresh Phase 4: ทำให้การจดในแชตยืดหยุ่นขึ้นโดยไม่เดา (เวลาของรายการ บอทจำคำจากหมวดที่ผู้ใช้แก้ จับคำพิมพ์ผิดแบบปลอดภัย) แล้วเพิ่ม Claude Haiku ช่วยอ่านข้อความที่กฎอ่านไม่ออก โดยผู้ใช้ต้องยินยอมก่อนและกดยืนยันก่อนบันทึก ให้เสร็จ ผ่านด่านตรวจทุกด่าน แล้ว merge เข้า main และ push

### 1. อ่านก่อนแก้โค้ด
1. AGENTS.md ทั้งหมด โดยเฉพาะ Critical invariants (parser ห้ามเดา, pending draft, OCC, dedupe, delete-all แยกช่องทาง) · brief หัวข้อ 8 (contract) · PRODUCT_SPEC.md หัวข้อความเป็นส่วนตัว
2. โค้ด: parser.py (UnresolvedCommand, parse_followup, parse_batch, การอ่านวันที่), taxonomy.py (CATEGORY_RULES, categories), app.py (handle_text_message, ทาง pending, loading), repository.py (add_transaction, update_transaction, update_latest_transaction*, create_pending_action, create_pending_transaction, execute_delete_all), models.py, database.py (init_db, ADD COLUMN), postback.py (allowlist), flex.py, messages.py, webapp_edit.py, frontend AddSheet/EditSheet/TransactionSheetFields, benchmarks/evaluate_parser.py, test_parser.py, test_phase3_parser_guards.py
3. ใช้ skill claude-api ก่อนเขียนโค้ดเรียก Anthropic (ยืนยัน model id ของ Haiku และวิธี structured output)
4. สร้าง branch ui-refresh/phase-4 · รัน pytest -q และ benchmarks/evaluate_parser.py จดผล baseline

### 2. ส่วน A: ไม่ใช้ AI (commit แยก 3 ก้อน)
- A1 เวลา: คอลัมน์ transactions.occurred_time (TIME, nullable) ผ่าน init_db แบบ ADD COLUMN เดิม (pending และ snapshot ด้วยถ้าต้องพกเวลา) · อ่านเฉพาะเวลาที่ระบุชัด "14:30", "14.30", "บ่าย 2", "2 ทุ่ม", "ตี 1", "8 โมง" · "เมื่อเช้า" ได้แค่วันที่ ไม่ใส่เวลา · ตัวเลขเวลาห้ามกลายเป็นยอดเงิน (เทสต์ "ข้าว 50 บ่าย 2", "14:30 ข้าว 50") · แสดงเวลาในการ์ด รายการ Mini App และ CSV (ต่อท้ายคอลัมน์) · sheet เพิ่ม/แก้มีช่องเวลาไม่บังคับ · API รับ field ใหม่ตามกฎ exact keys
- A2 จำคำ: ตาราง user_keywords (line_user_id, keyword ที่ normalize, transaction_type, category, updated_at, unique ต่อผู้ใช้+keyword) · พอผู้ใช้แก้หมวดของรายการ (แชตหรือ Mini App) ก็จำ description ที่ normalize → หมวดใหม่ ล่าสุดชนะ · ไม่เกิน 500 คำต่อผู้ใช้ · ส่ง lexicon เข้า parser เป็นข้อมูล parser ยังเป็นฟังก์ชันล้วน · คำของผู้ใช้มาก่อน taxonomy · ตั้งค่ามีปุ่ม "ล้างคำที่จำไว้" · ลบข้อมูลทั้งหมดลบตารางนี้ด้วย
- A3 คำพิมพ์ผิด: เทียบเฉพาะคำชื่อรายการกับ keyword ของ taxonomy + lexicon ผู้ใช้ · ใช้เมื่อมี candidate เดียวที่ระยะ 1 (Damerau-Levenshtein) และคำยาว ≥ 4 ตัว · ห้ามใช้กับยอดเงิน คำบอกทิศทาง (จ่าย/รับ/ได้) และคำสั่ง
- เทสต์ทุกข้อ + ประโยคทั่วไปที่ต้องไม่กลายเป็นรายการ · benchmark ต้องไม่ต่ำกว่า baseline

### 3. ส่วน B: AI ช่วยอ่าน (commit แยก)
- ทำงานเมื่อครบทุกข้อ: AI_PARSER_ENABLED=on · มี ANTHROPIC_API_KEY · parser คืน UnresolvedCommand · ข้อความมีตัวเลขที่น่าจะเป็นเงิน · ผู้ใช้ยินยอมแล้ว · ยังไม่ถึงเพดาน
- ยินยอม: ครั้งแรกที่เข้าเงื่อนไข ตอบการ์ดบอกว่าจะส่งอะไรไปที่ไหน ปุ่ม [ยินยอม] [ไม่ใช้] (postback ใหม่ เพิ่มใน allowlist ของ postback.py) · เก็บผลพร้อมเวลา · ปิดได้ในตั้งค่า · ไม่ยินยอม = ตอบแบบ unresolved เดิม
- ส่งแค่ข้อความ วันที่ไทยวันนี้ และรายชื่อหมวด ห้ามส่ง LINE user ID · structured output: ประเภท, ยอด (สตริงทศนิยม), หมวด, รายละเอียด, วันที่, เวลา หรือ "ไม่แน่ใจ"
- ตรวจผลด้วย validator เดิม: ยอด Decimal → satang ไม่เกิน 9 หลัก · ประเภทถูก · หมวดอยู่ในรายชื่อ · วันที่อยู่ในช่วงเดียวกับ parse_occurred_on · ไม่ผ่าน = unresolved เดิม
- ผ่าน: เก็บเป็นข้อเสนอรอยืนยัน (pending action ชนิดใหม่ เช่น confirm_ai_tx ตามแบบ confirm_delete หรือ pending draft เลือกแล้วเขียนเหตุผลใน AGENTS.md) หมดอายุ 10 นาที แล้วตอบการ์ด "หมูตุ๋นเข้าใจว่า… ใช่ไหม" [บันทึก] [แก้] [ยกเลิก] · กดบันทึกถึงเขียน transaction (OCC กดซ้ำได้ผลครั้งเดียว) · แก้ = เปิด AddSheet ใน Mini App พร้อมค่าที่เสนอ · คำ "ยืนยัน" ที่พิมพ์ในแชตห้ามยืนยันข้อเสนอนี้
- เวลา: deadline รวมของการเรียก AI วัดจริงแล้วเลือก (ไม่เกิน 4 วินาที) เรียกนอก DB transaction · เกินเวลาหรือผิดพลาด = unresolved เดิม ห้ามตอบครั้งที่สอง · ใช้ loading indicator เดิม
- เพดาน: ต่อผู้ใช้ต่อวัน (env ค่าเริ่มต้น 20) และทั้งระบบต่อเดือน (env) นับในตาราง · ถึงเพดาน = unresolved เดิม บอกสั้นๆ วันละครั้ง
- ห้าม log ข้อความผู้ใช้หรือคำตอบ AI log แค่จำนวนครั้ง เวลา ผ่าน/ไม่ผ่าน · webhook ส่งซ้ำได้ reply เดิมจาก cache ไม่เรียก AI ซ้ำ · ลบข้อมูลทั้งหมดลบตารางยินยอมและตัวนับ
- อัปเดต AGENTS.md (invariant: กฎทำก่อนเสมอ AI แค่เสนอ ผู้ใช้ยืนยันก่อนบันทึก) · PRODUCT_SPEC.md ความเป็นส่วนตัว · .env.example (AI_PARSER_ENABLED, ANTHROPIC_API_KEY placeholder, เพดาน)
- เทสต์ด้วย fake client ไม่เรียก API จริง: ยังไม่ยินยอมไม่ส่ง · timeout ไม่บันทึกอะไร · ผลผิดรูป/หมวดไม่มี/ยอดเกินถูกปฏิเสธ · กดบันทึกซ้ำได้ครั้งเดียว · ยกเลิก · หมดอายุ · เพดาน · kill switch off ได้ผลเหมือนเดิมทุกตัวอักษร · redelivery ไม่เรียก AI · ไม่มี LINE ID ใน payload
- ขยาย benchmarks/evaluate_parser.py ให้เลือกรันโหมด AI ได้ (ต้องมี key) รายงาน % ของเคสที่กฎอ่านไม่ออกแล้ว AI เสนอถูก

### 4. ห้ามพัง
- parser ห้ามเดา AI เป็นอีกชั้นนอก parser · pending draft ไม่เกิน 1 ชิ้นต่อผู้ใช้ parse_followup ห้ามเอาข้อความมาต่อกัน · delete-all แยกช่องทางเหมือนเดิม
- เงินเป็น satang ผ่าน Decimal · HMAC ก่อนเขียน · การจดปกติต้องไม่ช้าลงเมื่อไม่ได้ใช้ AI

### 5. ด่านตรวจ (ผ่านทั้งหมดก่อน merge)
1. pytest -q (มากกว่า baseline) · benchmark โหมดกฎไม่ต่ำกว่า baseline · npm test และ npm run build --prefix frontend
2. การ์ดยินยอมและการ์ดยืนยันส่ง validate/reply ได้ 200 (ไม่มี token ก็จดว่ายังไม่ได้ลอง)
3. G4 เจ้าของใส่ ANTHROPIC_API_KEY บน Vercel แล้วลองข้อความจริง 5 แบบในแชต · ยังไม่มี key ให้ merge ได้ (ฟีเจอร์ปิดเอง) แต่จดว่าค้าง

### 6. ปิดงาน
- แก้สถานะ phase 4 ใน plan/active/ux_refresh_goal_prompts.md · stage เฉพาะไฟล์ของงาน ห้ามมี .env · commit ข้อความสั้น ไม่มีบรรทัด Co-Authored-By หรือ Generated with
- merge เข้า main → git pull --rebase --autostash → git push → ลบ branch → git status สะอาด
- รายงานท้าย: เทสต์และ benchmark ก่อน/หลัง · วิธีปิด AI (AI_PARSER_ENABLED=off บน Vercel) · สิ่งที่ยังไม่ได้ลองในแชตจริง
```

---

## Phase 5 (P2): หมวดหมู่สร้างเอง

**สถานะ Phase 5:** Mini App สร้าง แก้ และลบหมวดส่วนตัวได้ พร้อมแสดงหมวดในตัวเลือกรายการ การเปลี่ยนชื่อและลบหมวดเก็บยอดเดิมไว้ ถ้าคำจับคู่ใช้ได้ทั้งสองประเภท แชตเลือกหมวดตามทิศทางที่ผู้ใช้ระบุ ตรวจภาพหน้าจอที่ 320 และ 375 px ทั้งสองธีมแล้ว และ LINE `validate/reply` ตอบ HTTP 200 สำหรับการ์ดหมวดสร้างเอง ดูจำนวนเทสต์ก่อนเริ่มใน [Phase 5 baseline](phase5_baseline.md)

```text
/goal MooTun UX Refresh Phase 5: ให้ผู้ใช้สร้าง แก้ และลบหมวดหมู่ของตัวเองต่อจาก 14 หมวดตั้งต้น เลือกไอคอนและสีได้ ใส่คำที่ใช้จับหมวดได้ และให้ parser, AI, Mini App, การ์ดแชตรู้จักหมวดเหล่านี้ ให้เสร็จ ผ่านด่านตรวจทุกด่าน แล้ว merge เข้า main และ push

### 1. อ่านก่อนแก้โค้ด
1. AGENTS.md (กฎ /api/me write routes, ReadOnlySession) · brief หัวข้อ 6 และ 8 · plan/active/ref_gap_audit.md หัวข้อ 5 ส่วน "หมวด / งบ" (แบบหน้าจอของป้านวล)
2. โค้ด: taxonomy.py (categories, CATEGORY_RULES), lexicon และ user_keywords จาก phase 4, webapp_edit.py (ตรวจหมวด), webapp_routes.py (GET /api/me/categories), frontend AddSheet/EditSheet/TransactionSheetFields (categoryOptions), CategoryIcon จาก phase 1, routes/Settings.tsx, flex.py, icons/render.py, repository.py (execute_delete_all, snapshot ใน pending action), export
3. สร้าง branch ui-refresh/phase-5 · รัน pytest -q, npm test --prefix frontend จด baseline

### 2. ส่วน A: ข้อมูล + API (commit แยก)
- ตาราง user_categories (id, line_user_id, transaction_type, name ≤ 40 ตัว, icon จากชุดไอคอน, hue จากชุดสี, keywords ≤ 20 คำ, sort, created_at · unique ผู้ใช้+ประเภท+ชื่อ) · ชื่อห้ามซ้ำหมวดตั้งต้น · ไม่เกิน 30 หมวดต่อผู้ใช้
- GET /api/me/categories คืนหมวดตั้งต้น + ของผู้ใช้ พร้อม icon และ hue · เพิ่ม POST / PATCH / DELETE /api/me/categories ตามกฎ /api/me (body cap, exact keys, 422 ไทย, request_id สำหรับ POST) · ผู้ใช้อื่นหรือไม่มี = 404 เดียวกัน
- เปลี่ยนชื่อ = เปลี่ยนชื่อในรายการเดิม user_keywords และ snapshot ที่อ้างชื่อเก่า ใน DB transaction เดียว · ลบ = ต้องยืนยัน ย้ายรายการไป อื่นๆ / รายรับอื่นๆ แล้วลบคำที่ชี้หมวดนั้น
- parser: keyword ของหมวดผู้ใช้เข้า lexicon (ลำดับ: คำที่จำ > หมวดผู้ใช้ > taxonomy) · AI ได้รายชื่อหมวดผู้ใช้ด้วย · webapp_edit ยอมรับหมวดผู้ใช้ · ลบข้อมูลทั้งหมดลบตารางนี้ · CSV รูปแบบเดิม
- เทสต์: สร้าง/ซ้ำ/เกินจำนวน/ชื่อชนหมวดตั้งต้น · rename กับรายการและคำที่จำ · delete ย้ายรายการ · parser จับ keyword ใหม่ · คนอื่นแก้ไม่ได้

### 3. ส่วน B: หน้าจอ + การ์ด (commit แยก)
- ตั้งค่า → "หมวดหมู่" เปิดเป็น sheet (ไม่เพิ่ม path ใหม่ใน SPA_TABS) เรียงแบบหน้าหมวด/งบของป้านวล: แท็บรายจ่าย/รายรับ · แถวหมวดพร้อมไอคอน · [+ เพิ่มหมวด] · แตะแถวเปิด sheet แก้ (ชื่อ ไอคอน สี คำที่ใช้จับ ลบหมวด) · หมวดตั้งต้นแสดงแต่แก้ไม่ได้
- ชุดไอคอนเพิ่มอีกราว 12 แบบสำหรับหมวดผู้ใช้ (เช่น กาแฟ สัตว์เลี้ยง ของขวัญ เกม เสื้อผ้า โทรศัพท์) วาดเป็น SVG ใน icons/ · ชุดสีจากหัวข้อ 5 · render PNG ให้การ์ดแชตด้วย
- picker ใน sheet เพิ่ม/แก้แสดงหมวดผู้ใช้ต่อท้ายพร้อมไอคอน · การ์ดแชตและ dashboard ใช้ไอคอน/สีของหมวดผู้ใช้
- เทสต์ frontend: เพิ่ม แก้ ลบ (มียืนยัน) · 422 แสดงข้อความไทยที่ช่องถูก · picker มีหมวดใหม่

### 4. ห้ามพัง
- หมวดตั้งต้นแก้/ลบไม่ได้ · รายการเก่าที่หมวดไม่อยู่ในรายชื่อยังแก้ได้ (categoryOptions เดิม) · ยอดรวมตามหมวดยังถูกหลัง rename/delete
- เงินเป็น satang · OCC และ dedupe เดิม · ไอคอน SVG · AA ทั้งสองธีม · 320px ไม่ล้น

### 5. ด่านตรวจ (ผ่านทั้งหมดก่อน merge)
1. pytest -q · npm test --prefix frontend (มากกว่า baseline) · npm run build --prefix frontend
2. ภาพหน้าจอ sheet หมวดหมู่และ picker ที่ 320/375px ทั้งสองธีมผ่าน preview ดูเองทุกภาพ
3. การ์ดที่ใช้ไอคอนหมวดผู้ใช้ส่ง validate/reply ได้ 200

### 6. ปิดงาน
- AGENTS.md (user_categories, ลำดับ lexicon, route ใหม่) · PRODUCT_SPEC.md (หมวดหมู่สร้างเอง) · แก้สถานะ phase 5 ใน plan/active/ux_refresh_goal_prompts.md
- stage เฉพาะไฟล์ของงาน · commit ข้อความสั้น ไม่มีบรรทัด Co-Authored-By หรือ Generated with
- merge เข้า main → git pull --rebase --autostash → git push → ลบ branch → git status สะอาด
```

---

## Phase 6 (P2): บัญชีแยกกระเป๋า

**สถานะ Phase 6 — ผ่านด่านก่อน merge**

- เปิดใช้บัญชีหลักและบัญชีแยกกระเป๋า การโอนแถวเดียว ยอดหนี้ติดลบ การลบและกู้คืนการโอน การจัดการบัญชีใน Mini App และคำสั่งแชตที่ระบุบัญชี
- `pytest -q` ผ่าน 2,226 เทสต์และ 206 subtests · `npm test --prefix frontend` ผ่าน 238 เทสต์ · `npm run build --prefix frontend` ผ่าน ดูจำนวนก่อนเริ่มใน [Phase 6 baseline](phase6_baseline.md)
- เปิดดูภาพครบ 16 ภาพจาก Chromium ที่ 320 และ 375 px ทั้งธีมสว่างและมืด ครอบคลุมส่วนบัญชีในหน้าสรุป รายการบัญชี ฟอร์มบัญชี และฟอร์มโอน ไม่พบการล้นแนวนอน และสีข้อความที่ตรวจผ่านเกณฑ์ AA
- LINE `validate/reply` ตอบ HTTP 200 สำหรับการ์ดบัญชีและการ์ดจดที่ระบุบัญชี

```text
/goal MooTun UX Refresh Phase 6: เพิ่มบัญชีแยกกระเป๋า (เช่น เงินเก็บ ค่ากิน หนี้) ที่มียอดคงเหลือของตัวเอง โอนระหว่างบัญชีได้ บัญชีหนี้ติดลบ จดในแชตแบบ "ได้เงิน 200 เข้าเงินเก็บ" หรือ "โอน 500 จากบัญชีหลักไปเงินเก็บ" ได้ ให้เสร็จ ผ่านด่านตรวจทุกด่าน แล้ว merge เข้า main และ push

### 1. อ่านก่อนแก้โค้ด
1. AGENTS.md ทั้ง Critical invariants และ Database quirks · brief หัวข้อ 8 ข้อ Accounts
2. โค้ด: models.py (Transaction, PendingAction snapshot), database.py, repository.py (add/update/delete/restore/undo, monthly_summary, category_totals, monthly_totals_series, fn รายวันและสตรีค, fetch_export_transactions, execute_delete_all), parser.py และ lexicon, insights.py, flex.py, app.py, webapp_routes.py, webapp_edit.py, frontend Add/Edit sheet, routes/Summary.tsx, Settings.tsx
3. ถ้ามี ref-fintech/ ดู Wealthfront iOS 188, Stake iOS Manage 2–4, Revolut Web Home 1–2
4. ก่อน migration เขียน contract ให้ครบใน brief หัวข้อ 8 (บัญชีหลัก, ยอดตั้งต้น, การโอน, หนี้, ลบ/เก็บบัญชี, undo/restore ของการโอน, CSV) แล้ว commit แยก
5. สร้าง branch ui-refresh/phase-6 · รัน pytest -q, npm test --prefix frontend จด baseline

### 2. ส่วน A: ข้อมูล (commit แยก)
- ตาราง accounts (id, line_user_id, name ≤ 40, kind: cash/savings/debt/other, icon, hue, opening_balance_satang, is_main, archived, sort, created_at · unique ผู้ใช้+ชื่อ) · สร้างบัญชีหลักชื่อ "บัญชีหลัก" ตอนใช้ครั้งแรก
- transactions.account_id nullable = บัญชีหลัก (ไม่ backfill) · transactions.to_account_id nullable · transaction_type ใหม่ "transfer" (account_id = ต้นทาง, to_account_id = ปลายทาง) เป็นแถวเดียว จึงครบทั้งสองฝั่งเสมอ
- ยอดบัญชี = ยอดตั้งต้น + รับ − จ่าย − โอนออก + โอนเข้า · หนี้: ยอดตั้งต้นติดลบ จ่ายด้วยบัญชีหนี้ทำให้ติดลบเพิ่ม จ่ายหนี้ = โอนเข้าบัญชีหนี้
- monthly_summary, category_totals, monthly_totals_series, fn รายวัน, insights และการ์ดสรุป ไม่นับ transfer (เทสต์ยืนยันยอดเท่าเดิม)
- undo/delete/restore/edit พก account_id และ to_account_id (เพิ่ม snapshot ใน pending_actions) · ลบบัญชีได้เมื่อไม่มีรายการ ไม่งั้นเก็บ (archive) · ลบข้อมูลทั้งหมดลบบัญชีด้วย · CSV เพิ่มคอลัมน์ บัญชี และ บัญชีปลายทาง ต่อท้าย คอลัมน์เดิมไม่ย้าย
- API: GET /api/me/accounts (ยอดเป็นสตริงทศนิยม) และ POST / PATCH / DELETE ตามกฎ /api/me · POST/PATCH รายการรับ account_id และประเภท transfer

### 3. ส่วน B: parser + หน้าจอ + แชต (commit แยก)
- parser: "ได้เงิน 200 เข้าเงินเก็บ", "ข้าว 50 จากบัตรเครดิต", "โอน 500 จาก X ไป Y", "ย้ายเงิน 500 X ไป Y" · ชื่อบัญชีต้องตรงกับบัญชีของผู้ใช้ (ไม่สนช่องว่างและตัวพิมพ์) ส่งเข้า parser เป็นข้อมูล · ไม่ตรงก็ไม่เดา ถามกลับพร้อมปุ่มชื่อบัญชี · ไม่ระบุ = บัญชีหลัก · AI ได้รายชื่อบัญชีด้วย
- Mini App: หน้าสรุปมีส่วน "บัญชี" (รายการบัญชีพร้อมยอด หนี้แดงพร้อมคำ) · ตั้งค่า → sheet จัดการบัญชี (ชื่อ ประเภท ไอคอน สี ยอดตั้งต้น เก็บ/ลบ) · sheet เพิ่ม/แก้มีตัวเลือกบัญชีและประเภท "โอน" · แถวรายการบอกชื่อบัญชีเมื่อไม่ใช่บัญชีหลัก
- แชต: dashboard เพิ่มใบ "บัญชี" · คำสั่ง "ยอดบัญชี" ได้การ์ดเดียวกัน · การ์ดจดบอกบัญชีเมื่อไม่ใช่บัญชีหลัก
- เทสต์: ยอดบัญชีทุกแบบ · โอนแก้/ลบ/undo แล้วยอดสองฝั่งถูก · ยอดรายรับรายจ่ายไม่เปลี่ยนเพราะการโอน · ชื่อบัญชีไม่ตรงไม่เดา · คนอื่นเห็นบัญชีไม่ได้ · CSV คอลัมน์ใหม่ต่อท้าย

### 4. ห้ามพัง
- ข้อมูลเก่าทุกแถวอยู่บัญชีหลักโดยไม่ต้องย้ายข้อมูล · เงินเป็น satang ผ่าน Decimal · OCC, dedupe, delete-all แยกช่องทางเดิม
- เป้าออมเดิมยังแยกจากบัญชี (ไม่ผูกกันใน phase นี้) · AA ทั้งสองธีม · 320px ไม่ล้น

### 5. ด่านตรวจ (ผ่านทั้งหมดก่อน merge)
1. pytest -q · npm test --prefix frontend (มากกว่า baseline) · npm run build --prefix frontend
2. ภาพหน้าจอสรุป (ส่วนบัญชี), sheet บัญชี, sheet เพิ่มแบบโอน ที่ 320/375px ทั้งสองธีม ดูเองทุกภาพ
3. การ์ดบัญชีและการ์ดจดที่มีบัญชีส่ง validate/reply ได้ 200

### 6. ปิดงาน
- AGENTS.md (accounts, transfer, ลำดับ parser) · PRODUCT_SPEC.md (บัญชี) · แก้สถานะ phase 6 ใน plan/active/ux_refresh_goal_prompts.md
- stage เฉพาะไฟล์ของงาน · commit ข้อความสั้น ไม่มีบรรทัด Co-Authored-By หรือ Generated with
- merge เข้า main → git pull --rebase --autostash → git push → ลบ branch → git status สะอาด
```

---

## Phase 7 (P2): Google Sheets

**สถานะ Phase 7: merge แล้ว ยังค้าง G4**

- ส่วน A (เชื่อมชีตด้วยรหัสในเซลล์ A1) และส่วน B (คิวส่งรายการและส่งออกลงชีต) เสร็จแล้ว การตัดสินใจและข้อจำกัดอยู่ใน [phase7_sheets_design.md](phase7_sheets_design.md)
- `pytest -q` ผ่าน 2,579 เทสต์ (เดิม 2,438) และ 206 subtests · `npm test --prefix frontend` ผ่าน 281 เทสต์ (เดิม 260) · `npm run build --prefix frontend` ผ่าน
- ตรวจภาพที่ 375 px ทั้งสองธีมครบทุกขั้นของการเชื่อมชีตและแถบแจ้งในหน้าสรุป · LINE `validate/reply` ผ่านสำหรับการ์ด `p7-*` ทุกใบ
- **G4 PENDING (เจ้าของระบบ):** ยังไม่เคยเรียก Google จริง ทำข้อ 4 และ 5 ใน "งานที่เจ้าของทำได้เลย" แล้ว redeploy จากนั้นใช้บัญชี LINE 2 บัญชีเชื่อมชีตเดียวกัน ลองบันทึก แก้ ลบ กู้คืน ส่งออก และยกเลิกการแชร์ ระหว่างที่ยังไม่ใส่ key ฟีเจอร์จะซ่อนอยู่

```text
/goal MooTun UX Refresh Phase 7: ให้ผู้ใช้เชื่อม Google Sheet ของตัวเอง (แชร์ชีตให้อีเมล service account ของบอท แล้วพิสูจน์ด้วยรหัสในชีต) แล้วทุกการเปลี่ยนแปลงรายการไหลเข้าชีตเป็นบันทึกต่อท้าย หลายคนเชื่อมชีตเดียวกันได้ และส่งออกทั้งหมดลงชีตได้ ให้เสร็จ ผ่านด่านตรวจทุกด่าน แล้ว merge เข้า main และ push

### 1. อ่านก่อนแก้โค้ด
1. AGENTS.md (Vercel, cron /internal/purge กับ CRON_SECRET, แบบ PURGE_PING_URL, run_in_threadpool) · brief หัวข้อ 8 ข้อ Sheets · PRODUCT_SPEC.md ความเป็นส่วนตัว
2. โค้ด: repository.py (ทุกทางที่เขียนรายการ: add, batch, update, delete, undo, restore, transfer, execute_delete_all, fetch_export_transactions), app.py (ลำดับ reply แล้ว finalize), webapp_routes.py (write routes, export), vercel.json (crons), requirements.txt, routes/Settings.tsx
3. เลือก dependency ให้น้อย (เช่น google-auth ออก token + httpx เรียก Sheets REST) · ไม่มี GOOGLE_SERVICE_ACCOUNT_JSON = ซ่อนฟีเจอร์ทั้งหมด
4. สร้าง branch ui-refresh/phase-7 · รัน pytest -q, npm test --prefix frontend จด baseline

### 2. ส่วน A: เชื่อมชีต (commit แยก)
- ตาราง sheet_links (id, line_user_id, spreadsheet_id, status, nickname ที่ผู้ใช้เลือกเปิดเอง, linked_at, last_error) · ผู้ใช้ละ 1 ชีต · หลายผู้ใช้ชี้ชีตเดียวกันได้
- Mini App ตั้งค่า → "เชื่อม Google Sheets": แสดงอีเมล service account (คัดลอกได้) และขั้นตอนแชร์แบบ Editor → วางลิงก์ชีต → บอทสร้างแท็บ "MooTun-verify" และรหัส 6 ตัว ให้ผู้ใช้พิมพ์รหัสลงเซลล์ A1 ของแท็บนั้น → กดตรวจ → ตรงก็เชื่อม แล้วลบแท็บ verify · รหัสหมดอายุ 15 นาที ผิดเกิน 5 ครั้งต้องเริ่มใหม่ · ใครแค่รู้ลิงก์ชีตแต่แก้ชีตไม่ได้ต้องเชื่อมไม่ได้
- แชต: "เชื่อมชีต" ตอบการ์ดพร้อมปุ่มไปหน้าตั้งค่านี้
- แท็บ "MooTun": ไม่มีก็สร้างพร้อมหัวตาราง · มีหัวอยู่แล้วห้ามเขียนทับ หัวไม่ตรงก็แจ้งผู้ใช้และไม่เขียน · ยกเลิกเชื่อม = หยุดส่งและลบคิวของลิงก์นั้น ไม่ลบแถวในชีต
- API ตามกฎ /api/me (body cap, exact keys, 422 ไทย, request_id)
- เทสต์ด้วย fake Sheets client: รหัสถูก/ผิด/หมดอายุ/ผิดเกินครั้ง · ไม่มีสิทธิ์แก้ชีต · หัวตารางเดิมไม่ถูกเขียนทับ · คนอื่นยกเลิกลิงก์เราไม่ได้

### 3. ส่วน B: ส่งรายการ + ส่งออก (commit แยก)
- ตาราง sheet_outbox (id, link_id, event_key unique, event: created/edited/deleted/restored/deleted_all, payload ไม่มี LINE ID, attempts, next_attempt_at, leased_until, sent_at, last_error) · เขียนใน DB transaction เดียวกับการเปลี่ยนรายการ ทุกทาง (แชต, batch, Mini App, undo, restore, โอน, ลบทั้งหมด)
- คอลัมน์: event key · เหตุการณ์ · เลขรายการ · วันที่ · เวลา · ประเภท · หมวด · บัญชี · บัญชีปลายทาง · ยอด (บาท 2 ตำแหน่ง) · รายละเอียด · ชื่อเล่น (ถ้าเปิด) · เวลาบันทึก · ใช้ valueInputOption=RAW ข้อความที่ขึ้นต้นด้วย = + - @ ต้องเป็นข้อความ ไม่ใช่สูตร
- การส่ง: หลัง reply แชตหรือตอบ API แล้ว แต่ก่อนจบ request ส่งเป็นชุดเล็กในงบเวลาจำกัด (ไม่เกิน 1.5 วินาที) · ที่เหลือส่งจาก cron (เพิ่มใน /internal/purge หรือ cron ใหม่ที่ใช้ Bearer CRON_SECRET · Vercel Hobby รันวันละครั้ง) และตอนมี event ถัดไปของผู้ใช้คนนั้น · lease กันส่งซ้อน · backoff · ก่อน append เช็กว่า event key อยู่ในชีตแล้วหรือยัง (กันกรณีชีตรับแล้วแต่ DB จดไม่ทัน)
- ชีตหายหรือสิทธิ์ถูกถอน: ตั้งสถานะลิงก์เป็น error หยุดส่ง บอกผู้ใช้ครั้งเดียวใน Mini App และการ์ดแชตถัดไป · ปัญหาชีตห้ามทำให้การจดล้มหรือช้าเกินงบเวลา
- ส่งออกลงชีต: ปุ่มในตั้งค่า เขียนแท็บใหม่ "MooTun export <วันที่>" ด้วยข้อมูลชุดเดียวกับ CSV
- ความเป็นส่วนตัว: PRODUCT_SPEC.md บอกว่าข้อมูลไปอยู่ในชีตของผู้ใช้ ทุกคนที่เข้าชีตได้เห็นหมด · ลบข้อมูลทั้งหมดลบลิงก์และคิว แต่ไม่ลบแถวในชีต (บอกผู้ใช้ก่อนยืนยัน) · ห้าม log ลิงก์ชีตเต็ม เนื้อหาแถว หรือ token · .env.example เพิ่ม GOOGLE_SERVICE_ACCOUNT_JSON placeholder
- เทสต์: ทุกทางเขียนมี outbox ครบ · "=SUM(A1)" ลงเป็นข้อความ · crash หลัง append ก่อน mark sent ไม่ซ้ำ · สิทธิ์ถูกถอน · cron token ผิดถูกปฏิเสธ · แชตยังตอบได้ตอน Sheets ล่ม · ส่งออกลงชีต

### 4. ห้ามพัง
- การจดในแชตและ Mini App ทำงานเหมือนเดิมเมื่อไม่ได้เชื่อมชีต · เงินเป็น satang ในระบบ แปลงเป็นบาทเฉพาะตอนเขียนชีต · HMAC, dedupe, OCC เดิม · ห้าม secret ใน git

### 5. ด่านตรวจ (ผ่านทั้งหมดก่อน merge)
1. pytest -q · npm test --prefix frontend (มากกว่า baseline) · npm run build --prefix frontend
2. ภาพหน้าจอขั้นตอนเชื่อมชีตที่ 375px ทั้งสองธีม ดูเองทุกภาพ
3. G4 เจ้าของใส่ GOOGLE_SERVICE_ACCOUNT_JSON บน Vercel แล้วลองกับชีตจริงและบัญชี LINE 2 บัญชี: เชื่อม → จด แก้ ลบ → แถวครบไม่ซ้ำ → ถอนสิทธิ์แล้วการจดยังทำงาน · ทำไม่ได้ให้จดว่าค้าง ไม่นับว่าผ่าน

### 6. ปิดงาน
- AGENTS.md (sheet_links, outbox, cron, env ใหม่) · PRODUCT_SPEC.md · แก้สถานะ phase 7 ใน plan/active/ux_refresh_goal_prompts.md
- stage เฉพาะไฟล์ของงาน ห้ามมี .env หรือไฟล์ JSON ของ service account · commit ข้อความสั้น ไม่มีบรรทัด Co-Authored-By หรือ Generated with
- merge เข้า main → git pull --rebase --autostash → git push → ลบ branch → git status สะอาด
```
