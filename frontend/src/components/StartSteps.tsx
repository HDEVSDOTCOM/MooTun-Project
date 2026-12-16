// The controls of the start page (routes/Start.tsx), which holds the answers and saves them.
import { useId, useState } from "react";
import type { Categories, CategoryItem } from "../api";
import { CategoryIcon } from "./CategoryIcon";
import { FieldHint } from "./TransactionSheetFields";
import { inputBase, Segmented, transactionOptions } from "./ui";

type Kind = "expense" | "income";
export type HiddenNames = Record<Kind, string[]>;

const RECOMMENDED = new Set(["อาหาร", "เดินทาง", "บิลและบริการ", "ชอปปิง", "เงินเดือน", "เงินได้รับ"]);
// Always offered; the server refuses to hide them (taxonomy.fallback_category).
const FALLBACKS = new Set(["อื่นๆ", "รายรับอื่นๆ"]);

export function hiddenNames(data: Categories | null): HiddenNames {
  const names = (kind: Kind) =>
    data?.items?.filter((item) => item.hidden && item.transaction_type === kind).map((item) => item.name) ?? [];
  return { expense: names("expense"), income: names("income") };
}

export function CategoryStep({ data, hidden, onChange }: {
  data: Categories;
  hidden: HiddenNames;
  onChange: (next: HiddenNames) => void;
}) {
  const [kind, setKind] = useState<Kind>("expense");
  // The user's own categories are managed in Settings and cannot be hidden here.
  const items = data.items?.filter((item) => item.is_default && item.transaction_type === kind) ?? [];
  const toggle = (name: string) => onChange({
    ...hidden,
    [kind]: hidden[kind].includes(name) ? hidden[kind].filter((other) => other !== name) : [...hidden[kind], name],
  });
  return (
    <>
      <Segmented label="ประเภท" value={kind} onChange={setKind} options={transactionOptions} />
      <p className="mt-3 flex items-center gap-1.5 text-xs text-muted"><Star />หมวดหมู่แนะนำ</p>
      <div className="@container mt-3">
        <div className="grid grid-cols-2 gap-2.5 @max-[14.5rem]:grid-cols-1">
          {items.map((item) => (
            <CategoryTile key={item.name} item={item} on={!hidden[kind].includes(item.name)} onToggle={() => toggle(item.name)} />
          ))}
        </div>
      </div>
    </>
  );
}

function CategoryTile({ item, on, onToggle }: { item: CategoryItem; on: boolean; onToggle: () => void }) {
  const locked = FALLBACKS.has(item.name);
  const income = item.transaction_type === "income";
  const tone = !on ? "border-line bg-card text-muted"
    : income ? "border-income bg-income-soft text-ink" : "border-brand bg-brand-soft text-ink";
  const content = (
    <>
      <span className="relative shrink-0">
        <span className={on ? "" : "opacity-50"}><CategoryIcon category={item.name} look={null} /></span>
        {RECOMMENDED.has(item.name) && (
          <span className="absolute -right-1.5 -bottom-1.5 grid size-5 place-items-center rounded-full bg-card"><Star /></span>
        )}
      </span>
      <span className="min-w-0 flex-1 text-sm leading-snug font-medium">
        {item.name}
        {RECOMMENDED.has(item.name) && <span className="sr-only"> (แนะนำ)</span>}
        {locked && <span className="block text-xs font-normal text-muted">แสดงเสมอ</span>}
      </span>
      {on && (
        <span aria-hidden="true"
          className={`absolute -top-1.5 -right-1.5 grid size-5 place-items-center rounded-full ${income ? "bg-income-ink text-card" : "bg-brand text-on-brand"}`}>
          <svg viewBox="0 0 16 16" className="size-4" fill="none" stroke="currentColor" strokeWidth="1.75"
            strokeLinecap="round" strokeLinejoin="round"><path d="m4.5 8 2.3 2.3L11.5 5.5" /></svg>
        </span>
      )}
    </>
  );
  // The margin keeps a focused tile clear of the buttons stuck to the bottom of the page.
  const box = `relative flex min-h-14 scroll-mb-40 items-center gap-2.5 rounded-xl border-2 px-2.5 py-1.5 text-start transition-colors duration-150 ${tone}`;
  return locked ? <div className={box}>{content}</div>
    : <button type="button" aria-pressed={on} onClick={onToggle} className={box}>{content}</button>;
}

function Star() {
  return (
    <svg viewBox="0 0 16 16" width="14" height="14" fill="currentColor" aria-hidden="true"
      className="shrink-0 text-rating-star">
      <path d="m8 1.5 2 4.2 4.6.6-3.4 3.2.9 4.5L8 11.8 3.9 14l.9-4.5L1.4 6.3 6 5.7z" />
    </svg>
  );
}

export function Chips<T extends string>({ label, value, options, onChange, className = "" }: {
  label: string;
  value: T | null;
  options: readonly { value: T; label: string }[];
  onChange: (value: T) => void;
  className?: string;
}) {
  const name = useId();
  // Native radios, so the arrow keys move between the choices.
  return (
    <div role="radiogroup" aria-label={label} className={`grid grid-cols-2 gap-2.5 ${className}`}>
      {options.map((option) => (
        <label key={option.value}
          className={`relative grid min-h-12 cursor-pointer place-items-center rounded-xl border-2 px-3 text-center text-sm font-medium transition-colors duration-150 has-focus-visible:outline-3 has-focus-visible:outline-offset-2 has-focus-visible:outline-brand ${
            value === option.value ? "border-brand bg-brand-soft text-ink" : "border-line bg-card text-ink-2"}`}>
          <input type="radio" name={name} value={option.value} checked={value === option.value}
            onChange={() => onChange(option.value)} className="sr-only scroll-mb-40" />
          {option.label}
        </label>
      ))}
    </div>
  );
}

export function MoneyField({ label, value, error, note, onChange }: {
  label: string;
  value: string;
  error: string | null;
  note?: string;
  onChange: (value: string) => void;
}) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="text-sm text-muted">{label}</label>
      <div className={`mt-1 flex items-baseline gap-2 border-b-2 pb-1 transition-colors duration-150 ${
        error ? "border-negative" : "border-control-line focus-within:border-brand"}`}>
        <span aria-hidden="true" className="text-2xl">฿</span>
        <input id={id} inputMode="decimal" autoComplete="off" placeholder="0" value={value}
          aria-invalid={error !== null} aria-describedby={error ? `${id}-hint` : undefined}
          onChange={(event) => onChange(event.target.value)}
          className="min-h-12 w-full min-w-0 bg-transparent text-3xl font-medium tabular-nums outline-none! placeholder:text-muted" />
      </div>
      <FieldHint id={`${id}-hint`} message={error} />
      {note && <p className="mt-2 text-sm text-muted">{note}</p>}
    </div>
  );
}

export function GoalTitle({ value, error, maxLength, onChange }: {
  value: string;
  error: string | null;
  maxLength: number;
  onChange: (value: string) => void;
}) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="text-sm text-muted">ชื่อเป้าหมาย</label>
      <input id={id} value={value} autoComplete="off" placeholder="เช่น ทริปปลายปี" maxLength={maxLength}
        aria-invalid={error !== null} aria-describedby={error ? `${id}-hint` : undefined}
        onChange={(event) => onChange(event.target.value)}
        className={`mt-1 placeholder:text-muted ${inputBase}${error ? " border-negative" : ""}`} />
      <FieldHint id={`${id}-hint`} message={error} />
    </div>
  );
}
