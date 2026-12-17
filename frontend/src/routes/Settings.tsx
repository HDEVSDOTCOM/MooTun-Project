import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import {
  ApiError,
  createRequestId,
  sendMe,
  type AiConsent,
  type ClearKeywordsResponse,
  type DeleteAllActionBody,
  type DeleteAllStartResponse,
  type FeedbackBody,
} from "../api";
import {
  CONFLICT_HINT,
  FALLBACK_FIELD_HINT,
  FieldHint,
  type FieldError,
} from "../components/TransactionSheetFields";
import {
  btnDanger, btnDangerSolid, btnPrimary, btnSecondary, Card, InlineError, inputBase, noticeGood, radioArrows, Skeleton,
} from "../components/ui";
import { canSendToChat, sendChatMessage } from "../liff";
import { useScrollTarget } from "../scroll";
import { useCsvExport } from "../use_csv_export";
import { useSheetOpen } from "../sheet_draft";
import { useMe, useSession } from "../session";
import { ThemeToggle } from "../components/ThemeToggle";
import { CategoriesSheet } from "../components/CategoriesSheet";
import { AccountsSheet } from "../components/AccountsSheet";
import { SettingsFold, SettingsGroup, settingsPart, SettingsRow, settingsRowPart } from "../components/SettingsList";
import { SheetsCard } from "../components/SheetsCard";
import { transactionColors } from "../theme";

const MAX_FEEDBACK_COMMENT = 1000;
// Mirrors the bot's limit for "แจ้งปัญหา <ข้อความ>" (1–1000 characters, rejected, never cut).
const MAX_PROBLEM_REPORT = 1000;
const PROBLEM_REPORT_COMMAND = "แจ้งปัญหา";
const RATINGS = [1, 2, 3, 4, 5] as const;

// Mirrors the chat commands in PRODUCT_SPEC.md; common actions also work directly in the Mini App.
const COMMANDS: [command: string, meaning: string, kind?: keyof typeof transactionColors][] = [
  ["ข้าว 50", "บันทึกรายจ่าย (ไม่จำเป็นต้องพิมพ์ “จ่าย” หากข้อความชัดเจน)", "expense"],
  ["เงินเดือน 20000", "บันทึกรายรับ", "income"],
  ["ได้เงิน 200 เข้าเงินเก็บ", "บันทึกรายรับเข้าบัญชีที่ระบุ", "income"],
  ["โอน 500 จากบัญชีหลักไปเงินเก็บ", "โอนระหว่างบัญชี", "transfer"],
  ["ยอดบัญชี", "ดูยอดแต่ละบัญชี"],
  ["เมื่อวานจ่าย 40 เดินทาง", "บันทึกย้อนหลัง", "expense"],
  ["กะเพรา 50 ↵ ชาไทย 45", "บันทึกหลายรายการพร้อมกัน (แยกบรรทัดละรายการ)", "expense"],
  ["แก้ 60 / แก้ เมื่อวาน", "แก้ไขเฉพาะยอดเงินหรือวันที่ของรายการล่าสุด"],
  ["แก้ ข้าว 60", "แก้ไขรายการล่าสุดทั้งรายการ", "expense"],
  ["ลบรายการล่าสุด", "ลบรายการล่าสุด (ต้องยืนยัน)"],
  ["เลิกทำ", "กู้คืนรายการที่เพิ่งลบ"],
  ["ตั้งเป้า 1500 ซื้อหนังสือ", "ตั้งเป้าหมายการออม"],
  ["ออม 100", "เพิ่มเงินออม"],
  ["ส่งออกข้อมูล", "รับลิงก์ไฟล์ CSV (หมดอายุใน 10 นาที)"],
  ["เสนอแนะ 5 ใช้ง่ายดี", "ให้คะแนนและความเห็น"],
  ["แจ้งปัญหา กดบันทึกไม่ได้", "แจ้งปัญหาการใช้งาน (ได้รหัสอ้างอิง PR-…)"],
  ["ลบข้อมูลทั้งหมด", "ลบข้อมูลการเงินทั้งหมด (ต้องยืนยัน)"],
];

