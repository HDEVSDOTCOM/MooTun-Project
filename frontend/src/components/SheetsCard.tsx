import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { ApiError, createRequestId, sendMe, type SheetExport, type SheetLink, type SheetState, type WriteBody, type WriteMethod } from "../api";
import { openExternalUrl } from "../liff";
import { useKept, useScrollTarget, useVisit } from "../scroll";
import { useMe, useSession } from "../session";
import { rememberSheetPlace, sheetPlace } from "../sheet_place";
import { settingsPart, SettingsRow } from "./SettingsList";
import { FieldHint, refusal, useShowRefusal } from "./TransactionSheetFields";
import { btnDanger, btnGhost, btnPrimary, btnSecondary, InlineError, inputBase, noticeGood, Skeleton } from "./ui";

export const SHEET_PATH = "/api/me/sheet";
const MAX_NICKNAME = 40;
const FAILED = "ดำเนินการไม่สำเร็จ กรุณาลองอีกครั้ง";
const SHARED_WARNING = "ทุกคนที่เปิดชีตนี้ได้จะเห็นรายการทั้งหมดในชีต รวมถึงยอดเงินและรายละเอียด หากหลายคนเชื่อมชีตเดียวกัน รายการจะอยู่รวมกันในแท็บเดียว";

const time = new Intl.DateTimeFormat("th-TH", { timeZone: "Asia/Bangkok", hour: "2-digit", minute: "2-digit" });

type Run = <T = SheetState>(
  name: string, method: WriteMethod, path: string, body: WriteBody,
  onDone?: (result: T | null) => void, onError?: (reason: unknown) => void,
) => Promise<void>;

interface StepProps {
  run: Run;
  busy: string | null;
  fieldError: { field: string; message: string } | null;
}

