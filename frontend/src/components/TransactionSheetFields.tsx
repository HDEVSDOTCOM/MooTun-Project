import { useEffect, useId, useRef, type ReactNode } from "react";
import type { TransactionItem } from "../api";
import { calendarDate } from "../money";

export type Kind = TransactionItem["transaction_type"];

export const KINDS: { value: Kind; label: string }[] = [
  { value: "expense", label: "รายจ่าย" },
  { value: "income", label: "รายรับ" },
];

export const FALLBACK_FIELD_HINT = "ข้อมูลในช่องนี้ไม่ถูกต้อง กรุณาตรวจสอบอีกครั้ง";
export const CONFLICT_HINT = "มีคำสั่งอื่นทำงานพร้อมกัน กรุณาลองอีกครั้ง";

export function bangkokToday(now = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Bangkok" }).format(now);
}

const FOCUSABLE = "button:not([disabled]), input:not([disabled]), select:not([disabled])";

interface DialogProps {
  title: string;
  onClose: () => void;
  onUnmount?: () => void;
  children: ReactNode;
}

export function BottomSheetDialog({ title, onClose, onUnmount, children }: DialogProps) {
  const titleId = useId();
  const titleRef = useRef<HTMLHeadingElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const onCloseRef = useRef(onClose);
  const onUnmountRef = useRef(onUnmount);
  onCloseRef.current = onClose;
  onUnmountRef.current = onUnmount;

  useEffect(() => {
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    titleRef.current?.focus();
    const { overflow } = document.body.style;
    document.body.style.overflow = "hidden";
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onCloseRef.current();
      if (event.key !== "Tab" || !dialogRef.current) return;
      // Keep Tab inside the sheet: the page behind it is inert while it is open.
      const nodes = Array.from(dialogRef.current.querySelectorAll<HTMLElement>(FOCUSABLE));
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
  }, []);

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center">
      <div aria-hidden="true" onClick={onClose} className="sheet-backdrop absolute inset-0 bg-ink/40" />
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="sheet relative max-h-[92dvh] w-full max-w-xl overflow-y-auto rounded-t-3xl bg-card px-4 pt-2 pb-[max(1.25rem,env(safe-area-inset-bottom))] shadow-[0_-8px_32px_-12px_rgba(120,40,80,.35)]"
      >
        <div aria-hidden="true" className="mx-auto mb-2 h-1 w-10 rounded-full bg-line" />
        <div className="mb-4 flex items-center justify-between gap-3">
          <h2 id={titleId} ref={titleRef} tabIndex={-1} className="font-display text-lg font-semibold outline-none">
            {title}
          </h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="ปิด"
            className="grid size-11 place-items-center rounded-full text-muted"
          >
            <svg
              viewBox="0 0 24 24"
              width="20"
              height="20"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              aria-hidden="true"
            >
              <path d="M6 6l12 12M18 6L6 18" />
            </svg>
          </button>
        </div>
        {children}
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
  description: string;
  date: string;
  fieldError: FieldError | null;
  onKindChange: (next: Kind) => void;
  onAmountChange: (next: string) => void;
  onCategoryChange: (next: string) => void;
  onDescriptionChange: (next: string) => void;
  onDateChange: (next: string) => void;
}