export function Settings() {
  return (
    <div className="space-y-6">
      <SettingsGroup title="บัญชีและหมวดหมู่">
        <AccountsRow />
        <CategoriesRow />
        <LearnedWordsRow />
      </SettingsGroup>
      <SettingsGroup title="การแสดงผล">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2">
          <h3 className="font-semibold">ธีม</h3>
          <ThemeToggle />
        </div>
      </SettingsGroup>
      <SettingsGroup title="ข้อมูลและการเชื่อมต่อ">
        <SheetsCard />
        <ExportRow />
        <AiConsentPart />
      </SettingsGroup>
      <SettingsGroup title="ช่วยเหลือ">
        <ChatCommands />
        <ProblemReportRow />
        <FeedbackPart />
      </SettingsGroup>
      <SettingsGroup title="ความเป็นส่วนตัว">
        <Privacy />
      </SettingsGroup>
      {/* Irreversible, so it sits last and apart, like the ref's ข้อมูล section. */}
      <div className="pt-4">
        <DeleteAllCard />
      </div>
      <p className="pb-2 text-center text-xs text-muted">MooTun</p>
    </div>
  );
}

function ChatCommands() {
  return (
    <SettingsFold name="commands" label="คำสั่งในแชต">
      <p className="mb-3 text-sm text-muted">
        สามารถเพิ่ม แก้ไข หรือลบรายการได้ในแท็บ “รายการ” ส่วนการตั้งเป้าหมายการออม ส่งออก CSV ส่งข้อเสนอแนะ และลบข้อมูลทั้งหมด ทำได้ใน Mini App หรือพิมพ์คำสั่งในแชต
      </p>
      <ul className="divide-y divide-dashed divide-line">
        {COMMANDS.map(([command, meaning, kind]) => (
          <li key={command} className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 py-3">
            {/* font-sans: monospace fonts have no Thai glyphs, so Thai fell back to a mismatched face. */}
            <code className={`rounded-md bg-track px-2 py-0.5 font-sans text-sm ${kind ? transactionColors[kind].text : "text-ink"}`}>{command}</code>
            <span className="text-sm text-muted">{meaning}</span>
          </li>
        ))}
      </ul>
    </SettingsFold>
  );
}

function Privacy() {
  return (
    <SettingsFold name="privacy" label="การใช้และจัดเก็บข้อมูลของคุณ">
      <ul className="list-disc space-y-2 pl-5 text-sm text-ink-2">
        <li>ใช้การยืนยันตัวตน LINE เพื่อเรียกดูเฉพาะข้อมูลของคุณ ไม่ขอชื่อ รูปโปรไฟล์ หรืออีเมล</li>
        <li>Mini App จำเฉพาะธีมที่คุณเลือกและสถานะการแสดงผลของหน้าจอในเบราว์เซอร์ โดยไม่บันทึกโทเคนหรือข้อมูลการเงินลงพื้นที่จัดเก็บถาวร การจัดเก็บภายใน LINE / LIFF เป็นไปตามการทำงานของแพลตฟอร์ม</li>
        <li>เมื่อออกจากหน้านี้ ข้อมูลที่แสดงจะถูกล้าง และจะโหลดใหม่เมื่อกลับมา การปิดหน้านี้ไม่ได้รับประกันว่าออกจากระบบ LINE แล้ว</li>
        <li>ในช่วงทดลองใช้ ระบบอาจเก็บสถิติการใช้งาน ได้แก่ วันที่ใช้งาน และผลของแต่ละครั้ง เช่น จดสำเร็จ แก้ไข ลบ หรือระบบอ่านข้อความไม่ได้ โดยใช้รหัสแทนบัญชี LINE สถิตินี้ไม่มีชื่อ ข้อความ หรือยอดเงิน และรายงานเป็นภาพรวมเท่านั้น หากลบข้อมูลทั้งหมดในช่วงทดลองใช้ สถิติของคุณจะถูกลบด้วย</li>
        <li>ยอดสุทธิของเดือนไม่ใช่ยอดเงินในธนาคาร และการออมแยกจากรายรับรายจ่าย</li>
      </ul>
    </SettingsFold>
  );
}