/** Link the user's own Google Sheet: a part of ตั้งค่า. Hidden unless the server has a service account. */
export function SheetsCard() {
  const { token, signal, requireAuth } = useSession();
  const { data, error: unread, loading, retry } = useMe<SheetState>(SHEET_PATH);
  // The last answer stays on screen while a fresh one loads.
  const [state, setState] = useState<SheetState | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [fieldError, setFieldError] = useState<StepProps["fieldError"]>(null);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const running = useRef(false);
  const acted = useRef<string | null>(null); // the visit a button here was last used in
  const section = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (data) setState(data);
  }, [data]);

  const shown = state?.enabled === true && Boolean(state.service_account_email);
  const link = shown ? state?.link ?? null : null;
  const [place] = useState(sheetPlace);
  useEffect(() => {
    if (state) rememberSheetPlace(shown ? section.current : null);
  }, [state, shown]);
  const pending = link?.status === "pending";
  // "เชื่อมชีต" in chat opens /settings?section=sheets. A waiting code is also brought into view
  // after an action here or when LINE reloads the page on the way back from the sheet, but not
  // after a tab or link inside the app, which starts at the top.
  const { id: visit, switched } = useVisit();
  const linked = new URLSearchParams(window.location.search).get("section");
  const code = pending && !linked && (!switched || acted.current === visit);
  // Without an answer the part says so, so that neither it nor the chat's link to it goes missing.
  // It stays out of sight where the server had no such part the last time.
  const failed = !state && Boolean(unread) && place !== 0;
  useScrollTarget(failed && linked === "sheets" ? "sheets" : !shown ? null : linked === "sheets" ? "sheets" : code ? "code" : null, true,
    () => section.current?.scrollIntoView?.({ block: "start" }));

  // Its place is held while the server is asked whether the feature is on, and for the one render
  // between the answer and the state it sets: as tall as the last time, else as an unlinked one.
  if (!state && (loading || data) && place !== 0) {
    return place === null
      ? <div className={settingsPart}><Skeleton className="h-[7.9rem] max-[350px]:h-[9.3rem]" /></div>
      : <div className={settingsPart} style={{ height: `${place}rem` }}><Skeleton className="h-full" /></div>;
  }
  if (failed) {
    return (
      <div ref={section} className={`scroll-mt-4 ${settingsPart}`}>
        <h3 className="mb-2 font-semibold">เชื่อม Google Sheets</h3>
        <InlineError onRetry={retry} />
      </div>
    );
  }
  if (!shown || !state) return null;

  const run: Run = async <T,>(name: string, method: WriteMethod, path: string, body: WriteBody,
    onDone?: (result: T | null) => void, onError?: (reason: unknown) => void) => {
    if (!token || signal?.aborted || running.current) return;
    running.current = true;
    acted.current = visit;
    setBusy(name);
    setFieldError(null);
    setError(null);
    setDone(null);
    try {
      const result = await sendMe<T>(method, path, token, body);
      if (signal?.aborted) return;
      // Every route but the export answers with the card's new state.
      const next = result as SheetState | null;
      if (next?.enabled) setState(next);
      onDone?.(result);
    } catch (reason) {
      if (signal?.aborted) return;
      onError?.(reason);
      if (!(reason instanceof ApiError)) {
        setError(FAILED);
      } else if (reason.status === 401) {
        requireAuth();
      } else if (reason.field === "sheet_url" || reason.field === "nickname") {
        setFieldError({ field: reason.field, message: reason.detail ?? FAILED });
      } else {
        setError(reason.detail ?? FAILED);
        // A failed check costs a try, and the last one removes the code.
        if (name === "verify") retry();
      }
    } finally {
      running.current = false;
      setBusy(null);
    }
  };
  const steps = { run, busy, fieldError };

  return (
    <div ref={section} className={`scroll-mt-4 ${settingsPart}`}>
      <h3 className="mb-1 font-semibold">เชื่อม Google Sheets</h3>
      <div className="space-y-4">
        {done && <p role="status" className={noticeGood}>{done}</p>}
        {link === null ? <StartSteps {...steps} email={state.service_account_email ?? ""} />
          : link.status === "pending" ? <CodeSteps {...steps} link={link} onLinked={() => setDone("เชื่อมชีตเรียบร้อยแล้ว")} />
            : <Linked {...steps} link={link} email={state.service_account_email ?? ""} onDone={setDone} />}
        {error && <InlineError message={error} />}
        {link && (
          <Unlink pending={pending} run={run} busy={busy} onDone={() => {
            setState({ ...state, link: null });
            setDone(pending ? null : "ยกเลิกการเชื่อมแล้ว แถวเดิมในชีตยังอยู่ครบ");
          }} />
        )}
      </div>
    </div>
  );
}

function Step({ number, title, children }: { number: number; title: string; children?: ReactNode }) {
  return (
    <li className="flex gap-3">
      <span aria-hidden="true" className="grid size-6 shrink-0 place-items-center rounded-full bg-brand-soft text-sm font-semibold text-ink tabular-nums">
        {number}
      </span>
      <div className="min-w-0 flex-1 space-y-2">
        <p className="font-medium">{title}</p>
        {children}
      </div>
    </li>
  );
}

function CopyText({ label, value }: { label: string; value: string }) {
  const [message, setMessage] = useState("");
  const text = useRef<HTMLParagraphElement>(null);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setMessage("คัดลอกแล้ว");
    } catch {
      // Some WebViews refuse the clipboard: select the text so a long press can copy it.
      if (text.current) window.getSelection()?.selectAllChildren(text.current);
      setMessage("กรุณากดค้างที่ข้อความเพื่อคัดลอก");
    }
  };
  return (
    <div className="space-y-1">
      {/* With a large font the button goes below, and the address keeps the width. */}
      <div className="flex flex-wrap items-center gap-x-2 rounded-[10px] border border-line bg-inset py-1 ps-3 pe-1">
        <p ref={text} aria-label={label} className="min-w-0 flex-[1_1_8rem] text-sm select-all [overflow-wrap:anywhere]">{value}</p>
        <button type="button" onClick={() => void copy()} className={`${btnGhost} ms-auto shrink-0 px-3 text-sm`}>คัดลอก</button>
      </div>
      <p role="status" className="text-xs text-muted">{message}</p>
    </div>
  );
}

