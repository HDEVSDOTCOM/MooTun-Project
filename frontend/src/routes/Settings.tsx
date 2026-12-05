import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import {
  ApiError,
  createRequestId,
  sendMe,
  type DeleteAllActionBody,
  type DeleteAllStartResponse,
  type ExportResponse,
  type FeedbackBody,
} from "../api";
import {
  CONFLICT_HINT,
  FALLBACK_FIELD_HINT,
  FieldHint,
  type FieldError,
} from "../components/TransactionSheetFields";
import { Card, CardTitle, InlineError } from "../components/ui";
import { canSendToChat, openExternalUrl, sendChatMessage } from "../liff";
import { useSession } from "../session";

const MAX_FEEDBACK_COMMENT = 1000;
// Mirrors the bot's limit for "แจ้งปัญหา <ข้อความ>" (1–1000 characters, rejected, never cut).
const MAX_PROBLEM_REPORT = 1000;
const PROBLEM_REPORT_COMMAND = "แจ้งปัญหา";
const RATINGS = [1, 2, 3, 4, 5] as const;

// Mirrors the chat commands in PRODUCT_SPEC.md; common actions also work directly in the Mini App.
const COMMANDS: [string, string][] = [
  ["ข้าว 50", "จดรายจ่าย (ไม่ต้องพิมพ์ “จ่าย” ถ้าชัดเจน)"],
  ["เงินเดือน 20000", "จดรายรับ"],
  ["เมื่อวานจ่าย 40 เดินทาง", "จดย้อนหลัง"],
  ["กะเพรา 50 ↵ ชาไทย 45", "จดหลายรายการพร้อมกัน (แยกบรรทัดละรายการ)"],
  ["แก้ 60 / แก้ เมื่อวาน", "แก้เฉพาะยอดเงินหรือวันที่ของรายการล่าสุด"],
  ["แก้ ข้าว 60", "แก้รายการล่าสุดแบบเต็ม"],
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
    <div className="space-y-4">
      <ExportCard />
      <FeedbackCard />
      <ProblemReportCard />
      <DeleteAllCard />
      <Card>
        <CardTitle>คำสั่งในแชต</CardTitle>
        <p className="mb-3 text-sm text-muted">
          แตะรายการในแท็บ “รายการ” เพื่อเพิ่ม แก้ไขหรือลบได้ทันที ตั้งเป้าออมเงิน ส่งออก CSV ส่งข้อเสนอแนะ และลบข้อมูลทั้งหมดได้ใน Mini App หรือพิมพ์คำสั่งในแชตกับน้องหมูตุ๋น
        </p>
        <ul className="divide-y divide-line">
          {COMMANDS.map(([command, meaning]) => (
            <li key={command} className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1 py-2.5">
              <code className="rounded-lg bg-brand-soft px-2 py-0.5 font-sans text-sm font-medium text-brand">{command}</code>
              <span className="text-sm text-muted">{meaning}</span>
            </li>
          ))}
        </ul>
      </Card>
      <Card>
        <CardTitle>ความเป็นส่วนตัว</CardTitle>
        <ul className="list-disc space-y-2 pl-5 text-sm leading-relaxed">
          <li>ใช้การยืนยันตัวตน LINE เพื่อเรียกดูเฉพาะข้อมูลของคุณ ไม่ขอชื่อ รูปโปรไฟล์ หรืออีเมล</li>
          <li>หน้านี้ไม่บันทึกโทเคนหรือข้อมูลการเงินลงพื้นที่จัดเก็บถาวรของเบราว์เซอร์ การจัดเก็บภายใน LINE / LIFF เป็นไปตามการทำงานของแพลตฟอร์ม</li>
          <li>ออกจากหน้านี้แล้ว ข้อมูลที่แสดงจะถูกล้าง กลับมาเมื่อไรจะโหลดใหม่ การปิดหน้านี้ไม่ได้รับประกันว่าออกจากระบบ LINE</li>
          <li>ยอดสุทธิของเดือนไม่ใช่ยอดเงินในธนาคาร และการออมแยกจากรายรับรายจ่าย</li>
        </ul>
      </Card>
      <p className="pb-2 text-center text-xs text-muted">MooTun · Developing</p>
    </div>
  );
}