function AccountsRow() {
  const [open, setOpen] = useSheetOpen("accounts");
  return (
    <div className={settingsRowPart}>
      <SettingsRow label="จัดการบัญชี" kind="sheet" onClick={() => setOpen(true)} />
      {open && <AccountsSheet onClose={() => setOpen(false)} />}
    </div>
  );
}

// Opens as a sheet, so no new path joins SPA_TABS.
function CategoriesRow() {
  const [open, setOpen] = useSheetOpen("categories");
  return (
    <div className={settingsRowPart}>
      <SettingsRow label="จัดการหมวดหมู่" kind="sheet" onClick={() => setOpen(true)}
        help="เพิ่มหมวดของคุณเอง พร้อมไอคอน สี และคำที่ใช้จับคู่ หมวดตั้งต้น 14 หมวดยังอยู่ครบ" />
      {open && <CategoriesSheet onClose={() => setOpen(false)} />}
    </div>
  );
}

const AI_CONSENT_PATH = "/api/me/ai-consent";

function AiConsentPart() {
  const { token, signal, requireAuth } = useSession();
  const { data, error, loading, retry } = useMe<AiConsent>(AI_CONSENT_PATH);
  const [saved, setSaved] = useState<{ data: AiConsent; signal: typeof signal } | null>(null);
  const [sending, setSending] = useState(false);
  const [failed, setFailed] = useState(false);
  const busy = useRef(false);
  const label = useId();
  const help = useId();
  const section = useRef<HTMLDivElement>(null);
  const consent = saved && saved.signal === signal ? saved.data : data;
  const shown = consent?.enabled === true;
  // Without an answer the part says so, so that neither it nor the chat's link to it goes missing.
  const unread = !consent && error !== null;
  // The chat consent card's "อ่านรายละเอียด" opens /settings?section=ai.
  const linked = new URLSearchParams(window.location.search).get("section") === "ai";
  useScrollTarget(linked ? "ai" : null, shown || unread, () => section.current?.scrollIntoView?.({ block: "start" }));
  // Its place is held while the server is asked whether there is an AI to offer.
  if (loading && !consent) return <div className={settingsPart}><Skeleton className="h-[18.5rem] max-[350px]:h-[22.5rem]" /></div>;
  if (unread) {
    return (
      <div ref={section} className={`scroll-mt-4 ${settingsPart}`}>
        <h3 className="mb-2 font-semibold">ให้ AI ช่วยอ่านข้อความ</h3>
        <InlineError onRetry={retry} />
      </div>
    );
  }
  if (consent?.enabled !== true) return null;
  const checked = consent.consented === true;

  const toggle = async () => {
    if (!token || signal?.aborted || busy.current) return;
    busy.current = true;
    setSending(true);
    setFailed(false);
    try {
      const result = await sendMe<AiConsent>("PUT", AI_CONSENT_PATH, token, { consented: !checked });
      if (!signal?.aborted && result) setSaved({ data: result, signal });
    } catch (error) {
      if (signal?.aborted) return;
      if (error instanceof ApiError && error.status === 401) requireAuth();
      else setFailed(true);
    } finally {
      busy.current = false;
      setSending(false);
    }
  };

  return (
    <div ref={section} className={`scroll-mt-4 ${settingsPart}`}>
      <h3 id={label} className="mb-1 font-semibold">ให้ AI ช่วยอ่านข้อความ</h3>
      <p id={help} className="mb-2 text-sm text-muted">
        เมื่อระบบไม่สามารถอ่านรายการได้ ระบบจะส่งข้อความนั้น วันที่ปัจจุบัน ชื่อหมวดหมู่และชื่อบัญชีให้บริการ AI ภายนอก (ผ่าน API) โดยไม่ส่ง LINE user ID คุณต้องตรวจและกดบันทึกเอง สามารถปิดได้ตลอดเวลา
      </p>
      {consent.notice && <p className="mb-2 text-sm font-semibold">{consent.notice}</p>}
      {consent.provider && <p className="mb-2 text-xs text-muted">ผู้ให้บริการ: {consent.provider}</p>}
      <button type="button" role="switch" aria-checked={checked} aria-labelledby={label} aria-describedby={help}
        disabled={!token || sending} className={`${btnSecondary} w-full`} onClick={() => void toggle()}>
        {sending ? "กำลังบันทึก…" : checked ? "เปิดอยู่ · แตะเพื่อปิด" : "ปิดอยู่ · แตะเพื่อเปิด"}
      </button>
      {failed && <InlineError message="บันทึกการตั้งค่าไม่สำเร็จ กรุณาลองอีกครั้ง" />}
    </div>
  );
}