function StartSteps({ run, busy, fieldError, email }: StepProps & { email: string }) {
  // Step 1 sends the user to Google Sheets and back: the steps are still open then. The link is not
  // kept, it is copied on that trip.
  const [open, setOpen] = useKept("sheet-steps", false);
  const [url, setUrl] = useState("");
  const [empty, setEmpty] = useState<object | null>(null);
  const request = useRef<{ url: string; id: string } | null>(null);
  const id = useId();
  const form = useRef<HTMLFormElement>(null);
  useShowRefusal(form, empty ?? (fieldError?.field === "sheet_url" ? fieldError : null));

  if (!open) {
    return (
      <>
        <p className="mb-2 text-sm text-muted">บันทึกทุกการเปลี่ยนแปลงของรายการลงในชีตของคุณโดยอัตโนมัติ เริ่มตั้งแต่เวลาที่เชื่อม</p>
        <button type="button" onClick={() => setOpen(true)} className={`${btnSecondary} w-full`}>เริ่มเชื่อมชีต</button>
      </>
    );
  }
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const value = url.trim();
    setEmpty(value ? null : {});
    if (!value) return;
    if (request.current?.url !== value) request.current = { url: value, id: createRequestId() };
    void run("link", "POST", `${SHEET_PATH}/link`, { request_id: request.current.id, sheet_url: value },
      () => setOpen(false));
  };
  const hint = empty ? "กรุณาวางลิงก์ชีต" : fieldError?.field === "sheet_url" ? fieldError.message : null;
  return (
    <form ref={form} onSubmit={submit} noValidate className="space-y-4">
      <ol className="space-y-4">
        <Step number={1} title="แชร์ชีตให้ระบบ">
          <p className="text-sm text-muted">เปิดชีตใน Google Sheets กดแชร์ เพิ่มอีเมลนี้ และเลือกบทบาทผู้แก้ไข (Editor)</p>
          <CopyText label="อีเมลของระบบ" value={email} />
        </Step>
        <Step number={2} title="วางลิงก์ของชีต">
          <label htmlFor={id} className="sr-only">ลิงก์ของชีต</label>
          <input {...refusal(id, hint)} type="url" inputMode="url" autoComplete="off" value={url} maxLength={500} disabled={busy !== null}
            placeholder="https://docs.google.com/spreadsheets/d/…"
            onChange={(event) => setUrl(event.target.value)}
            className={`${inputBase}${hint ? " border-negative" : ""}`} />
          <FieldHint id={`${id}-hint`} message={hint} />
        </Step>
      </ol>
      <p className="rounded-xl bg-track p-3 text-sm text-ink-2">{SHARED_WARNING}</p>
      <div className="flex gap-3">
        <button type="button" disabled={busy !== null} onClick={() => setOpen(false)} className={`${btnSecondary} flex-1`}>ยกเลิก</button>
        <button type="submit" disabled={busy !== null} className={`${btnPrimary} flex-1`}>
          {busy === "link" ? "กำลังตรวจสอบชีต…" : "สร้างรหัส"}
        </button>
      </div>
    </form>
  );
}

