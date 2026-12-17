import { createContext, useContext, useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { MAIN_ACCOUNT_NAME, type useAccounts } from "../accounts";
import type { TransactionItem } from "../api";
import { findCategoryLook, type CategoryLookup } from "../category_lookup";
import { CategoryIcon } from "./CategoryIcon";
import { calendarDate } from "../money";
import { useSession } from "../session";
import { endSheetExit, playSheetExit } from "../sheet_exit";
import { transactionColors } from "../theme";
import { btnDanger, btnPrimary, inputBase, Segmented, transactionEntryOptions } from "./ui";

export type Kind = TransactionItem["transaction_type"];

export const FALLBACK_FIELD_HINT = "ข้อมูลในช่องนี้ไม่ถูกต้อง กรุณาตรวจสอบอีกครั้ง";
export const CONFLICT_HINT = "มีคำสั่งอื่นทำงานพร้อมกัน กรุณาลองอีกครั้ง";
export const MAX_TRANSACTION_DESCRIPTION = 500;
export const EARLIEST_TRANSACTION_DATE = "2000-01-01";
const TIME_HINT = "เวลาไม่ถูกต้อง ใช้รูปแบบ 24 ชั่วโมง HH:MM เช่น 14:30";

export function validateTime(value: string, form: HTMLFormElement): FieldError | null {
  const input = form.elements.namedItem("occurred_time");
  // Native time pickers can expose an empty value for a partially entered, invalid time.
  const badInput = input instanceof HTMLInputElement && input.validity.badInput;
  return badInput || (value !== "" && !isTransactionTime(value)) ? { field: "occurred_time", message: TIME_HINT } : null;
}

export function isTransactionTime(value: unknown): value is string {
  return typeof value === "string" && value.length === 5 && /^(?:[01][0-9]|2[0-3]):[0-5][0-9]$/.test(value);
}

export function bangkokToday(now = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Bangkok" }).format(now);
}

// The calendar day before a "YYYY-MM-DD" date, counted in UTC so no time zone can shift it.
export function dayBefore(date: string): string {
  const [year, month, day] = date.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day - 1)).toISOString().slice(0, 10);
}

// Everything both sheets let the user fill in.
export interface SheetValues {
  kind: Kind;
  amount: string;
  category: string;
  description: string;
  date: string;
  time: string;
  source: number | null;
  destination: number | null | undefined;
}

export function sameValues(a: SheetValues, b: SheetValues): boolean {
  return (Object.keys(a) as (keyof SheetValues)[]).every((key) => a[key] === b[key]
    // A destination picked before switching away from a transfer is not part of the entry.
    || (key === "destination" && a.kind !== "transfer" && b.kind !== "transfer"));
}

const API_FIELDS: Partial<Record<keyof SheetValues, string>> = {
  amount: "amount_baht", category: "category", description: "description", date: "occurred_on", time: "occurred_time",
};

// Changing a field drops its own error; changing the type or an account drops any.
export function errorAfter(error: FieldError | null, change: Partial<SheetValues>): FieldError | null {
  const keys = Object.keys(change) as (keyof SheetValues)[];
  return error && keys.every((key) => API_FIELDS[key] && API_FIELDS[key] !== error.field) ? error : null;
}

// The value and handler props of TransactionFormFields for one values object. The type has its
// own handler in each sheet, which picks the category that goes with it.
export function fieldProps(values: SheetValues, onChange: (change: Partial<SheetValues>) => void) {
  return {
    ...values,
    onSourceChange: (source: number | null) => onChange({ source }),
    onDestinationChange: (destination: number | null | undefined) => onChange({ destination }),
    onAmountChange: (amount: string) => onChange({ amount }),
    onCategoryChange: (category: string) => onChange({ category }),
    onDescriptionChange: (description: string) => onChange({ description }),
    onDateChange: (date: string) => onChange({ date }),
    onTimeChange: (time: string) => onChange({ time }),
  };
}

// How long a sheet says that the entry was saved before it closes by itself.
export const SAVED_HOLD_MS = 500;

const FOCUSABLE = "button:not([disabled]), input:not([disabled]), select:not([disabled])";

