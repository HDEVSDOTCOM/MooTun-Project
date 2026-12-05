# กรณีศึกษา: หมูตุ๋น (MooToon) — LINE Bot จดรายรับรายจ่ายสำหรับนักเรียนไทย

เอกสารนี้สรุปงานวิศวกรรมของหมูตุ๋นสำหรับใช้ในพอร์ตโฟลิโอ ตัวเลขทุกตัวในส่วนผล benchmark คัดลอกมาจากการรันสคริปต์จริง (ดูหัวข้อ [ผล Benchmark](#5-ผล-benchmark-ของ-parser)) และส่วน pilot ยังไม่มีผลจากผู้ใช้จริง จึงมีเพียงวิธีเก็บและรายงานผล

## 1. ภาพรวม

หมูตุ๋นเป็น LINE Official Account ที่ให้นักเรียนจดรายรับรายจ่ายด้วยภาษาพูด เช่น `ข้าวมันไก่ 45` หรือ `แม่ให้ 300` บอตจะแยกประเภท (รายรับ/รายจ่าย) จำนวนเงิน หมวดหมู่ และวันที่ แล้วตอบเป็นการ์ด Flex Message ส่วน LINE Mini App (LIFF) ใช้ดูสรุป วิเคราะห์ จัดการรายการ ตั้งเป้าออม และตั้งค่า

ข้อกำหนดที่เลือกไว้ตั้งแต่ต้น:

- **ข้อมูลการเงินต้องไม่ผิด:** บันทึกผิดแย่กว่าไม่บันทึก ถ้าไม่แน่ใจ ระบบต้องถามผู้ใช้ ไม่เดาเอง
- **ผู้ใช้เป็นนักเรียน:** ต้องเข้าใจคำย่อและสแลง เช่น `ค่าวิน` `ชานม` `ค่าเทอม` และวันที่แบบ พ.ศ.
- **ความเป็นส่วนตัว:** ผู้ใช้ลบข้อมูลทั้งหมดของตัวเองได้ และรายงานสำหรับผู้พัฒนาต้องไม่ระบุตัวบุคคล

Stack: Python (FastAPI, SQLAlchemy; SQLite ในเครื่อง / PostgreSQL บน production), React + TypeScript + Vite สำหรับ Mini App, deploy หลักบน Vercel (`vercel.json` พร้อม cron `/internal/purge` รายวัน; มี `render.yaml` เป็น host สำรอง)

## 2. สถาปัตยกรรม

```mermaid
flowchart LR
    U[ผู้ใช้ใน LINE] -->|ข้อความ / postback| L[LINE Platform]
    L -->|POST /webhook + X-Line-Signature| W[FastAPI webhook]
    W --> H{ตรวจ HMAC-SHA256<br/>จาก raw body}
    H -- ไม่ผ่าน --> R401[ปฏิเสธ ไม่เขียน DB]
    H -- ผ่าน --> D{Dedupe<br/>webhookEventId}
    D -- เคยประมวลผลแล้ว --> SKIP[ข้าม / ส่งคำตอบเดิม]
    D -- ใหม่ --> P[Deterministic parser<br/>parse_batch / parse_command]
    P -->|TransactionCommand| REPO[repository.py<br/>session_scope + OCC]
    P -->|IncompleteCommand| PEND[PendingTransaction<br/>ถามข้อมูลที่ขาด]
    P -->|UnresolvedCommand| ASK[ตอบว่าไม่เข้าใจ<br/>ไม่สร้างรายการ]
    PEND --> REPO
    REPO --> DB[(SQLite / PostgreSQL<br/>เงินเก็บเป็น satang)]
    REPO --> F[Flex Message reply]
    F --> L

    U -->|เปิด Mini App| LIFF[LIFF React app]
    LIFF -->|Authorization: Bearer ID token| API["/api/me/*"]
    API --> V{ตรวจ ID token กับ LINE<br/>issuer + audience}
    V -- ผ่าน --> REPO
    V -- ไม่ผ่าน --> R401b[401]
```

ไฟล์หลัก:

| ส่วน | ไฟล์ |
|---|---|
| Webhook, routing คำสั่ง, ตรวจลายเซ็น | `app.py`, `line_api.py` |
| Parser ภาษาไทย (ไม่มี LLM) | `parser.py`, `taxonomy.py` |
| Database และ OCC | `models.py`, `database.py`, `repository.py` |
| ข้อความตอบและการ์ด | `messages.py`, `replies.py`, `flex.py` |
| Mini App API และ LIFF auth | `webapp_routes.py`, `webapp_auth.py`, `frontend/` |
| Benchmark | `benchmarks/thai_student_corpus.json`, `benchmarks/evaluate_parser.py` |
| Pilot telemetry | `pilot_metrics.py`, `pilot_report.py` |

## 3. ทำไมใช้ Deterministic Parser แทน LLM

| ด้าน | Deterministic parser (ที่เลือก) | LLM |
|---|---|---|
| ความถูกต้องของจำนวนเงิน | แปลงเป็น satang แบบ exact ตรวจสอบย้อนได้ | อาจ hallucinate ตัวเลขหรือหน่วย |
| เมื่อไม่แน่ใจ | คืน `IncompleteCommand` / `UnresolvedCommand` ตามกฎที่เขียนไว้ | มักตอบอย่างมั่นใจแม้ข้อมูลไม่พอ |
| ประโยคปฏิเสธ/อนาคต | มี guard ชัดเจน เช่น `ไม่ได้ซื้อข้าว 50` `พรุ่งนี้จ่ายค่าหอ 3500` | ขึ้นกับ prompt ทดสอบให้ครบยาก |
| ความเป็นส่วนตัว | ข้อความไม่ออกนอกเซิร์ฟเวอร์ | ต้องส่งข้อความการเงินให้ผู้ให้บริการภายนอก |
| ความเร็วและค่าใช้จ่าย | ต่ำกว่า 1 ms ต่อข้อความในเครื่องที่ทดสอบ ไม่มีค่า API | ต้องเรียก API ผ่านเครือข่าย และมีค่าใช้จ่ายต่อครั้ง |
| ทดสอบซ้ำ | ผลเดิมทุกครั้ง ใช้ benchmark เป็น regression test ได้ | ผลอาจไม่เหมือนเดิม |
| ความยืดหยุ่นทางภาษา | ต้องเพิ่มคำศัพท์เอง (ข้อจำกัดหลัก) | เข้าใจคำใหม่ได้ดีกว่า |

หลัก **"parser ไม่เดา"**:

- มีชื่อรายการและจำนวนเงินแต่ไม่รู้ทิศทาง (เช่น `พี่โอนให้ 500`) → `IncompleteCommand(type=None)` แล้วบอตถามว่าเป็นรายรับหรือรายจ่าย
- ประโยคปฏิเสธ ประโยคอนาคต ตัวเลขที่ไม่ใช่เงิน หลายยอดในข้อความเดียว หรือค่าที่เกินขอบเขต → `UnresolvedCommand` และไม่สร้างรายการ
- หมวดหมู่ที่ไม่รู้จักใช้ `อื่นๆ` / `รายรับอื่นๆ` แทนการเดาหมวดที่เจาะจง

## 4. กลไกป้องกันข้อมูลการเงินผิดพลาด

**Integer satang / Decimal**: เงินทุกจำนวนเก็บเป็นจำนวนเต็มหน่วยสตางค์ และคำนวณด้วย `Decimal` ไม่ใช้ `float` ทั้งในฐานข้อมูล API และ benchmark ฝั่ง API รับจำนวนเงินเป็น JSON string และตรวจด้วยกฎเดียวกันใน `webapp_edit.py` กับ `frontend/src/amount.ts` (แปลงเลขไทย ๐–๙, comma ต้องถูกตำแหน่ง, ทศนิยมไม่เกิน 2 ตำแหน่ง, จำนวนเต็มไม่เกิน 9 หลัก, ค่าต้องมากกว่า 0)

**Webhook security และ idempotency**:

- ตรวจ `X-Line-Signature` ด้วย HMAC-SHA256 จาก raw request body ผ่าน `hmac.compare_digest` ก่อนเขียนฐานข้อมูลใดๆ
- ทุก event ถูก dedupe ด้วย `webhookEventId` เมื่อ LINE ส่งซ้ำ (redelivery) จะไม่เกิดรายการซ้ำ
- การเขียนจาก Mini App ใช้ `request_id` (32 hex ที่ client สร้าง) และ server key `web:` + sha256(owner|route|request_id) บันทึกใน transaction เดียวกับการเขียน retry ด้วยค่าเดิมจึงได้ผลเดิม (`200`) ไม่สร้างรายการใหม่

**Optimistic Concurrency Control (OCC)**: `PendingTransaction` และ `PendingAction` มีคอลัมน์ `version` การอัปเดตต้องระบุ `expected_version` และเงื่อนไข `WHERE version = expected_version` ถ้ามีคำขออื่นเปลี่ยนสถานะก่อน การอัปเดตจะไม่สำเร็จ (`PendingTransactionConflictError`) แทนที่จะเขียนทับกัน คำสั่งที่ไม่เกี่ยวข้อง เช่น `เสนอแนะ` และ `แจ้งปัญหา` จะไม่แตะรายการที่ค้างอยู่

**LIFF security**: Mini App ส่ง ID token ใน `Authorization: Bearer` เซิร์ฟเวอร์ตรวจกับ `https://api.line.me/oauth2/v2.1/verify` (issuer `https://access.line.me` และ audience = channel ID) เจ้าของข้อมูลมาจาก token เท่านั้น ไม่รับจาก query string ส่วนการเขียนจำกัดขนาด body ต้องมี key ครบตามที่กำหนด (key เกินหรือขาด → 422) ตอบด้วย `Cache-Control: no-store` และ `Vary: Authorization` CSP ไม่อนุญาต inline script/style

**Privacy / Delete All**: `ลบข้อมูลทั้งหมด` (ต้องยืนยันอีกครั้ง) ลบรายการ เป้าออม ข้อเสนอแนะ รายงานปัญหา และ pilot event ของผู้ใช้นั้น และเพิกถอนลิงก์ CSV เดิม ไฟล์ CSV มีเฉพาะรายการธุรกรรม ไม่มี ID ภายใน ไม่มี LINE user ID ไม่มีข้อเสนอแนะหรือรายงานปัญหา

## 5. ผล Benchmark ของ Parser

### วิธีการ

- Corpus: `benchmarks/thai_student_corpus.json` มี 236 ข้อความจำลองสถานการณ์ของนักเรียนไทย label แต่ละข้อเขียนจากความหมายที่มนุษย์ตั้งใจ ไม่ได้คัดลอกจากผลของ parser
- ระหว่างสร้าง corpus พบ false positive จริง 2 กรณีในกลุ่มตัวลวง และแก้ใน `parser.py` ด้วย guard เล็กๆ (มีเทสต์ใน `test_phase3_parser_guards.py`) ผลด้านล่างจึงเป็นผลหลังแก้
- สคริปต์เรียก `parse_batch` ก่อนแล้วจึง `parse_command` ตามลำดับเดียวกับ webhook ล็อกวันอ้างอิงไว้ที่ `2026-11-20` (Asia/Bangkok) เปรียบเทียบเงินเป็น satang และจับเวลาด้วย `time.perf_counter` เฉลี่ย 5 รอบ
- 5 กลุ่ม:
  - **G1** รายจ่ายทั่วไป สแลง และคำย่อ
  - **G2** รายรับของนักเรียน
  - **G3** วันที่ย้อนหลังแบบ พ.ศ./ค.ศ. และข้อความหลายบรรทัด
  - **G4** ข้อมูลไม่ครบ ซึ่งควรได้ `IncompleteCommand`
  - **G5** ตัวลวง ประโยคปฏิเสธ อนาคต หรือกำกวม ซึ่งต้องไม่สร้างรายการ

รันซ้ำได้ด้วย:

```bash
python benchmarks/evaluate_parser.py --markdown
python benchmarks/evaluate_parser.py --json
```

### ผลลัพธ์

รันเมื่อ 2026-12-05 หลังแก้บั๊กปี พ.ศ. 2 หลัก (`3/11/69` → `2026-11-03`) และเพิ่มคำศัพท์ (`เสื้อ`, `ค่าจ้าง`) ด้วยคำสั่ง `python benchmarks/evaluate_parser.py --markdown` ได้ exit code 0 ผลด้านล่างคัดลอกจาก output โดยตรง

| Metric | Value | Count |
|---|---|---|
| Exact Match Accuracy | 99.15% | 234/236 |
| Direction Precision (income) | 100.00% | 48/48 |
| Direction Recall (income) | 97.96% | 48/49 |
| Direction Precision (expense) | 100.00% | 112/112 |
| Direction Recall (expense) | 100.00% | 112/112 |
| Category Accuracy (direction-matched) | 99.38% | 159/160 |
| Incomplete Handling Accuracy | 100.00% | 34/34 |
| Safe Abstention Accuracy (G5) | 100.00% | 59/59 |
| False transactions on G5 decoys | 0 | of 59 |
| Mean parse time per message (ms) | 0.153 | repeat=5 |

| Group | Items | Exact | Exact % | False tx | Mean ms |
|---|---|---|---|---|---|
| G1 | 65 | 64 | 98.46% | 0 | 0.285 |
| G2 | 36 | 35 | 97.22% | 0 | 0.145 |
| G3 | 42 | 42 | 100.00% | 0 | 0.163 |
| G4 | 34 | 34 | 100.00% | 0 | 0.081 |
| G5 | 59 | 59 | 100.00% | 0 | 0.044 |

ตัวเลขด้านความถูกต้องเป็น deterministic จะได้ค่าเดิมทุกครั้งที่รันกับ corpus และโค้ดชุดเดียวกัน ส่วนเวลา (ms) ขึ้นกับเครื่องและการรันแต่ละครั้ง

ใน `test_benchmark_evaluate.py` มีเทสต์อัตโนมัติยืนยันว่ากลุ่ม G5 ต้องได้ 0 false transactions และ safe abstention 100% เสมอ และสคริปต์จะคืน exit code 1 ถ้าข้อความที่ควร abstain ถูกบันทึกเป็นรายการ

### ความผิดพลาดที่เหลือ 2 รายการ และข้อจำกัด

| id | ข้อความ | ที่คาดหวัง | ที่ได้ | ประเภทปัญหา |
|---|---|---|---|---|
| g1-063 | `ซื้อไก่ย่าง 40` | อาหาร | อื่นๆ | คำศัพท์นอกคลัง (`ไก่ย่าง` ถูกใช้เป็นตัวทดสอบ G4 ด้วย) |
| g2-036 | `พี่โอนให้ 500` | รายรับ / เงินได้รับ | `IncompleteCommand` (ถามทิศทาง) | ระมัดระวังเกินไป แต่ปลอดภัย |

ข้อสังเกตอย่างตรงไปตรงมา:

- ทั้ง 2 รายการไม่ใช่การสร้างรายการผิดจากข้อความตัวลวง รายการหนึ่งตกไปหมวด `อื่นๆ` ที่ผู้ใช้แก้ได้ และอีกรายการเป็นการถามกลับ
- เดิมการรันรอบแรกพบความผิดพลาด 5 รายการ (97.88%, 231/236) รวมถึงบั๊กจริง `g3-022` (`3/11/69` ถูกตีความเป็น ค.ศ. 2069) และคำศัพท์หมวด `ซื้อเสื้อ` / `รับค่าจ้าง...` หลังแก้กฎปี พ.ศ. 2 หลัก (`43–99` → พ.ศ. `2543–2599`) และเพิ่มคำศัพท์พร้อม regression test ใน `test_phase3_parser_guards.py` ผลเพิ่มขึ้นเป็น 99.15% (234/236) โดย G3, G4 และ G5 ผ่าน 100%
- Corpus นี้ผู้พัฒนาเขียนเอง (synthetic) และมีขนาด 236 ข้อความ ยังไม่ใช่ข้อความจริงจากผู้ใช้ ผลจึงบอกได้ว่ากฎทำงานตามที่ออกแบบ แต่ยังไม่ใช่ความแม่นยำในการใช้งานจริง ตัวชี้วัดด้านนั้นต้องรอผล pilot
- Recall ของรายรับต่ำกว่ารายจ่ายเล็กน้อย เพราะระบบเลือกถามกลับเมื่อประโยคไม่บอกทิศทางชัดเจน ซึ่งเป็นการแลก recall กับความปลอดภัยโดยตั้งใจ

## 6. Privacy-Preserving Pilot Telemetry

ออกแบบตามตาราง "ตัวชี้วัดแบบไม่ระบุตัวตน" ใน [PILOT_TEST.md](PILOT_TEST.md):

- **ปิดเป็นค่าเริ่มต้น:** `record_event` ไม่บันทึกอะไรเลยถ้าไม่ได้ตั้ง environment variable `PILOT_SALT`
- **ตาราง `pilot_events` มีเพียง 4 คอลัมน์:** `id`, `cohort_id`, `kind` และ `day` (วันที่ตามเวลากรุงเทพ) ไม่มี LINE user ID ข้อความ จำนวนเงิน หมวดหมู่ หรือเวลาที่ละเอียดกว่าระดับวัน บันทึกทั้งจากฝั่งแชตและ Mini App writes (ไม่นับซ้ำเมื่อ retry idempotent request) ฐานข้อมูลจำกัด `kind` ไว้ที่ `active`, `save`, `save_from_draft`, `draft`, `unresolved`, `edit`, `delete_latest`
- **Pseudonym ทางเดียว:** `cohort_id = HMAC-SHA256(PILOT_SALT, LINE user ID)` เก็บ salt ไว้นอกฐานข้อมูลและนอก repository ถ้าไม่มี salt จะย้อนหา user ID ไม่ได้
- **Suppression & `as_of`:** ตัวชี้วัดที่คำนวณจากผู้ใช้น้อยกว่า `MIN_COHORT = 5` คนจะแสดงเป็น `n<5` ทั้งจำนวนผู้ทดลอง ทุกอัตรา retention แต่ละวัน และคะแนนเฉลี่ย (นับจากจำนวนผู้ให้คะแนนที่ไม่ซ้ำกัน และกรอง `UserFeedback` ตามวัน `as_of` เช่นเดียวกับ `pilot_events`)
- **รายงาน read-only:** `pilot_report.py` เปิด SQLite ด้วย `mode=ro` และ PostgreSQL ด้วย `SET TRANSACTION READ ONLY`
- **Delete All** ลบ pilot event ของผู้ใช้นั้นด้วย

ตัวชี้วัดที่รายงาน (นิยามอยู่ต้นไฟล์ `pilot_metrics.py`):

| ตัวชี้วัด | นิยาม |
|---|---|
| Participants | จำนวน cohort id ที่ไม่ซ้ำกันซึ่งมี event |
| Successful onboarding | ผู้ทดลองที่บันทึกรายการได้อย่างน้อย 1 รายการ ÷ ผู้ทดลองทั้งหมด |
| Save success rate | (`save` + `save_from_draft`) ÷ (`save` + `draft` + `unresolved`) |
| Delete-latest rate | จำนวนคำสั่งลบล่าสุด ÷ รายการที่บันทึก |
| Edit rate | จำนวนการแก้ไข ÷ รายการที่บันทึก |
| Day-1 / Day-3 / Day-7 retention | ผู้ใช้ที่เริ่มวัน d0 และกลับมาใช้ในวันใดก็ได้ที่ ≥ d0+N (นับเฉพาะผู้ที่ d0+N ≤ วันรายงาน) |
| Satisfaction | ค่าเฉลี่ยคะแนน `UserFeedback` 1–5 |

## 7. คู่มือ Pilot รอบ Alpha / Beta

ใช้ร่วมกับ [PILOT_TEST.md](PILOT_TEST.md) ซึ่งกำหนดจำนวนผู้ทดลอง ระยะเวลา และเกณฑ์ผ่าน

**ก่อนเริ่ม**

1. สร้าง salt แบบสุ่มยาวอย่างน้อย 32 bytes เช่น `python -c "import secrets; print(secrets.token_hex(32))"`
2. ตั้งค่า `PILOT_SALT` (และ `PUBLIC_BASE_URL` / `CRON_SECRET` สำหรับ Vercel cron `/internal/purge`) ใน Environment ของ Vercel (หรือ Render) เท่านั้น ห้ามใส่ใน repository หรือ `.env.example` และห้ามเปลี่ยน `PILOT_SALT` ระหว่างรอบ เพราะ cohort id จะเปลี่ยนตามและ retention จะคำนวณผิด
3. เปิด scope `chat_message.write` ของ LIFF app ใน LINE Developers Console เพื่อให้ปุ่มแจ้งปัญหาในหน้า Settings ส่งข้อความเข้าแชตได้
4. แจ้งผู้ทดลองว่าควรใช้ตัวเลขสมมติ ยกเลิกได้ทุกเมื่อด้วย `ลบข้อมูลทั้งหมด` และแจ้งปัญหาได้ด้วย `แจ้งปัญหา <ข้อความ>`

**ระหว่างทดลอง**

- ผู้ทดลองพิมพ์ `แจ้งปัญหา <ข้อความ>` ในแชต (ไม่เกิน 1000 ตัวอักษร ถ้ายาวกว่านั้นจะถูกปฏิเสธ ไม่ถูกตัด) หรือใช้การ์ด "แจ้งปัญหา" ในหน้า Settings ของ Mini App บอตตอบรหัสอ้างอิง `PR-<id>` ใช้รหัสนี้แทนชื่อผู้ใช้ในตารางบันทึกปัญหา รายงานปัญหาไม่อยู่ใน CSV และไม่กระทบรายการที่ค้างอยู่
- ความพึงพอใจเก็บผ่าน `เสนอแนะ <คะแนน 1–5> [ข้อความ]`

**ดึงรายงาน** (ใช้ได้ทั้ง SQLite path และ `DATABASE_URL` ของ PostgreSQL ถ้าไม่ใส่ `--db` จะใช้ `DATABASE_URL`)

```bash
python pilot_report.py --format markdown --as-of 2026-12-05
python pilot_report.py --format json --db path/to/copy-of-db.sqlite --as-of 2026-12-05
```

ค่าที่น้อยกว่า 5 คนจะแสดงเป็น `n<5` ซึ่งเป็นพฤติกรรมที่ตั้งใจไว้ รอบ Alpha (3–5 คน) จึงมักเห็น `n<5` เกือบทั้งหมด ตัวเลขจริงจะเริ่มเห็นในรอบ Beta (10–20 คน) ห้ามลดค่า `MIN_COHORT` เพื่อให้ได้ตัวเลข

**หลังจบรอบ**

- เก็บเฉพาะ output ของ `pilot_report.py` และผลแบบประเมินแบบรวม ระบุจำนวนผู้ทดลอง ช่วงวันที่ commit ที่ทดสอบ และเงื่อนไข ตาม PILOT_TEST.md
- ลบข้อมูลของผู้ที่ร้องขอ (หรือให้ผู้ทดลองใช้ `ลบข้อมูลทั้งหมด`) แล้วลบค่า `PILOT_SALT` ออกจาก environment เพื่อไม่ให้เชื่อม cohort id กลับไปหาบุคคลได้อีก

## 8. บทเรียนและงานต่อไป

- Benchmark ช่วยหาบั๊กจริงได้ก่อนผู้ใช้เจอ (false positive 2 กรณีในกลุ่มตัวลวง และปัญหาปี พ.ศ. 2 หลักใน g3-022 ซึ่งแก้และเพิ่ม regression test แล้ว)
- งานต่อไป: เริ่มรอบ Alpha/Beta Pilot เพื่อเก็บข้อความที่ผู้ทดลองอนุญาตและไม่ระบุตัวตนมาเพิ่มใน corpus และรายงานผล pilot ตามจริงหลังเก็บข้อมูลแล้วเท่านั้น (เอกสารนี้ยังไม่มีตัวเลขจากผู้ใช้จริง)
