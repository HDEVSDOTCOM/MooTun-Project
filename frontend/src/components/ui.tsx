import type { CSSProperties, ReactNode } from "react";

// Controls share one radius (10) and one press: a tiny scale down, no glow.
const BUTTON =
  "inline-flex min-h-11 items-center justify-center rounded-[10px] px-4 font-medium transition-[transform,background-color,color] duration-150 active:scale-[0.98] disabled:opacity-60";
export const btnPrimary = `${BUTTON} bg-brand text-on-brand`;
export const btnSecondary = `${BUTTON} border border-control-line bg-card text-ink`;
export const btnDanger = `${BUTTON} border border-expense-ink bg-card text-expense-ink`;
export const btnDangerSolid = `${BUTTON} bg-expense-ink text-on-expense`;
export const inputBase =
  "min-h-11 w-full rounded-[10px] border border-control-line bg-inset px-3 text-base text-ink disabled:opacity-60";
export const notice = "rounded-xl px-3 py-2 text-sm";
export const noticeGood = `${notice} bg-income-soft font-medium text-income-ink`;

export function Card({ children, className = "", style }: { children: ReactNode; className?: string; style?: CSSProperties }) {
  return (
    <section
      style={style}
      className={`rounded-2xl border border-line bg-card p-5 shadow-card ${className}`}
    >
      {children}
    </section>
  );
}

export function CardTitle({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="mb-4 flex items-center justify-between gap-3">
      <h2 className="text-lg font-medium">{children}</h2>
      {/* The action keeps a 44px touch target but adds no height to the title row. */}
      {action && <div className="-my-2">{action}</div>}
    </div>
  );
}

// One selected option on a neutral track. Outer radius 12 minus 4px padding = inner 8.
export function Segmented<T extends string>({ label, value, options, onChange, className = "" }: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (value: T) => void;
  className?: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className={`flex min-w-0 rounded-xl bg-track p-1 ${className}`}>
      {options.map((option) => (
        // Labels stay whole on one line: body's overflow-wrap would otherwise split a Thai word.
        // Unselected text is ink-2, not muted: muted on the track is only 4.3:1.
        <button
          key={option.value}
          type="button"
          role="radio"
          aria-checked={value === option.value}
          onClick={() => onChange(option.value)}
          className={`min-h-11 flex-1 whitespace-nowrap rounded-lg px-2 text-sm font-medium transition-colors duration-150 ${
            value === option.value ? "bg-card text-ink shadow-card" : "text-ink-2"
          }`}
        >
          {option.label}
        </button>
      ))}
    </div>
  );
}

export function Skeleton({ className = "" }: { className?: string }) {
  return <div aria-hidden="true" className={`animate-pulse rounded-lg bg-track ${className}`} />;
}

export function InlineError({ onRetry, message }: { onRetry?: () => void; message?: string }) {
  return (
    <div role="alert" className="flex items-center justify-between gap-3 rounded-xl bg-expense-soft p-3 text-sm text-ink">
      <span>{message ?? "ข้อมูลไม่พร้อมใช้งานชั่วคราว กรุณาลองอีกครั้ง"}</span>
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