function CodeSteps({ run, busy, link, onLinked }: StepProps & { link: SheetLink; onLinked: () => void }) {
  const challenge = link.challenge;
  if (!challenge) return null;
  return (
    <>
      <div className="rounded-xl bg-inset p-4 text-center">
        <p className="text-sm text-muted">รหัสของคุณ</p>
        {/* Spaced for reading; the server ignores spaces and letter case. Six letters on one line at
            any font size: the widest ones take about 6.6 times the font size. */}
        <div className="@container">
          <p aria-label={`รหัส ${challenge.code}`} className="my-1 ps-[0.2em] text-[min(1.875rem,14cqi)] leading-[1.6] font-bold tracking-[0.2em] whitespace-nowrap select-all">{challenge.code}</p>
        </div>
        <p className="text-sm text-muted">ใช้ได้ถึง {time.format(new Date(challenge.expires_at))} น.</p>
      </div>
      <ol className="space-y-4">
        <Step number={1} title={`เปิดแท็บ ${challenge.tab} ในชีต`}>
          <button type="button" onClick={() => openExternalUrl(link.sheet_url)} className={`${btnSecondary} w-full`}>เปิดชีต</button>
        </Step>
        <Step number={2} title="พิมพ์รหัสลงในเซลล์ A1" />
        <Step number={3} title="กลับมาที่หน้านี้แล้วกดตรวจสอบรหัส">
          <button type="button" disabled={busy !== null} className={`${btnPrimary} w-full`}
            onClick={() => void run("verify", "POST", `${SHEET_PATH}/verify`, { request_id: createRequestId() },
              (state) => { if (state?.link?.status === "active") onLinked(); })}>
            {busy === "verify" ? "กำลังตรวจสอบ…" : "ตรวจสอบรหัส"}
          </button>
        </Step>
      </ol>
    </>
  );
}

function Linked({ run, busy, fieldError, link, email, onDone }: StepProps & {
  link: SheetLink; email: string; onDone: (message: string) => void;
}) {
  const broken = link.status === "error";
  return (
    <>
      {broken ? (
        <div role="alert" className="space-y-3 rounded-xl bg-expense-soft p-4">
          <p className="font-medium text-negative">ระบบหยุดส่งรายการลงชีตชั่วคราว</p>
          <p className="text-sm text-ink-2">{link.error}</p>
          <CopyText label="อีเมลของระบบ" value={email} />
          <p className="text-sm text-ink-2">การบันทึกรายการยังใช้งานได้ตามปกติ ระบบจะส่งรายการที่ค้างอยู่ให้เมื่อกลับมาเชื่อมต่อได้</p>
          <button type="button" disabled={busy !== null} className={`${btnPrimary} w-full`}
            onClick={() => void run("resume", "POST", `${SHEET_PATH}/resume`, {}, () => onDone("ชีตกลับมาใช้งานได้แล้ว"))}>
            {busy === "resume" ? "กำลังตรวจสอบ…" : "ตรวจสอบอีกครั้ง"}
          </button>
        </div>
      ) : (
        <p className="text-sm text-muted">เชื่อมแล้ว ระบบส่งทุกการเปลี่ยนแปลงของรายการไปที่แท็บ “MooTun” ในชีตของคุณ</p>
      )}
      {link.queued > 0 && <p className="text-sm text-ink-2 tabular-nums">รอส่ง {link.queued.toLocaleString("th-TH")} รายการ</p>}
      <div>
        <SettingsRow label="เปิดชีต" kind="outside" onClick={() => openExternalUrl(link.sheet_url)} />
        {!broken && <ExportTab run={run} busy={busy} onDone={onDone} />}
      </div>
      <Nickname key={link.nickname ?? ""} run={run} busy={busy} fieldError={fieldError} saved={link.nickname} onDone={onDone} />
    </>
  );
}

