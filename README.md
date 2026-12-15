# หมูตุ๋น (MooToon)

LINE Chatbot และ LINE Mini App สำหรับให้นักเรียนและนักศึกษาจดรายรับ รายจ่าย และเป้าหมายการออมผ่านข้อความภาษาไทย ข้อมูลของผู้ใช้แต่ละคนแยกจากกันด้วย LINE user ID

## ฟีเจอร์หลัก

- **จดรายจ่ายและรายรับผ่านภาษาไทยธรรมชาติ**: รองรับทั้งคำสั่งชัดเจน (`จ่าย 50 อาหาร`, `รับ 500 ค่าขนม`) และการอนุมานหมวด/ทิศทางแบบ deterministic จากคำศัพท์จริงของนักเรียน/นักศึกษา (เช่น `ชาไทย`, `ชานมไข่มุก`, `กะเพรา`, `แกร็บ`, `วิน`, `ค่าชีท`, `เซเว่น`, `เน็ตมือถือ`, `ได้ค่าขนม`) วลีที่ขึ้นต้นด้วย `ค่า...` (เช่น `ค่าส่วนกลาง 200`, `ค่าตัดผม 150`) รวมถึง **จดหลายรายการพร้อมกันแบบแยกบรรทัด (Multi-line Batch)** แบบ atomic all-or-nothing (บันทึกครบทุกบรรทัดเมื่อชัดเจนทั้งหมด หรือแจ้งบรรทัดที่มีปัญหาโดยไม่บันทึกบางส่วน)
- **Draft / Follow-up อัจฉริยะ**: หากพิมพ์ชื่อรายการพร้อมจำนวนเงินที่ยังไม่รู้ทิศทาง (เช่น `ของขวัญเพื่อน 200`) ระบบจะเก็บร่างรายการชั่วคราว (หมดอายุใน 1 ชั่วโมง) และถามกลับพร้อมปุ่ม Quick Reply `[รายจ่าย]` / `[รายรับ]` ให้ตอบครั้งเดียวจบ โดยยังคงปฏิเสธประโยคปฏิเสธ อนาคต เลขหลายยอด หรือข้อความกำกึ่งอย่างปลอดภัย
- **วันที่และปฏิทินไทย**: เข้าใจ `วันนี้`, `เมื่อวาน`, วันที่ ค.ศ. และ พ.ศ. ใช้เขตเวลา `Asia/Bangkok` และแสดงผลปี พ.ศ.
- **ดู สรุป แก้ไข ลบ และกู้คืนครบทั้งในแชตและ LINE Mini App**:
  - ดูรายการล่าสุด สรุปเดือนปัจจุบัน วิเคราะห์รายหมวด เป้าหมายการออม และส่งออกไฟล์ CSV (ลิงก์หมดอายุใน 10 นาที)
  - เชื่อม Google Sheets ของตัวเอง (`เชื่อมชีต`) ให้ทุกการเปลี่ยนแปลงของรายการเพิ่มเป็นแถวใหม่ในชีต และส่งออกทั้งหมดลงแท็บใหม่ได้
  - แก้ไขรายการล่าสุดในแชตได้ทั้งแบบเต็ม (`แก้ ข้าว 60`) และ **แก้ไขเฉพาะส่วน** (`แก้ 60`, `แก้ เมื่อวาน`) พร้อมขีดฆ่าค่าเดิมบนการ์ด "แก้ไขสำเร็จ"
  - ใช้งานจบใน **LINE Mini App** ได้โดยตรง: เพิ่มรายการใหม่ (ปุ่มลอย `+`), แก้ไข/ลบผ่าน `EditSheet` (รองรับลูกน้ำคั่นหลักพันและเลขไทย `๐-๙` พร้อมสร้าง snapshot กู้คืนและส่งการ์ด "แก้ไขสำเร็จ" / "ลบสำเร็จ" กลับเข้าแชตเมื่อเปิดจากการ์ด), ตั้ง/แก้ไขเป้าหมายออมและเพิ่มเงินออม, ดาวน์โหลด CSV, ส่งคะแนนข้อเสนอแนะ 1–5 ดาว และลบข้อมูลทั้งหมดแบบยืนยัน 2 ขั้นตอน
  - ระบบป้องกันการลบผิดพลาดด้วยการยืนยันและกู้คืน (Undo) รวมถึงคำสั่ง `ลบข้อมูลทั้งหมด`
  - แจ้งปัญหาด้วย `แจ้งปัญหา <ข้อความ>` (ไม่เกิน 1000 ตัวอักษร) ในแชตหรือจากหน้า Settings ของ Mini App ได้รับรหัสอ้างอิง `PR-<id>` รายงานปัญหาไม่อยู่ใน CSV และถูกลบเมื่อใช้ `ลบข้อมูลทั้งหมด`
