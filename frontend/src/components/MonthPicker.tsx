import { bangkokMonth, monthLabel, shiftMonth, type YearMonth } from "../money";

function Arrow({ direction }: { direction: "left" | "right" }) {
  return (
    <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.5"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={direction === "left" ? "M15 6l-6 6 6 6" : "M9 6l6 6-6 6"} />
    </svg>
  );
}

const order = ({ yearCe, month }: YearMonth) => yearCe * 12 + month;

// Nothing is recorded ahead of today, so the picker stops at the current Bangkok month.
export function MonthPicker({ value, onChange, latest = bangkokMonth(), label }: {
  value: YearMonth;
  onChange: (next: YearMonth) => void;
  latest?: YearMonth;
  label?: string;
}) {
  const previous = shiftMonth(value, -1);
  const shifted = shiftMonth(value, 1);
  const next = shifted && order(shifted) <= order(latest) ? shifted : null;
  const button = "grid size-tap shrink-0 place-items-center rounded-[10px] border border-line bg-card text-ink-2 transition-[scale,opacity] duration-100 active:scale-[0.97] disabled:opacity-30";
  return (
    <div className="flex items-center justify-between gap-2">
      <button type="button" className={button} disabled={!previous} onClick={() => previous && onChange(previous)}
        aria-label={label ? `${label}: เดือนก่อนหน้า` : "เดือนก่อนหน้า"}>
        <Arrow direction="left" />
      </button>
      <span className="text-center text-lg font-medium" aria-live="polite">{monthLabel(value.month, value.yearCe + 543)}</span>
      <button type="button" className={button} disabled={!next} onClick={() => next && onChange(next)}
        aria-label={label ? `${label}: เดือนถัดไป` : "เดือนถัดไป"}>
        <Arrow direction="right" />
      </button>
    </div>
  );
}