export function TransactionFormFields({
  kind,
  amount,
  category,
  categories,
  description,
  date,
  fieldError,
  onKindChange,
  onAmountChange,
  onCategoryChange,
  onDescriptionChange,
  onDateChange,
}: FieldsProps) {
  const ids = { amount: useId(), category: useId(), description: useId(), date: useId() };
  const income = kind === "income";
  const input = "min-h-11 w-full rounded-2xl border border-line bg-canvas px-3 text-base text-ink";
  const invalid = (name: string) => (fieldError?.field === name ? " border-expense" : "");
  const messageFor = (name: string) => (fieldError?.field === name ? fieldError.message : null);

  return (
    <>
      <div role="radiogroup" aria-label="ประเภท" className="grid grid-cols-2 gap-1 rounded-full bg-canvas p-1">
        {KINDS.map((option) => {
          const active = kind === option.value;
          const tone = option.value === "income" ? "bg-income" : "bg-brand";
          return (
            <button
              key={option.value}
              type="button"
              role="radio"
              aria-checked={active}
              onClick={() => onKindChange(option.value)}
              className={`min-h-11 rounded-full text-sm font-medium transition-colors duration-200 ${active ? `${tone} text-white` : "text-muted"}`}
            >
              {option.label}
            </button>
          );
        })}
      </div>
      <FieldHint message={messageFor("transaction_type")} />

      <div>
        <label htmlFor={ids.amount} className="text-sm text-muted">จำนวนเงิน</label>
        <div
          className={`mt-1 flex items-baseline gap-2 border-b-2 pb-1 transition-colors duration-200 ${
            fieldError?.field === "amount_baht" ? "border-expense" : income ? "border-income" : "border-brand"
          }`}
        >
          <span aria-hidden="true" className={`font-display text-2xl ${income ? "text-income" : "text-brand"}`}>฿</span>
          <input
            id={ids.amount}
            inputMode="decimal"
            autoComplete="off"
            value={amount}
            onChange={(event) => onAmountChange(event.target.value)}
            aria-invalid={fieldError?.field === "amount_baht"}
            className={`min-h-12 w-full bg-transparent font-display text-4xl font-semibold tabular-nums outline-none ${
              income ? "text-income" : "text-ink"
            }`}
          />
        </div>
        <FieldHint message={messageFor("amount_baht")} />
      </div>

      <div>
        <label htmlFor={ids.category} className="text-sm text-muted">หมวด</label>
        <select
          id={ids.category}
          value={category}
          onChange={(event) => onCategoryChange(event.target.value)}
          aria-invalid={fieldError?.field === "category"}
          className={`mt-1 ${input}${invalid("category")}`}
        >
          {categories.map((name) => (
            <option key={name} value={name}>{name}</option>
          ))}
        </select>
        <FieldHint message={messageFor("category")} />
      </div>

      <div>
        <label htmlFor={ids.description} className="text-sm text-muted">รายละเอียด</label>
        <input
          id={ids.description}
          value={description}
          maxLength={500}
          placeholder="ไม่ใส่ก็ได้"
          onChange={(event) => onDescriptionChange(event.target.value)}
          aria-invalid={fieldError?.field === "description"}
          className={`mt-1 ${input}${invalid("description")}`}
        />
        <FieldHint message={messageFor("description")} />
      </div>

      <div>
        <label htmlFor={ids.date} className="text-sm text-muted">วันที่</label>
        {/* iOS draws a native date input in the phone's language and lets it overflow; show
            the Thai date instead and lay the transparent native input over it for the picker. */}
        <div className={`relative mt-1 flex items-center focus-within:ring-2 focus-within:ring-brand/40 ${input}${invalid("occurred_on")}`}>
          <span aria-hidden="true">{calendarDate(date)}</span>
          <input
            id={ids.date}
            type="date"
            value={date}
            min="2000-01-01"
            max={bangkokToday()}
            required
            onChange={(event) => { if (event.target.value) onDateChange(event.target.value); }}
            onClick={(event) => {
              // The input is invisible, so open the picker wherever it is tapped.
              try { event.currentTarget.showPicker(); } catch { /* not supported: native focus */ }
            }}
            aria-invalid={fieldError?.field === "occurred_on"}
            className="absolute inset-0 block h-full w-full min-w-0 appearance-none opacity-0"
          />
        </div>
        <FieldHint message={messageFor("occurred_on")} />
      </div>
    </>
  );
}

export function FieldHint({ message }: { message: string | null }) {
  return message ? <p role="alert" className="mt-1 text-sm text-expense">{message}</p> : null;
}

export function SheetDone({ title, note }: { title: string; note?: string }) {
  return (
    <div role="status" className="space-y-2 py-10 text-center">
      <p className="flex items-center justify-center gap-2 font-display text-lg font-medium text-income">
        <svg
          viewBox="0 0 24 24"
          width="24"
          height="24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2.4"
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