function ExportTab({ run, busy, onDone }: Pick<StepProps, "run" | "busy"> & { onDone: (message: string) => void }) {
  // Kept only while the answer is unknown, so a retry cannot write the tab twice.
  const request = useRef<string | null>(null);
  const submit = () => {
    request.current ??= createRequestId();
    void run<SheetExport>("export", "POST", `${SHEET_PATH}/export`, { request_id: request.current }, (result) => {
      request.current = null;
      if (result) onDone(`ส่งออก ${result.rows.toLocaleString("th-TH")} รายการไปที่แท็บ “${result.tab}” เรียบร้อยแล้ว`);
    }, (reason) => {
      if (reason instanceof ApiError) request.current = null;
    });
  };
  return (
    <SettingsRow label={busy === "export" ? "กำลังส่งออก…" : "ส่งออกไปที่ชีต"} kind="upload" disabled={busy !== null} onClick={submit}
      help="สร้างแท็บใหม่และใส่รายการทั้งหมดที่มีอยู่ รวมถึงรายการก่อนเชื่อมชีต" />
  );
}

function Nickname({ run, busy, fieldError, saved, onDone }: StepProps & {
  saved: string | null; onDone: (message: string) => void;
}) {
  const [value, setValue] = useState(saved ?? "");
  const id = useId();
  const help = useId();
  const save = (nickname: string | null) => void run("nickname", "PATCH", SHEET_PATH, { nickname },
    () => onDone(nickname ? "บันทึกชื่อเล่นเรียบร้อยแล้ว" : "ปิดการแสดงชื่อเล่นแล้ว"));
  return (
    <form noValidate className="space-y-2 border-t border-line pt-4" onSubmit={(event) => {
      event.preventDefault();
      if (value.trim()) save(value.trim());
    }}>
      <label htmlFor={id} className="font-medium">ชื่อเล่นในชีต</label>
      <p id={help} className="text-sm text-muted">ใช้แยกว่าแถวใดเป็นของใครเมื่อใช้ชีตร่วมกัน หากไม่กรอก ระบบจะไม่ใส่ชื่อ</p>
      <div className="flex gap-2">
        <input id={id} value={value} maxLength={MAX_NICKNAME} autoComplete="off" disabled={busy !== null} aria-describedby={help}
          onChange={(event) => setValue(event.target.value)} className={`${inputBase} min-w-0 flex-1`} />
        <button type="submit" disabled={busy !== null || !value.trim() || value.trim() === saved} className={`${btnSecondary} shrink-0`}>บันทึก</button>
      </div>
      <FieldHint message={fieldError?.field === "nickname" ? fieldError.message : null} />
      {saved && (
        <button type="button" disabled={busy !== null} onClick={() => save(null)} className={`${btnGhost} -ms-4 text-sm`}>ไม่แสดงชื่อเล่น</button>
      )}
    </form>
  );
}

function Unlink({ pending, run, busy, onDone }: { pending: boolean; run: Run; busy: string | null; onDone: () => void }) {
  const [confirming, setConfirming] = useState(false);
  const remove = () => void run("unlink", "DELETE", SHEET_PATH, { confirm: true }, onDone);
  if (pending) {
    return (
      <button type="button" disabled={busy !== null} onClick={remove} className={`${btnGhost} w-full`}>
        {busy === "unlink" ? "กำลังยกเลิก…" : "ยกเลิกและเริ่มใหม่"}
      </button>
    );
  }
  return (
    <div className="border-t border-line pt-1">
      <SettingsRow label="ยกเลิกการเชื่อม" kind="below" expanded={confirming} disabled={busy !== null}
        onClick={() => setConfirming((current) => !current)} />
      {confirming && (
        <div role="alert" className="mt-1 space-y-3 rounded-xl border border-line bg-track p-4">
          <p className="text-sm text-ink-2">ระบบจะหยุดส่งรายการและลบรายการที่รอส่ง ส่วนแถวที่อยู่ในชีตแล้วจะไม่ถูกลบ</p>
          <div className="flex gap-3">
            <button type="button" disabled={busy !== null} onClick={() => setConfirming(false)} className={`${btnSecondary} flex-1`}>กลับ</button>
            <button type="button" disabled={busy !== null} onClick={remove} className={`${btnDanger} flex-1`}>
              {busy === "unlink" ? "กำลังยกเลิก…" : "ยืนยัน"}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
