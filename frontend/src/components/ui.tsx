import type { CSSProperties, KeyboardEvent, ReactNode } from "react";
import { transactionColors } from "../theme";

const BUTTON =
  "inline-flex min-h-11 items-center justify-center rounded-full px-4 text-center font-semibold transition-[scale,background-color,color] duration-100 active:scale-[0.98] disabled:opacity-60";
export const btnPrimary = `${BUTTON} bg-brand text-on-brand`;
export const btnSecondary = `${BUTTON} bg-brand-soft text-ink`;
export const btnGhost = `${BUTTON} text-brand hover:bg-brand-soft`;
export const btnDanger = `${BUTTON} border border-expense-ink bg-expense-soft text-expense-ink`;
export const btnDangerSolid = `${BUTTON} bg-expense-ink text-on-expense`;
export const inputBase =
  "min-h-11 w-full rounded-[10px] border border-control-line bg-inset px-3 text-base text-ink disabled:opacity-60";
export const notice = "rounded-xl px-3 py-2 text-sm";
export const noticeGood = `${notice} bg-income-soft font-medium text-income-ink`;

export const transactionOptions = [
  { value: "expense", label: "รายจ่าย", tone: "expense" },
  { value: "income", label: "รายรับ", tone: "income" },
] as const;

export const transactionEntryOptions = [
  ...transactionOptions, { value: "transfer", label: "โอน", tone: "transfer" },
] as const;

// busy: the card's values are being read, for the first time or again. It is only said to screen
// readers; what is on screen stays as it is.
export function Card({ children, className = "", style, busy }: {
  children: ReactNode;
  className?: string;
  style?: CSSProperties;
  busy?: boolean;
}) {
  return (
    <section
      style={style}
      aria-busy={busy || undefined}
      className={`rounded-2xl border border-line bg-card p-gutter shadow-card ${className}`}
    >
      {children}
    </section>
  );
}

export function CardTitle({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="mb-4 flex flex-wrap items-center justify-between gap-x-3">
      <h2 className="text-lg font-semibold">{children}</h2>
      {/* The action keeps a 44px touch target but adds no height to the title row. */}
      {action && <div className="-my-2 ms-auto">{action}</div>}
    </div>
  );
}

// The ARIA radio pattern: the group is one tab stop, and the arrow keys move to the next
// choice and pick it. The radios are the group's direct children.
export function radioArrows(event: KeyboardEvent<HTMLElement>, index: number, count: number,
  pick: (index: number) => void) {
  const forward = event.key === "ArrowRight" || event.key === "ArrowDown";
  if (!forward && event.key !== "ArrowLeft" && event.key !== "ArrowUp") return;
  if (event.altKey || event.ctrlKey || event.metaKey) return;
  event.preventDefault();
  const next = (index + (forward ? 1 : -1) + count) % count;
  (event.currentTarget.parentElement?.children[next] as HTMLElement | undefined)?.focus();
  pick(next);
}

export function Segmented<T extends string>({ label, value, options, onChange, className = "" }: {
  label: string;
  value: T;
  options: readonly { value: T; label: string; tone?: keyof typeof transactionColors }[];
  onChange: (value: T) => void;
  className?: string;
}) {
  const stop = Math.max(0, options.findIndex((option) => option.value === value));
  return (
    <div role="radiogroup" aria-label={label} className={`flex min-w-0 flex-wrap rounded-[1.625rem] bg-track p-1 ${className}`}>
      {options.map((option, index) => {
        const selected = value === option.value;
        const tone = option.tone ? transactionColors[option.tone] : null;
        const colors = tone
          ? `${tone.text}${selected ? ` ${tone.soft} border border-current` : ""}`
          : selected ? "bg-ink text-card" : "text-ink-2";
        // Labels stay whole on one line; with a large font the choices go on a second one instead.
        return (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={selected}
            tabIndex={index === stop ? 0 : -1}
            onClick={() => onChange(option.value)}
            onKeyDown={(event) => radioArrows(event, index, options.length, (next) => onChange(options[next].value))}
            className={`min-h-11 flex-1 whitespace-nowrap rounded-full px-2 text-sm font-semibold transition-colors duration-150 ${colors}`}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}

// Placeholders hold the place of what is loading, so that nothing moves when it arrives. Their
// heights are in rem, or come from the line of text around them, to fit a larger root font too.
export function Skeleton({ className = "" }: { className?: string }) {
  return <div aria-hidden="true" className={`animate-pulse rounded-lg bg-track ${className}`} />;
}

/** Stands where a value will be, inside that value's own line of text. */
export function SkeletonText({ className }: { className: string }) {
  return <span aria-hidden="true" className={`inline-block h-[0.8em] max-w-full animate-pulse rounded-md bg-track ${className}`} />;
}

/** The rows of a list, each as tall as a real one (`height`). One pulse for all of them. */
export function SkeletonRows({ rows, height, icon = false, className = "" }: {
  rows: number;
  height: string;
  icon?: boolean;
  className?: string;
}) {
  return (
    <div aria-hidden="true" className={`animate-pulse ${className}`}>
      {Array.from({ length: rows }, (_, index) => (
        <div key={index} className={`box-content flex items-center gap-2.5 ${height}`}>
          {icon && <span className="size-icon shrink-0 rounded-xl bg-track" />}
          <span className="h-4 w-2/5 rounded-md bg-track" />
          <span className="ms-auto h-4 w-1/5 rounded-md bg-track" />
        </div>
      ))}
    </div>
  );
}

export function InlineError({ onRetry, message }: { onRetry?: () => void; message?: string }) {
  return (
    <div role="alert" className="flex flex-wrap items-center justify-between gap-x-3 rounded-xl bg-expense-soft p-3 text-sm text-ink">
      <span className="flex-[1_1_8rem]">{message ?? "ข้อมูลไม่พร้อมใช้งานชั่วคราว กรุณาลองอีกครั้ง"}</span>
      {onRetry && (
        <button type="button" onClick={onRetry} className="min-h-11 shrink-0 rounded-lg px-3 font-medium text-negative">
          ลองอีกครั้ง
        </button>
      )}
    </div>
  );
}

export function Empty({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="py-6 text-center">
      <p className="font-medium">{title}</p>
      {hint && <p className="mt-1 text-sm text-muted">{hint}</p>}
    </div>
  );
}