- **ความเป็นส่วนตัว ความถูกต้องของข้อมูล และความทนทาน**:
  - เก็บยอดเงินเป็นจำนวนเต็มหน่วยสตางค์ (`amount_satang`) และแปลงด้วย `Decimal` เท่านั้น (ไม่ผ่าน `float`)
  - ตรวจลายเซ็น HMAC-SHA256 ของ LINE webhook จาก raw request body ก่อนเขียนฐานข้อมูล แยกงานฐานข้อมูลเข้า threadpool เพื่อไม่บล็อก event loop แยกความผิดพลาดการตอบกลับราย event และป้องกันการบันทึกซ้ำทั้งฝั่งแชตและ Mini App (`processed_webhook_events`)
  - ตรวจสอบ LIFF ID token ทุกคำขอ `/api/me/*` พร้อมแคชผลตรวจสอบระยะสั้นในหน่วยความจำแบบเก็บเฉพาะค่าแฮช SHA-256 (จำกัดขนาด LRU และไม่เกินอายุจริงของ token)
  - ล้างแคชข้อความตอบกลับ/การ์ดของแชตใน `processed_webhook_events` ทันทีเมื่อส่งสำเร็จ (`reply_sent = True`) และมีระบบ retention cleanup (`purge_expired_records`) ลบประวัติที่ส่งแล้วเกิน 14 วัน และโทเคนส่งออก CSV ที่หมดอายุแล้ว

## ตัวอย่างคำสั่งในแชต

```text
ข้าว 50
ชาไทย 45
ค่าตัดผม 150
ของขวัญเพื่อน 200
เมื่อวานซื้อหนังสือ 320
รับ 500 ค่าขนม
กะเพรา 50
ชาไทย 45
วิน 20
รายการล่าสุด
สรุปเดือนนี้
แก้ 60
แก้ เมื่อวาน
แก้ ข้าว 60
ลบรายการล่าสุด
เลิกทำ
ตั้งเป้า 1500 ซื้อหนังสือ
ออม 100
เป้าหมาย
ส่งออกข้อมูล
เชื่อมชีต
เสนอแนะ 5 ใช้ง่ายดี
แจ้งปัญหา กดบันทึกไม่ได้
ลบข้อมูลทั้งหมด
ช่วยเหลือ
```

## โครงสร้างโปรเจกต์

โค้ดฝั่ง Python ใช้โครงสร้าง flat package ที่ root ของโปรเจกต์ ส่วนหน้าเว็บ Mini App อยู่ใน `frontend/`

```text
app.py                      FastAPI webhook, คำสั่งแชต และ retention cleanup
parser.py                   ตัวแยกคำสั่งภาษาไทยแบบ rule-based (ไม่ใช้ LLM)
taxonomy.py                 คลังคำศัพท์ หมวดหมู่ และกฎ deterministic (รวมกฎ "ค่า...")
repository.py               เข้าถึงฐานข้อมูลแยกตาม LINE user ID, OCC และ purge ข้อมูลหมดอายุ
database.py / models.py     SQLAlchemy engine, ตาราง และ schema migration
messages.py                 จัดรูปแบบข้อความภาษาไทยและวันที่ พ.ศ.
flex.py / replies.py        สร้าง Flex Message cards และ Quick Reply
postback.py                 จัดการ postback ของการ์ดและ Rich menu
line_api.py / media.py      ตรวจลายเซ็น/ตอบ LINE และเสิร์ฟรูปการ์ดจาก media/
webapp_auth.py              ตรวจ LIFF ID token (พร้อมแคช SHA-256 ระยะสั้น) และ query allowlist สำหรับ /api/me/*
webapp_routes.py            API อ่าน/เขียนของ Mini App และเสิร์ฟ SPA ที่ /app/
webapp_edit.py              ตรวจสอบข้อมูล JSON body และแปลงจำนวนเงินสำหรับคำขอเขียนจาก Mini App
sheets_api.py               เรียก Google Sheets API ด้วย service account
sheet_store.py / sheet_sync.py  การเชื่อมชีต คิวรอส่ง และการส่งแถวลงชีต
webapp_sheets.py            API ของการเชื่อมชีต (/api/me/sheet*)
richmenu_config.py          โครงสร้าง Rich menu 2 หน้า (อ่าน LIFF ID จาก MINIAPP_DEVELOPING_LIFF_ID)
richmenu_deploy.py          ตรวจสอบ (--dry-run) และ deploy Rich menu
pilot_metrics.py            telemetry แบบไม่ระบุตัวตน (HMAC cohort id, เปิดเมื่อมี PILOT_SALT)
pilot_report.py             CLI สรุปผล pilot แบบรวม (markdown/json, ซ่อนกลุ่ม < 5 คน)
benchmarks/                 corpus ข้อความนักเรียนไทย และ evaluate_parser.py
frontend/                   LINE Mini App (Vite + React + TypeScript + Vitest)
test_*.py                   ชุดทดสอบฝั่ง Python (pytest)
PRODUCT_SPEC.md             ขอบเขตผลิตภัณฑ์
PILOT_TEST.md               แผนทดลองกับผู้ใช้
PORTFOLIO_CASE_STUDY.md     กรณีศึกษาเชิงวิศวกรรม (สถาปัตยกรรม, ผล benchmark, คู่มือ pilot)
.github/workflows/ci.yml    CI อัตโนมัติ (pytest, rich menu dry-run, frontend test & build)
```