function ExportRow() {
  const { available, sending, statusMessage, errorMessage, handleExport } = useCsvExport();
  if (!available) return null;

  return (
    <div className={settingsRowPart}>
      <SettingsRow label={sending ? "กำลังสร้างไฟล์…" : "ดาวน์โหลด CSV"} kind="download" disabled={sending}
        help="รายรับ รายจ่าย และโอนทั้งหมดเป็นไฟล์ CSV ลิงก์มีอายุ 10 นาที" onClick={() => void handleExport()} />
      {statusMessage && <div role="status" className={`mb-2 ${noticeGood}`}>{statusMessage}</div>}
      {errorMessage && <div className="mb-2"><InlineError message={errorMessage} /></div>}
    </div>
  );
}

// Words the bot learned when the user changed a category. Clearing never touches the transactions.
function LearnedWordsRow() {
  const { token, requireAuth } = useSession();
  const [confirming, setConfirming] = useState(false);
  const [sending, setSending] = useState(false);
  const [doneMessage, setDoneMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const busy = useRef(false);

  const clear = async () => {
    if (!token || busy.current) return;
    busy.current = true;
    setSending(true);
    setErrorMessage(null);
    setDoneMessage(null);
    try {
      const result = await sendMe<ClearKeywordsResponse>("POST", "/api/me/keywords/clear", token, {});
      const cleared = typeof result?.cleared === "number" ? result.cleared : 0;
      setConfirming(false);
      setDoneMessage(cleared > 0 ? `ล้างคำที่จำไว้ ${cleared} คำเรียบร้อยแล้ว` : "ยังไม่มีคำที่จำไว้ให้ล้าง");
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        requireAuth();
      } else if (error instanceof ApiError && error.detail) {
        setErrorMessage(error.detail);
      } else {
        setErrorMessage("ล้างคำที่จำไว้ไม่สำเร็จ กรุณาลองอีกครั้ง");
      }
    } finally {
      busy.current = false;
      setSending(false);
    }
  };

  return (
    <div className={settingsRowPart}>
      <SettingsRow label="ล้างคำที่จำไว้" kind="below" expanded={confirming} disabled={sending}
        help="ระบบจำคำจากการแก้ไขหมวดหมู่ไว้ใช้ครั้งต่อไป การล้างไม่ลบรายการที่บันทึกไว้"
        onClick={() => {
          setConfirming((current) => !current);
          setDoneMessage(null);
          setErrorMessage(null);
        }} />
      {doneMessage && <div role="status" className={`mb-2 ${noticeGood}`}>{doneMessage}</div>}
      {errorMessage && <div className="mb-2"><InlineError message={errorMessage} /></div>}
      {confirming && (
        <div role="alert" className="mb-2 space-y-3 rounded-xl border border-line bg-track p-4">
          <p className="text-sm text-ink-2">
            ระบบจะลบคำที่จำจากการแก้ไขหมวดหมู่ทั้งหมด และจัดหมวดตามเกณฑ์มาตรฐานแทน
          </p>
          <div className="flex gap-3">
            <button
              type="button"
              disabled={sending}
              onClick={() => {
                setConfirming(false);
                setErrorMessage(null);
              }}
              className={`${btnSecondary} flex-1`}
            >
              ยกเลิก
            </button>
            <button type="button" disabled={sending} onClick={() => void clear()} className={`${btnPrimary} flex-1`}>
              {sending ? "กำลังล้าง…" : "ยืนยันล้างคำ"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function FeedbackPart() {
  const { token, requireAuth } = useSession();
  const commentId = useId();
  const [rating, setRating] = useState<number | null>(null);
  const [comment, setComment] = useState("");
  const [sending, setSending] = useState(false);
  const [fieldError, setFieldError] = useState<FieldError | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [doneMessage, setDoneMessage] = useState<string | null>(null);
  const busy = useRef(false);
  // Reuse request_id on retries of the same payload; generate a fresh one when rating/comment changes.
  const pendingRequest = useRef<{ signature: string; id: string } | null>(null);

  const rate = (stars: number) => {
    setRating(stars);
    setDoneMessage(null);
    if (fieldError?.field === "rating") setFieldError(null);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!token || busy.current) return;
    setErrorMessage(null);
    setDoneMessage(null);

    if (rating === null || rating < 1 || rating > 5) {
      setFieldError({ field: "rating", message: "กรุณาเลือกคะแนนระหว่าง 1 ถึง 5 ดาว" });
      return;
    }

    const trimmedComment = comment.trim();
    if (trimmedComment.length > MAX_FEEDBACK_COMMENT) {
      setFieldError({ field: "comment", message: `ข้อเสนอแนะต้องไม่เกิน ${MAX_FEEDBACK_COMMENT} ตัวอักษร` });
      return;
    }

    const basePayload = {
      rating,
      comment: trimmedComment || null,
    };
    const signature = JSON.stringify(basePayload);
    if (pendingRequest.current?.signature !== signature) {
      pendingRequest.current = { signature, id: createRequestId() };
    }
    const body: FeedbackBody = {
      request_id: pendingRequest.current.id,
      ...basePayload,
    };

    busy.current = true;
    setSending(true);
    setFieldError(null);
    try {
      await sendMe<null>("POST", "/api/me/feedback", token, body);
      pendingRequest.current = null;
      busy.current = false;
      setSending(false);
      setRating(null);
      setComment("");
      setDoneMessage("ขอบคุณสำหรับคะแนนและข้อเสนอแนะ");
    } catch (error) {
      busy.current = false;
      setSending(false);
      if (error instanceof ApiError && error.status === 401) {
        requireAuth();
      } else if (error instanceof ApiError && error.code === "INVALID_FIELD" && error.field && error.field !== "body") {
        setFieldError({ field: error.field, message: error.detail ?? FALLBACK_FIELD_HINT });
      } else if (error instanceof ApiError && error.code === "CONFLICT") {
        setErrorMessage(error.detail ?? CONFLICT_HINT);
      } else {
        setErrorMessage("");
      }
    }
  };

  return (
    <div className={settingsPart}>
      <h3 className="mb-1 font-semibold">ให้คะแนนและข้อเสนอแนะ</h3>
      <form onSubmit={(event) => void submit(event)} noValidate className="space-y-3">
        <div>
          <p className="text-sm text-muted">ความพึงพอใจ (1–5 ดาว)</p>
          <div role="radiogroup" aria-label="คะแนนความพึงพอใจ" className="mt-2 grid grid-cols-5 gap-2">
            {RATINGS.map((stars, index) => {
              const selected = rating === stars;
              const filled = rating !== null && stars <= rating;
              return (
                <button
                  key={stars}
                  type="button"
                  role="radio"
                  aria-checked={selected}
                  aria-label={`${stars} ดาว`}
                  disabled={sending}
                  tabIndex={stars === (rating ?? RATINGS[0]) ? 0 : -1}
                  onClick={() => rate(stars)}
                  onKeyDown={(event) => radioArrows(event, index, RATINGS.length, (next) => rate(RATINGS[next]))}
                  // Stars fill up to the choice; the chosen one also takes the accent border.
                  className={`grid min-h-11 place-items-center rounded-[10px] border transition-[scale,color,border-color] duration-100 active:scale-[0.96] ${
                    selected ? "border-brand" : "border-line"
                  } ${filled ? "text-rating-star" : "text-ink-2"} bg-canvas`}
                >
                  <svg viewBox="0 0 24 24" width="24" height="24" stroke="currentColor" strokeWidth="1.5"
                    strokeLinejoin="round" fill={filled ? "currentColor" : "none"} aria-hidden="true">
                    <path d="M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8L12 16.9l-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z" />
                  </svg>
                </button>
              );
            })}
          </div>
          <FieldHint message={fieldError?.field === "rating" ? fieldError.message : null} />
        </div>

        <div>
          <label htmlFor={commentId} className="text-sm text-muted">ข้อเสนอแนะเพิ่มเติม (ไม่บังคับ)</label>
          <textarea
            id={commentId}
            rows={2}
            maxLength={MAX_FEEDBACK_COMMENT}
            disabled={sending}
            value={comment}
            placeholder="ระบุสิ่งที่ชอบหรือต้องการให้ปรับปรุง"
            onChange={(event) => {
              setComment(event.target.value);
              setDoneMessage(null);
              if (fieldError?.field === "comment") setFieldError(null);
            }}
            aria-invalid={fieldError?.field === "comment"}
            className={`mt-1 ${inputBase} py-3${fieldError?.field === "comment" ? " border-negative" : ""}`}
          />
          <FieldHint message={fieldError?.field === "comment" ? fieldError.message : null} />
        </div>

        {doneMessage && (
          <div role="status" className={noticeGood}>
            {doneMessage}
          </div>
        )}
        {errorMessage !== null && <InlineError message={errorMessage || undefined} />}

        <button
          type="submit"
          disabled={sending}
          className={`${btnSecondary} w-full`}
        >
          {sending ? "กำลังส่ง…" : "ส่งข้อเสนอแนะ"}
        </button>
      </form>
    </div>
  );
}

// Sends "แจ้งปัญหา <ข้อความ>" into the chat as the user; the bot stores it and answers with PR-<id>.
// Nothing is sent to /api/me and the text is never logged or kept after sending.
function ProblemReportRow() {
  const textId = useId();
  const counterId = useId();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [fieldMessage, setFieldMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [doneMessage, setDoneMessage] = useState<string | null>(null);
  const busy = useRef(false);
  const available = canSendToChat();
  const length = text.length;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (busy.current) return;
    setErrorMessage(null);
    setDoneMessage(null);
    if (!available) return;

    const body = text.trim();
    if (body.length === 0) {
      setFieldMessage("กรุณาพิมพ์รายละเอียดปัญหา");
      return;
    }
    if (body.length > MAX_PROBLEM_REPORT) {
      setFieldMessage(`รายละเอียดปัญหาต้องไม่เกิน ${MAX_PROBLEM_REPORT} ตัวอักษร`);
      return;
    }

    busy.current = true;
    setSending(true);
    setFieldMessage(null);
    const sent = await sendChatMessage(`${PROBLEM_REPORT_COMMAND} ${body}`);
    busy.current = false;
    setSending(false);
    if (sent) {
      setText("");
      setOpen(false);
      setDoneMessage("ส่งรายงานปัญหาในแชตเรียบร้อยแล้ว ระบบจะตอบรหัสอ้างอิง PR- ในแชต");
    } else {
      setErrorMessage("ไม่สามารถส่งข้อความเข้าแชตได้ กรุณาพิมพ์ “แจ้งปัญหา <ข้อความ>” ในแชตแทน");
    }
  };

  return (
    <div className={settingsRowPart}>
      <SettingsRow label="แจ้งปัญหา" kind="below" expanded={open} disabled={!available || sending}
        help="ส่งรายละเอียดให้ทีมงาน และรับรหัสอ้างอิง PR- ในแชต โดยไม่กระทบรายการที่บันทึกไว้"
        onClick={() => {
          setOpen((current) => !current);
          setFieldMessage(null);
          setDoneMessage(null);
          setErrorMessage(null);
        }} />

      {!available && (
        <p role="note" className="mb-2 rounded-xl bg-track px-3 py-2 text-sm text-ink-2">
          สามารถส่งได้เมื่อเปิดหน้านี้จากแชตในแอป LINE หรือพิมพ์ “แจ้งปัญหา &lt;ข้อความ&gt;” ในแชต
        </p>
      )}

      {doneMessage && <div role="status" className={`mb-2 ${noticeGood}`}>{doneMessage}</div>}

      {open && (
        <form onSubmit={(event) => void submit(event)} noValidate className="space-y-3 pt-1 pb-2">
          <div>
            <label htmlFor={textId} className="text-sm text-muted">รายละเอียดปัญหา</label>
            <textarea
              id={textId}
              rows={4}
              maxLength={MAX_PROBLEM_REPORT}
              disabled={sending}
              value={text}
              placeholder="เช่น กดบันทึกแล้วหน้าค้าง"
              aria-describedby={counterId}
              aria-invalid={fieldMessage !== null}
              onChange={(event) => {
                setText(event.target.value);
                if (fieldMessage) setFieldMessage(null);
              }}
              className={`mt-1 ${inputBase} py-3${fieldMessage ? " border-negative" : ""}`}
            />
            <p id={counterId} aria-live="polite" className="text-right text-xs text-muted">
              {length}/{MAX_PROBLEM_REPORT}
            </p>
            <FieldHint message={fieldMessage} />
          </div>

          {errorMessage && <InlineError message={errorMessage} />}

          <div className="flex gap-3">
            <button
              type="button"
              disabled={sending}
              onClick={() => {
                setOpen(false);
                setFieldMessage(null);
                setErrorMessage(null);
              }}
              className={`${btnSecondary} flex-1`}
            >
              ยกเลิก
            </button>
            <button
              type="submit"
              disabled={sending || !available || text.trim().length === 0}
              className={`${btnPrimary} flex-1`}
            >
              {sending ? "กำลังส่ง…" : "ส่งแจ้งปัญหา"}
            </button>
          </div>
        </form>
      )}
    </div>
  );
}

function DeleteAllCard() {
  const { token, reload, requireAuth } = useSession();
  const [pending, setPending] = useState<DeleteAllStartResponse | null>(null);
  const [busyAction, setBusyAction] = useState<"start" | "confirm" | "cancel" | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const pendingRef = useRef<DeleteAllStartResponse | null>(null);
  const tokenRef = useRef<string | null>(token);
  const completedRef = useRef(false);

  pendingRef.current = pending;
  tokenRef.current = token;

  // Cancel any unconfirmed delete-all step when leaving the Settings screen.
  useEffect(() => () => {
    const active = pendingRef.current;
    const activeToken = tokenRef.current;
    if (active && activeToken && !completedRef.current) {
      const body: DeleteAllActionBody = { action_id: active.action_id, version: active.version };
      void sendMe<null>("POST", "/api/me/delete-all/cancel", activeToken, body).catch(() => {});
    }
  }, []);

  const handleStart = async () => {
    if (!token || busyAction) return;
    setBusyAction("start");
    setErrorMessage(null);
    setDone(false);
    completedRef.current = false;
    try {
      const started = await sendMe<DeleteAllStartResponse>("POST", "/api/me/delete-all", token, {});
      if (!started) throw new ApiError(500, "DATA_UNAVAILABLE");
      setPending(started);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        requireAuth();
      } else if (error instanceof ApiError && error.code === "NOT_FOUND") {
        setErrorMessage("ไม่มีข้อมูลให้ลบ");
      } else if (error instanceof ApiError && error.code === "CONFLICT") {
        setErrorMessage("คำสั่งหมดอายุหรือมีคำสั่งอื่นค้างอยู่ กรุณาเริ่มใหม่อีกครั้ง");
      } else {
        setErrorMessage("ไม่สามารถเริ่มขั้นตอนลบข้อมูลได้ชั่วคราว กรุณาลองอีกครั้ง");
      }
    } finally {
      setBusyAction(null);
    }
  };

  const handleConfirm = async () => {
    if (!token || !pending || busyAction) return;
    setBusyAction("confirm");
    setErrorMessage(null);
    const body: DeleteAllActionBody = { action_id: pending.action_id, version: pending.version };
    try {
      await sendMe<null>("POST", "/api/me/delete-all/confirm", token, body);
      completedRef.current = true;
      pendingRef.current = null;
      setPending(null);
      setDone(true);
      reload();
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        requireAuth();
      } else if (error instanceof ApiError && error.code === "CONFLICT") {
        pendingRef.current = null;
        setPending(null);
        setErrorMessage("คำสั่งยืนยันหมดอายุหรือมีการเปลี่ยนแปลงข้อมูล กรุณาเริ่มใหม่อีกครั้ง");
      } else {
        setErrorMessage("ลบข้อมูลไม่สำเร็จ กรุณาลองอีกครั้ง");
      }
    } finally {
      setBusyAction(null);
    }
  };

  const handleCancel = async () => {
    if (!token || !pending || busyAction) return;
    setBusyAction("cancel");
    setErrorMessage(null);
    const body: DeleteAllActionBody = { action_id: pending.action_id, version: pending.version };
    try {
      await sendMe<null>("POST", "/api/me/delete-all/cancel", token, body);
      pendingRef.current = null;
      setPending(null);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        requireAuth();
      } else if (error instanceof ApiError && error.code === "CONFLICT") {
        pendingRef.current = null;
        setPending(null);
        setErrorMessage("คำสั่งยืนยันหมดอายุแล้ว หากต้องการลบกรุณาเริ่มใหม่อีกครั้ง");
      } else {
        setErrorMessage("ยกเลิกไม่สำเร็จ กรุณาลองอีกครั้ง");
      }
    } finally {
      setBusyAction(null);
    }
  };

  return (
    <Card>
      <h2 className="mb-1 text-lg font-semibold">ลบข้อมูลทั้งหมด</h2>
      <p className="mb-3 text-sm text-muted">
        ลบรายการรายรับรายจ่าย เป้าหมายการออม ข้อเสนอแนะ และรายงานปัญหาทั้งหมดอย่างถาวร ไม่สามารถกู้คืนได้
      </p>

      {done && (
        <div role="status" className={`mb-3 ${noticeGood}`}>
          ลบข้อมูลทั้งหมดเรียบร้อยแล้ว
        </div>
      )}

      {errorMessage && (
        <div className="mb-3">
          <InlineError message={errorMessage} />
        </div>
      )}

      {!pending ? (
        <button
          type="button"
          disabled={busyAction !== null}
          onClick={() => void handleStart()}
          className={`${btnDanger} w-full`}
        >
          {busyAction === "start" ? "กำลังตรวจสอบข้อมูล…" : "ลบข้อมูลทั้งหมด"}
        </button>
      ) : (
        <div role="alert" className="space-y-3 rounded-xl border border-expense-ink bg-expense-soft p-4">
          <p className="font-medium text-negative">
            ยืนยันการลบข้อมูลทั้งหมดอย่างถาวร
          </p>
          <p className="text-sm text-ink-2">
            พบรายการรายรับรายจ่าย {pending.transaction_count} รายการ การลบนี้จะลบข้อมูลทั้งหมดรวมถึงเป้าหมายการออม ข้อเสนอแนะ และรายงานปัญหา และไม่สามารถกู้คืนได้
          </p>
          {pending.sheet_linked && (
            <p className="text-sm text-ink-2">
              ระบบจะยกเลิกการเชื่อม Google Sheets ด้วย แต่แถวที่อยู่ในชีตจะไม่ถูกลบ กรุณาลบในชีตเอง
            </p>
          )}
          <div className="flex gap-3">
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() => void handleCancel()}
              className={`${btnSecondary} flex-1`}
            >
              {busyAction === "cancel" ? "กำลังยกเลิก…" : "ยกเลิก"}
            </button>
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() => void handleConfirm()}
              className={`${btnDangerSolid} flex-1`}
            >
              {busyAction === "confirm" ? "กำลังลบ…" : "ยืนยันลบข้อมูลทั้งหมด"}
            </button>
          </div>
        </div>
      )}
    </Card>
  );
}