function ExportCard() {
  const { token, requireAuth } = useSession();
  const [sending, setSending] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const busy = useRef(false);

  const handleExport = async () => {
    if (!token || busy.current) return;
    busy.current = true;
    setSending(true);
    setStatusMessage(null);
    setErrorMessage(null);
    try {
      const response = await sendMe<ExportResponse>("POST", "/api/me/export", token, {});
      if (!response || typeof response.url !== "string" || !openExternalUrl(response.url)) {
        setErrorMessage("ไม่สามารถเปิดลิงก์ดาวน์โหลดได้ กรุณาลองอีกครั้ง");
      } else {
        setStatusMessage("กำลังเปิดลิงก์ดาวน์โหลด CSV (ลิงก์ใช้ได้ 10 นาที)");
      }
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        requireAuth();
      } else if (error instanceof ApiError && error.code === "NOT_FOUND") {
        setErrorMessage("ยังไม่มีรายการสำหรับส่งออก");
      } else {
        setErrorMessage("ไม่สามารถสร้างลิงก์ดาวน์โหลดได้ชั่วคราว กรุณาลองอีกครั้ง");
      }
    } finally {
      busy.current = false;
      setSending(false);
    }
  };

  return (
    <Card>
      <CardTitle>ส่งออกข้อมูล</CardTitle>
      <p className="mb-3 text-sm text-muted">
        ดาวน์โหลดรายการรายรับรายจ่ายทั้งหมดเป็นไฟล์ CSV ลิงก์มีอายุ 10 นาที
      </p>
      {statusMessage && (
        <div role="status" className="mb-3 rounded-2xl bg-income-soft/80 px-3 py-2 text-sm font-medium text-income">
          {statusMessage}
        </div>
      )}
      {errorMessage && (
        <div className="mb-3">
          <InlineError message={errorMessage} />
        </div>
      )}
      <button
        type="button"
        disabled={sending}
        onClick={() => void handleExport()}
        className="min-h-11 w-full rounded-2xl bg-brand font-display font-medium text-white shadow-[0_6px_16px_-8px_rgba(216,27,114,.7)] disabled:opacity-60"
      >
        {sending ? "กำลังสร้างไฟล์…" : "ดาวน์โหลด CSV"}
      </button>
    </Card>
  );
}

function FeedbackCard() {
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
    <Card>
      <CardTitle>ให้คะแนนและข้อเสนอแนะ</CardTitle>
      <form onSubmit={(event) => void submit(event)} noValidate className="space-y-3">
        <div>
          <p className="text-sm text-muted">ความพึงพอใจ (1–5 ดาว)</p>
          <div role="radiogroup" aria-label="คะแนนความพึงพอใจ" className="mt-2 grid grid-cols-5 gap-2">
            {RATINGS.map((stars) => {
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
                  onClick={() => {
                    setRating(stars);
                    setDoneMessage(null);
                    if (fieldError?.field === "rating") setFieldError(null);
                  }}
                  className={`min-h-11 rounded-2xl border font-display text-sm font-medium transition-colors duration-150 ${
                    selected
                      ? "border-brand bg-brand text-white"
                      : filled
                        ? "border-brand bg-brand-soft text-brand"
                        : "border-line bg-canvas text-muted"
                  }`}
                >
                  <span aria-hidden="true">★</span> {stars}
                </button>
              );
            })}
          </div>
          <FieldHint message={fieldError?.field === "rating" ? fieldError.message : null} />
        </div>

        <div>
          <label htmlFor={commentId} className="text-sm text-muted">ข้อเสนอแนะเพิ่มเติม (ไม่ใส่ก็ได้)</label>
          <textarea
            id={commentId}
            rows={3}
            maxLength={MAX_FEEDBACK_COMMENT}
            disabled={sending}
            value={comment}
            placeholder="บอกสิ่งที่ชอบหรืออยากให้ปรับปรุง"
            onChange={(event) => {
              setComment(event.target.value);
              setDoneMessage(null);
              if (fieldError?.field === "comment") setFieldError(null);
            }}
            aria-invalid={fieldError?.field === "comment"}
            className={`mt-1 w-full rounded-2xl border bg-canvas p-3 text-base text-ink disabled:opacity-60 ${
              fieldError?.field === "comment" ? "border-expense" : "border-line"
            }`}
          />
          <FieldHint message={fieldError?.field === "comment" ? fieldError.message : null} />
        </div>

        {doneMessage && (
          <div role="status" className="rounded-2xl bg-income-soft/80 px-3 py-2 text-sm font-medium text-income">
            {doneMessage}
          </div>
        )}
        {errorMessage !== null && <InlineError message={errorMessage || undefined} />}

        <button
          type="submit"
          disabled={sending}
          className="min-h-11 w-full rounded-2xl bg-brand-soft font-display font-medium text-brand disabled:opacity-60"
        >
          {sending ? "กำลังส่ง…" : "ส่งข้อเสนอแนะ"}
        </button>
      </form>
    </Card>
  );
}