## รันในเครื่อง

ต้องมี Python 3.11 ขึ้นไป (CI ใช้ Python 3.12)

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
```

บน Windows ใช้คำสั่งเปิด virtual environment และคัดลอกไฟล์ดังนี้:

```powershell
.venv\Scripts\activate
Copy-Item .env.example .env
```

แก้ไฟล์ `.env`:

```env
ENVIRONMENT=development
LINE_CHANNEL_SECRET=ค่าจาก LINE Developers Console
LINE_CHANNEL_ACCESS_TOKEN=ค่าจาก LINE Developers Console
DATABASE_URL=sqlite:///./mootoon.db
PUBLIC_BASE_URL=
RENDER_EXTERNAL_URL=

# LINE Mini App (Developing environment)
WEBAPP_ENABLED=false
MINIAPP_DEVELOPING_LIFF_ID=
MINIAPP_DEVELOPING_CHANNEL_ID=
```

เริ่มเซิร์ฟเวอร์:

```bash
uvicorn app:app --reload --port 8000
```

เปิด <http://localhost:8000/> แล้วตรวจว่า `status` เป็น `ok` และเปิด
<http://localhost:8000/ready> เพื่อตรวจว่า LINE credentials กับฐานข้อมูลพร้อมใช้งาน

## Mini App (LIFF)

หน้าเว็บใน LINE อยู่ใน `frontend/` (Vite + React + TypeScript) ต้องมี Node 24 ขึ้นไป (ตาม `.node-version`)

- แท็บหลัก 5 หน้า: **สรุป**, **วิเคราะห์**, **รายการ** (ปุ่มลอย `+` หรือแตะรายการเพื่อแก้ไข/ลบผ่าน `EditSheet` รวมถึงเปิดจากปุ่มดินสอ `✎` บนการ์ดในแชต), **การออม** (ตั้ง/แก้เป้าหมายและเพิ่มเงินออม) และ **ตั้งค่า** (ดาวน์โหลด CSV, ส่งข้อเสนอแนะ 1–5 ดาว และลบข้อมูลทั้งหมดแบบยืนยัน 2 ขั้นตอน)
- ฝั่งอ่านใช้ `ReadOnlySession` ส่วนฝั่งเขียน (`POST`/`PATCH`/`DELETE /api/me/transactions*`, `PUT /api/me/savings`, `POST /api/me/savings/progress`, `POST /api/me/feedback`, `POST /api/me/export`, `POST /api/me/delete-all*`) ตรวจสอบ LIFF ID token โครงสร้าง JSON อย่างเข้มงวด และรองรับ idempotency ด้วย `request_id`

```bash
npm ci --prefix frontend
npm run dev --prefix frontend      # http://localhost:5173/app/ (proxy /api ไปที่ :8000)
npm test --prefix frontend
npm run build --prefix frontend    # typecheck + build ไปที่ webapp/dist/ ให้ FastAPI เสิร์ฟที่ /app/
```

การล็อกอิน LINE ต้องเปิดผ่าน LIFF URL ที่ชี้มายัง HTTPS (เช่น tunnel) โดยตั้ง `WEBAPP_ENABLED=true`,
`MINIAPP_DEVELOPING_LIFF_ID` และ `MINIAPP_DEVELOPING_CHANNEL_ID` ใน `.env`

## การทดสอบและ CI

รันชุดทดสอบทั้งหมดในเครื่อง:

```bash
pytest -q
python richmenu_deploy.py --dry-run
npm test --prefix frontend
npm run build --prefix frontend
```

วัดผล parser บน corpus ข้อความนักเรียนไทย 236 ข้อความ (5 กลุ่ม) และดึงรายงาน pilot แบบไม่ระบุตัวตน:

```bash
python benchmarks/evaluate_parser.py --markdown   # หรือ --json
python pilot_report.py --format markdown          # หรือ --format json --db <path/URL> --as-of YYYY-MM-DD
```

`pilot_report.py` อ่านฐานข้อมูลแบบ read-only และซ่อนกลุ่มที่มีผู้ใช้น้อยกว่า 5 คน (`n<5`) ส่วนการเก็บ telemetry จะทำงานเฉพาะเมื่อตั้ง `PILOT_SALT` เท่านั้น

GitHub Actions (`.github/workflows/ci.yml`) จะรันทั้ง `pytest -q`, `python richmenu_deploy.py --dry-run`, `npm ci --prefix frontend`, `npm test --prefix frontend` และ `npm run build --prefix frontend` อัตโนมัติทุกครั้งที่มี `push` และ `pull_request` โดยไม่ต้องตั้ง secret ใดๆ

## การ์ดในแชตและรูปหมู

บอทตอบการจด แก้ ลบ และเอาคืนเป็นการ์ด (Flex Message) ส่วนเมนู Help และคำถามที่รอคำตอบมีปุ่ม Quick Reply
ถ้าจะใส่รูปหมูบนหัวการ์ด ให้วางไฟล์ PNG พื้นใสในโฟลเดอร์ `media/` ตั้งชื่อตามนี้ (เลข 8 หลักเป็นตัวอักษร `0-9 a-f` อะไรก็ได้
แต่ต้องเปลี่ยนทุกครั้งที่แก้รูป เพราะ LINE จำรูปเดิมไว้)

- `pig-record.<8 hex>.png` จดแล้ว
- `pig-edit.<8 hex>.png` แก้แล้ว
- `pig-delete.<8 hex>.png` ลบแล้ว
- `pig-restore.<8 hex>.png` เอาคืน (ไม่มีก็ได้ จะใช้รูปจดแล้วแทน)

ขนาดแนะนำไม่เกิน 1024px และไม่เกิน 300 KB ถ้ายังไม่มีรูป การ์ดจะแสดงแบบไม่มีรูป

## Rich menu

เมนู 2 หน้าใต้แชต ตั้งค่าใน `richmenu_config.py` (อ่าน LIFF ID จาก environment variable `MINIAPP_DEVELOPING_LIFF_ID` เพื่อให้ตรงกับแอปหลักและ Flex cards โดยมีค่าเริ่มต้นเฉพาะตอนไม่ได้ตั้งค่า) รูปอยู่ที่ `richmenu/page1.jpg`, `richmenu/page2.jpg`

deploy แยกจากเว็บเซอร์วิส:

1. เพิ่ม GitHub secret `LINE_CHANNEL_ACCESS_TOKEN` (ค่าเดียวกับบนโฮสต์)
2. แท็บ Actions → **Deploy rich menu** → Run workflow (ค่าเริ่มต้นเป็น dry run; ติ๊กออกเพื่อ deploy จริง)

ทดสอบในเครื่องโดยไม่เรียก LINE: `python richmenu_deploy.py --dry-run`
สร้างรูปใหม่: `python richmenu/build_images.py <รูปต้นฉบับ.png>` (ต้องมี Pillow และ `npm ci --prefix frontend` เพื่อใช้ฟอนต์ Prompt)

## Deploy บน Vercel (ปัจจุบัน)

`vercel.json` ตั้งไว้ครบแล้ว: build frontend, รัน FastAPI จาก `app.py` เป็น Vercel Function ที่ region `sin1` (สิงคโปร์ ใกล้ Neon) และมี cron ล้างข้อมูลหมดอายุวันละครั้งตอนราว 02:00 น. เวลาไทยผ่าน `/internal/purge`

1. Vercel → **Add New > Project** → import repository นี้ (Framework Preset ปล่อยตามที่ตรวจเจอ)
2. ตั้ง Environment Variables ของ Production: `ENVIRONMENT=production`, `LINE_CHANNEL_SECRET`, `LINE_CHANNEL_ACCESS_TOKEN`, `DATABASE_URL` (Neon), `PUBLIC_BASE_URL` (เช่น `https://<project>.vercel.app`), `CRON_SECRET` (สุ่มยาวๆ), `PURGE_PING_URL` (ถ้าอยากได้อีเมลเตือนตอน cron ไม่รันหรือพัง: ping URL ของ check บน healthchecks.io ตั้งรอบ `0 19 * * *` UTC), `WEBAPP_ENABLED`, `MINIAPP_DEVELOPING_LIFF_ID`, `MINIAPP_DEVELOPING_CHANNEL_ID` และ `PILOT_SALT` ถ้าใช้ · `GOOGLE_SERVICE_ACCOUNT_JSON` ถ้าต้องการเปิดการเชื่อม Google Sheets (ใส่เนื้อหาไฟล์ JSON ของ service account ทั้งก้อน โดยเปิด Google Sheets API ในโปรเจกต์นั้นก่อน)
3. Deploy แล้วเปิด `https://<project>.vercel.app/ready` ต้องได้ `{"status":"ready"}`
4. LINE Developers Console: เปลี่ยน Webhook URL เป็น `https://<project>.vercel.app/webhook` แล้วกด **Verify** และเปลี่ยน Endpoint URL ของ LIFF เป็น `https://<project>.vercel.app/app/`
5. ลองจดรายการในแชต เปิด Mini App และกด export ให้ผ่านครบ แล้วค่อยปิดเซอร์วิสบน Render