interface DialogProps {
  title: string;
  onClose: () => void;
  onUnmount?: () => void;
  // Something typed here would be lost: ask before closing.
  unsaved?: boolean;
  // Set when the whole Mini App is closing with the sheet: it then goes without its exit.
  withApp?: RefObject<boolean>;
  children: ReactNode;
}

// Runs what would lose the typed values at once, or after the question when there are any.
const LeaveContext = createContext<(leave: () => void) => void>((leave) => leave());

/** For a button inside the sheet that gives up its form: back to a list, for one. */
export function useSheetLeave(): (leave: () => void) => void {
  return useContext(LeaveContext);
}

export function BottomSheetDialog({ title, onClose, onUnmount, unsaved = false, withApp, children }: DialogProps) {
  const titleId = useId();
  const questionId = useId();
  const titleRef = useRef<HTMLHeadingElement>(null);
  const sheetRef = useRef<HTMLDivElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const questionRef = useRef<HTMLDivElement>(null);
  const keepRef = useRef<HTMLButtonElement>(null);
  const lastFocus = useRef<HTMLElement | null>(null);
  // What to do once the typed values may go. Null while nothing is asked.
  const [asked, setAsked] = useState<{ leave: () => void } | null>(null);
  const asking = asked !== null && unsaved;
  const requestLeave = (leave: () => void) => (unsaved ? setAsked({ leave }) : leave());
  const requestClose = () => requestLeave(onClose);
  const discard = () => {
    setAsked(null);
    asked?.leave();
  };
  const onEscapeRef = useRef(requestClose);
  const onUnmountRef = useRef(onUnmount);
  onEscapeRef.current = asking ? () => setAsked(null) : requestClose;
  onUnmountRef.current = onUnmount;
  // Read during the first render: by the time effects run, a field inside may have taken focus.
  const [opener] = useState(() => (document.activeElement instanceof HTMLElement ? document.activeElement : null));

  const { signal } = useSession();
  const session = useRef(signal);
  session.current = signal;
  const lastTap = useRef(-Infinity);
  useLayoutEffect(() => {
    endSheetExit();
    const sheet = sheetRef.current;
    return () => {
      if (sheet && !withApp?.current) playSheetExit(sheet, lastTap.current, session.current);
    };
  }, [withApp]);

  useEffect(() => {
    // The title takes focus unless a field already did (the add form focuses its amount).
    if (!dialogRef.current?.contains(document.activeElement)) titleRef.current?.focus();
    const { overflow } = document.body.style;
    document.body.style.overflow = "hidden";
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onEscapeRef.current();
      const area = questionRef.current ?? dialogRef.current;
      if (event.key !== "Tab" || !area) return;
      // Keep Tab inside the sheet: the page behind it is inert while it is open.
      const nodes = Array.from(area.querySelectorAll<HTMLElement>(FOCUSABLE));
      if (nodes.length === 0) return;
      const first = nodes[0];
      const last = nodes[nodes.length - 1];
      // The heading takes focus on open but is not a control, so it counts as "outside" too.
      const active = document.activeElement;
      const onControl = nodes.some((node) => node === active);
      if (event.shiftKey && (active === first || !onControl)) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (active === last || !onControl)) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = overflow;
      window.removeEventListener("keydown", onKey);
      onUnmountRef.current?.();
      opener?.focus();
    };
  }, [opener]);

  useEffect(() => {
    if (!asking) return;
    // Away from the field, so the phone's keyboard makes room for the question.
    keepRef.current?.focus();
    return () => (lastFocus.current ?? titleRef.current)?.focus();
  }, [asking]);

  return (
    <div ref={sheetRef} onClickCapture={() => { lastTap.current = performance.now(); }}
      className="fixed inset-0 z-50 flex items-end justify-center">
      {/* Taps beside the question do nothing: a double tap must not answer it. */}
      <div aria-hidden="true" onClick={asking ? undefined : requestClose} className="sheet-backdrop absolute inset-0 bg-scrim" />
      <div className="sheet relative w-full max-w-xl">
        <div
          ref={dialogRef}
          role="dialog"
          aria-modal="true"
          aria-labelledby={titleId}
          inert={asking}
          onFocus={(event) => { lastFocus.current = event.target; }}
          className="max-h-[92dvh] overflow-y-auto overscroll-contain rounded-t-2xl bg-card px-gutter pt-5 pb-[max(1.25rem,env(safe-area-inset-bottom))] shadow-sheet"
        >
          <div className="mb-4 flex items-center justify-between gap-3">
            <h2 id={titleId} ref={titleRef} tabIndex={-1} className="text-lg font-medium outline-none!">
              {title}
            </h2>
            <button
              type="button"
              onClick={requestClose}
              aria-label="ปิด"
              className="grid size-11 place-items-center rounded-[10px] text-muted transition-colors duration-150 hover:text-ink"
            >
              <svg
                viewBox="0 0 24 24"
                width="20"
                height="20"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.5"
                strokeLinecap="round"
                aria-hidden="true"
              >
                <path d="M6 6l12 12M18 6L6 18" />
              </svg>
            </button>
          </div>
          <LeaveContext.Provider value={requestLeave}>{children}</LeaveContext.Provider>
        </div>
        {asking && (
          <div className="sheet-backdrop absolute inset-0 flex flex-col justify-end rounded-t-2xl bg-scrim">
            <div
              ref={questionRef}
              role="alertdialog"
              aria-modal="true"
              aria-labelledby={questionId}
              className="rounded-t-2xl bg-card px-gutter pt-5 pb-[max(1.25rem,env(safe-area-inset-bottom))] shadow-sheet"
            >
              <p id={questionId} className="font-medium">ละทิ้งข้อมูลที่กรอกไว้หรือไม่</p>
              <div className="mt-4 flex flex-wrap gap-3">
                <button ref={keepRef} type="button" onClick={() => setAsked(null)} className={`${btnPrimary} flex-1`}>กรอกต่อ</button>
                <button type="button" onClick={discard} className={`${btnDanger} flex-1`}>ละทิ้ง</button>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export interface FieldError {
  field: string;
  message: string;
}

interface FieldsProps {
  kind: Kind;
  amount: string;
  category: string;
  categories: string[];
  // Icons and colours of the user's own categories, from the same categories read.
  lookup?: CategoryLookup;
  description: string;
  date: string;
  time: string;
  fieldError: FieldError | null;
  accounts: ReturnType<typeof useAccounts>;
  source: number | null;
  destination: number | null | undefined;
  originalSource?: number | null;
  originalDestination?: number | null;
  onSourceChange: (next: number | null) => void;
  onDestinationChange: (next: number | null | undefined) => void;
  // Add starts on the amount so the keyboard can open at once; edit keeps focus on the title.
  autoFocusAmount?: boolean;
  onKindChange: (next: Kind) => void;
  onAmountChange: (next: string) => void;
  onCategoryChange: (next: string) => void;
  onDescriptionChange: (next: string) => void;
  onDateChange: (next: string) => void;
  onTimeChange: (next: string) => void;
}

export function TransactionFormFields({
  kind,
  amount,
  category,
  categories,
  lookup,
  description,
  date,
  time,
  fieldError,
  accounts,
  source,
  destination,
  originalSource,
  originalDestination,
  onSourceChange,
  onDestinationChange,
  autoFocusAmount = false,
  onKindChange,
  onAmountChange,
  onCategoryChange,
  onDescriptionChange,
  onDateChange,
  onTimeChange,
}: FieldsProps) {
  const ids = { amount: useId(), category: useId(), description: useId(), date: useId(), time: useId() };
  const amountColor = transactionColors[kind].text;
  const input = inputBase;
  const invalid = (name: string) => (fieldError?.field === name ? " border-negative" : "");
  const messageFor = (name: string) => (fieldError?.field === name ? fieldError.message : null);
  const props = (key: keyof typeof ids, name: string) => refusal(ids[key], messageFor(name));
  const today = bangkokToday();
  const quickDays: [string, string][] = [["วันนี้", today], ["เมื่อวาน", dayBefore(today)]];

  return (
    <>
      <Segmented label="ประเภท" value={kind} onChange={onKindChange} options={transactionEntryOptions} />
      <FieldHint message={messageFor("transaction_type")} />

      <div>
        <label htmlFor={ids.amount} className={`text-sm ${amountColor}`}>จำนวนเงิน</label>
        <div
          className={`mt-1 flex items-baseline gap-2 border-b-2 pb-1 transition-colors duration-150 ${
            fieldError?.field === "amount_baht" ? "border-negative" : "border-line focus-within:border-brand"
          }`}
        >
          <span aria-hidden="true" className={`text-2xl ${amountColor}`}>฿</span>
          <input
            {...props("amount", "amount_baht")}
            inputMode="decimal"
            autoComplete="off"
            autoFocus={autoFocusAmount}
            placeholder="0"
            value={amount}
            onChange={(event) => onAmountChange(event.target.value)}
            className={`min-h-12 w-full bg-transparent text-4xl font-medium tabular-nums outline-none! ${amountColor}`}
          />
        </div>
        <FieldHint id={`${ids.amount}-hint`} message={messageFor("amount_baht")} />
      </div>

      {kind !== "transfer" && <div>
        <label htmlFor={ids.category} className="text-sm text-muted">หมวด</label>
        {/* The list holds the defaults first, then the user's own categories; the chosen
            one shows its icon and colour beside the picker. */}
        <div className="mt-1 flex items-center gap-2.5">
          <CategoryIcon category={category} type={kind} look={lookup ? findCategoryLook(lookup, category, kind) : undefined} />
          <select
            {...props("category", "category")}
            value={category}
            onChange={(event) => onCategoryChange(event.target.value)}
            className={`min-w-0 flex-1 ${input}${invalid("category")}`}
          >
            {categories.map((name) => (
              <option key={name} value={name}>{name}</option>
            ))}
          </select>
        </div>
        <FieldHint id={`${ids.category}-hint`} message={messageFor("category")} />
      </div>}

      <div className={kind === "transfer" ? "grid grid-cols-[repeat(auto-fit,minmax(min(100%,7.5rem),1fr))] gap-2" : ""}>
        <AccountSelect label={kind === "transfer" ? "บัญชีต้นทาง" : "บัญชี"} value={source}
          accounts={accounts} original={originalSource} message={messageFor("account_id")}
          onChange={(next) => onSourceChange(next ?? null)} />
        {kind === "transfer" && <AccountSelect label="บัญชีปลายทาง" value={destination}
          accounts={accounts} original={originalDestination} optionalChoice
          message={messageFor("to_account_id")} onChange={onDestinationChange} />}
      </div>
      {accounts.error && <button type="button" onClick={accounts.retry} className="min-h-11 text-sm text-brand">
        โหลดบัญชีอีกครั้ง
      </button>}

      <div>
        <label htmlFor={ids.description} className="text-sm text-muted">รายละเอียด</label>
        <input
          {...props("description", "description")}
          value={description}
          maxLength={MAX_TRANSACTION_DESCRIPTION}
          placeholder="ไม่บังคับ"
          onChange={(event) => onDescriptionChange(event.target.value)}
          className={`mt-1 placeholder:text-muted ${input}${invalid("description")}`}
        />
        <FieldHint id={`${ids.description}-hint`} message={messageFor("description")} />
      </div>

      <div>
        <div className="flex flex-wrap items-center justify-between gap-x-2">
          <label htmlFor={ids.date} className="text-sm text-muted">วันที่</label>
          {/* Shortcuts for the two days people record most. They keep a 44px target without
              adding height to the label row. */}
          <div className="-my-2 flex">
            {quickDays.map(([label, value]) => (
              <button
                key={label}
                type="button"
                aria-pressed={date === value}
                onClick={() => onDateChange(value)}
                className="group grid min-h-11 place-items-center px-1"
              >
                <span className="rounded-full border border-line px-3 py-0.5 text-sm font-medium text-ink-2 transition-colors duration-150 group-aria-pressed:border-brand group-aria-pressed:bg-brand-soft group-aria-pressed:text-ink">
                  {label}
                </span>
              </button>
            ))}
          </div>
        </div>
        {/* iOS draws a native date input in the phone's language and lets it overflow; show
            the Thai date instead and lay the transparent native input over it for the picker. */}
        <div className={`relative mt-1 flex items-center focus-within:ring-2 focus-within:ring-brand/40 ${input}${invalid("occurred_on")}`}>
          <span aria-hidden="true">{calendarDate(date)}</span>
          <input
            {...props("date", "occurred_on")}
            type="date"
            value={date}
            min={EARLIEST_TRANSACTION_DATE}
            max={bangkokToday()}
            required
            onChange={(event) => { if (event.target.value) onDateChange(event.target.value); }}
            onClick={(event) => {
              // The input is invisible, so open the picker wherever it is tapped.
              try { event.currentTarget.showPicker(); } catch { /* not supported: native focus */ }
            }}
            className="absolute inset-0 block h-full w-full min-w-0 appearance-none opacity-0"
          />
        </div>
        <FieldHint id={`${ids.date}-hint`} message={messageFor("occurred_on")} />
      </div>

      <div>
        <label htmlFor={ids.time} className="text-sm text-muted">เวลา (ไม่บังคับ)</label>
        <input
          {...props("time", "occurred_time")}
          name="occurred_time"
          type="time"
          step={60}
          value={time}
          onChange={(event) => onTimeChange(event.target.value)}
          className={`mt-1 min-w-0 ${input}${invalid("occurred_time")}`}
        />
        <FieldHint id={`${ids.time}-hint`} message={messageFor("occurred_time")} />
      </div>
    </>
  );
}

function AccountSelect({ label, value, accounts, original, message, onChange, optionalChoice }: {
  label: string;
  value: number | null | undefined;
  accounts: ReturnType<typeof useAccounts>;
  original?: number | null;
  message: string | null;
  onChange: (next: number | null | undefined) => void;
  optionalChoice?: boolean;
}) {
  const id = useId();
  const items = accounts.data?.items ?? [];
  const main = items.find((row) => row.is_main);
  const options = items.filter((row) => !row.is_main && (!row.archived || row.id === original));
  // Main keeps the spelling the row came with (null or its id), so going back to it is no change.
  const mainId = original !== undefined && original === main?.id ? original : null;
  const selected = value === undefined ? "" : value === null || value === main?.id ? "main" : String(value);
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="text-sm text-muted">{label}</label>
      <select {...refusal(id, message)} className={`mt-1 min-w-0 ${inputBase}`}
        disabled={accounts.loading} value={selected}
        onChange={(event) => onChange(event.target.value === "main" ? mainId
          : event.target.value ? Number(event.target.value) : undefined)}>
        {optionalChoice && <option value="">เลือกบัญชี</option>}
        <option value="main">{MAIN_ACCOUNT_NAME}</option>
        {selected && selected !== "main" && !options.some((row) => String(row.id) === selected)
          && <option value={selected}>บัญชีเดิม</option>}
        {options.map((row) => <option key={row.id} value={String(row.id)}>
          {row.name}{row.archived ? " (เก็บถาวร)" : ""}
        </option>)}
      </select>
      <FieldHint id={`${id}-hint`} message={message} />
    </div>
  );
}

/** What a field says about its own refusal; its FieldHint takes `${id}-hint`. */
export function refusal(id: string, message: string | null) {
  return { id, "aria-invalid": message !== null, "aria-describedby": message !== null ? `${id}-hint` : undefined };
}

// A refused form is taken to the field to correct: with a long sheet the message is otherwise above
// the screen, and the button seems to do nothing. What is already in view does not move.
export function useShowRefusal(form: RefObject<HTMLElement | null>, error: object | null): void {
  useEffect(() => {
    if (!error) return;
    // A choice without an input of its own has only its message.
    const field = form.current?.querySelector<HTMLElement>('[aria-invalid="true"]');
    if (!field) form.current?.querySelector('[role="alert"]')?.scrollIntoView?.({ block: "nearest" });
    const hint = field?.getAttribute("aria-describedby");
    field?.focus({ preventScroll: true });
    const label = (field as HTMLInputElement | null | undefined)?.labels?.[0];
    for (const part of [hint && document.getElementById(hint), field, label]) {
      if (part) part.scrollIntoView?.({ block: "nearest" });
    }
  }, [form, error]);
}

export function FieldHint({ id, message }: { id?: string; message: string | null }) {
  return message ? <p id={id} role="alert" className="mt-1 text-sm text-negative">{message}</p> : null;
}

export function SheetDone({ title, note }: { title: string; note?: string }) {
  return (
    <div role="status" className="space-y-2 py-10 text-center">
      <p className="flex items-center justify-center gap-2 text-lg font-medium text-income-ink">
        <svg
          viewBox="0 0 24 24"
          width="24"
          height="24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden="true"
        >
          <path d="M5 12.5l4.5 4.5L19 7.5" />
        </svg>
        {title}
      </p>
      {note && <p className="text-sm text-muted">{note}</p>}
    </div>
  );
}