// Sends "แจ้งปัญหา <ข้อความ>" into the chat as the user; the bot stores it and answers with PR-<id>.
// Nothing is sent to /api/me and the text is never logged or kept after sending.
function ProblemReportCard() {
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
      setDoneMessage("ส่งแจ้งปัญหาในแชตแล้ว น้องหมูตุ๋นจะตอบรหัสอ้างอิง PR- ในแชต");
    } else {
      setErrorMessage("ส่งข้อความเข้าแชตไม่สำเร็จ ลองพิมพ์ “แจ้งปัญหา <ข้อความ>” ในแชตกับน้องหมูตุ๋นแทน");
    }
  };

  return (
    <Card>
      <CardTitle>แจ้งปัญหา</CardTitle>
      <p className="mb-3 text-sm text-muted">
        พบปัญหาในการใช้งาน? ส่งรายละเอียดให้ทีมงาน ระบบจะตอบรหัสอ้างอิง PR- ในแชต ไม่กระทบรายการที่จดไว้
      </p>

      {!available && (
        <p role="note" className="mb-3 rounded-2xl bg-brand-soft px-3 py-2 text-sm text-brand">
          ส่งได้เมื่อเปิดหน้านี้จากแชตกับน้องหมูตุ๋นในแอป LINE หรือพิมพ์ “แจ้งปัญหา &lt;ข้อความ&gt;” ในแชตได้เลย
        </p>
      )}

      {doneMessage && (
        <div role="status" className="mb-3 rounded-2xl bg-income-soft/80 px-3 py-2 text-sm font-medium text-income">
          {doneMessage}
        </div>
      )}

      {!open ? (
        <button
          type="button"
          disabled={!available}
          onClick={() => {
            setOpen(true);
            setDoneMessage(null);
            setErrorMessage(null);
          }}
          className="min-h-11 w-full rounded-2xl bg-brand-soft font-display font-medium text-brand disabled:opacity-60"
        >
          แจ้งปัญหา
        </button>
      ) : (
        <form onSubmit={(event) => void submit(event)} noValidate className="space-y-3">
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
              className={`mt-1 w-full rounded-2xl border bg-canvas p-3 text-base text-ink disabled:opacity-60 ${
                fieldMessage ? "border-expense" : "border-line"
              }`}
            />
            <p id={counterId} aria-live="polite" className="text-right text-xs text-muted">
              {length}/{MAX_PROBLEM_REPORT}
            </p>
            <FieldHint message={fieldMessage} />
          </div>

          {errorMessage && <InlineError message={errorMessage} />}

          <div className="flex gap-2">
            <button
              type="button"
              disabled={sending}
              onClick={() => {
                setOpen(false);
                setFieldMessage(null);
                setErrorMessage(null);
              }}
              className="min-h-11 flex-1 rounded-2xl bg-card font-display font-medium text-ink disabled:opacity-60"
            >
              ยกเลิก
            </button>
            <button
              type="submit"
              disabled={sending || !available || text.trim().length === 0}
              className="min-h-11 flex-1 rounded-2xl bg-brand font-display font-medium text-white disabled:opacity-60"
            >
              {sending ? "กำลังส่ง…" : "ส่งแจ้งปัญหา"}
            </button>
          </div>
        </form>
      )}
    </Card>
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
      <CardTitle>ลบข้อมูลทั้งหมด</CardTitle>
      <p className="mb-3 text-sm text-muted">
        ลบรายการรายรับรายจ่าย เป้าหมายการออม ข้อเสนอแนะ และรายงานปัญหาทั้งหมดอย่างถาวร ไม่สามารถกู้คืนได้
      </p>

      {done && (
        <div role="status" className="mb-3 rounded-2xl bg-income-soft/80 px-3 py-2 text-sm font-medium text-income">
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
          className="min-h-11 w-full rounded-2xl border border-expense bg-expense-soft/60 font-display font-medium text-expense disabled:opacity-60"
        >
          {busyAction === "start" ? "กำลังตรวจสอบข้อมูล…" : "ลบข้อมูลทั้งหมด"}
        </button>
      ) : (
        <div role="alert" className="space-y-3 rounded-2xl border border-expense bg-expense-soft/60 p-3">
          <p className="text-sm font-semibold text-expense">
            ยืนยันการลบข้อมูลทั้งหมดอย่างถาวร
          </p>
          <p className="text-sm text-ink">
            พบรายการรายรับรายจ่าย {pending.transaction_count} รายการ การลบนี้จะลบข้อมูลทั้งหมดรวมถึงเป้าหมายการออม ข้อเสนอแนะ และรายงานปัญหา และไม่สามารถกู้คืนได้
          </p>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() => void handleCancel()}
              className="min-h-11 flex-1 rounded-2xl bg-card font-display font-medium text-ink disabled:opacity-60"
            >
              {busyAction === "cancel" ? "กำลังยกเลิก…" : "ยกเลิก"}
            </button>
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() => void handleConfirm()}
              className="min-h-11 flex-1 rounded-2xl bg-expense font-display font-medium text-white disabled:opacity-60"
            >
              {busyAction === "confirm" ? "กำลังลบ…" : "ยืนยันลบข้อมูลทั้งหมด"}
            </button>
          </div>
        </div>
      )}
    </Card>
  );
}