บน Vercel แอปไม่ล้างข้อมูลตอนเริ่มหรือหลัง webhook (instance อาจถูกแช่แข็งหลังตอบ) ให้ cron เป็นคนล้างแทน

## Deploy บน Render (เดิม)

1. สร้าง GitHub repository และ push ไฟล์ทั้งหมด ยกเว้น `.env`
2. ใน Render เลือก **New > Blueprint** และเชื่อม repository (`render.yaml` จะติดตั้ง Python dependencies และ build frontend อัตโนมัติ)
3. ตั้ง Environment Variables ตาม `.env.example` (รวมถึง `WEBAPP_ENABLED`, `MINIAPP_DEVELOPING_LIFF_ID`, `MINIAPP_DEVELOPING_CHANNEL_ID` หากเปิดใช้ Mini App)
4. สำหรับการใช้งานหลายคน ให้ใช้ PostgreSQL/Supabase และตั้ง `DATABASE_URL` เป็น connection string ของฐานข้อมูล
5. เมื่อ deploy สำเร็จ ให้นำ URL ที่เติม `/webhook` ไปตั้งเป็น Webhook URL ใน LINE Developers Console
6. กด **Verify**, เปิด **Use webhook** และปิด Auto-response ใน LINE Official Account Manager

ตัวอย่าง:

```text
https://your-render-service.onrender.com/webhook
```

SQLite เหมาะกับการรันในเครื่อง ส่วนเซิร์ฟเวอร์ที่อาจ restart หรือ deploy ใหม่ควรใช้ PostgreSQL เพื่อไม่ให้ข้อมูลหาย
ระบบมี schema migration ใน `init_db()` และเรียก retention cleanup อัตโนมัติตอนเริ่มต้นและหลัง webhook (สูงสุดชั่วโมงละครั้งต่อ process) ยกเว้นบน Vercel ที่ใช้ cron แทน

## การตั้งค่า LINE

- `LINE_CHANNEL_SECRET` อยู่ในแท็บ **Basic settings**
- `LINE_CHANNEL_ACCESS_TOKEN` ออกได้จากแท็บ **Messaging API**
- ห้าม commit `.env`, access token หรือ channel secret
- Webhook ตรวจลายเซ็นจาก raw request body ก่อนประมวลผลทุกครั้ง

## เอกสารเพิ่มเติม

- [Product specification](PRODUCT_SPEC.md)
- [Pilot test plan](PILOT_TEST.md)
- [Portfolio case study (สถาปัตยกรรม, ผล benchmark, คู่มือ pilot)](PORTFOLIO_CASE_STUDY.md)
