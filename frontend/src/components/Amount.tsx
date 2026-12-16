import { signedBaht, type AmountKind } from "../money";

// Widths in IBM Plex Sans Thai Bold, in em. Tabular figures share one width, as do + and −.
const glyphEm = (glyph: string) => (glyph === "฿" ? 0.665 : glyph === "," ? 0.31 : 0.6);
const SATANG_EM = 1.51; // ".50"
const LABEL_EM = 2.77; // "ติดลบ "
// The small text (satang and label): 0.6 of the baht, but never below 12px.
const SMALL_EM = 0.6;
const SMALL_REM = 0.75;
const SMALL_MIN = "max(0.75rem, 12px)";

function widths(value: string, kind: AmountKind) {
  const { whole, negative } = signedBaht(value, kind);
  const baht = [...whole].reduce((total, glyph) => total + glyphEm(glyph), 0);
  return { baht, small: SATANG_EM + (kind === "balance" && negative ? LABEL_EM : 0) };
}

const round = (number: number) => Number(number.toFixed(3));

/** The room an amount needs, in rem, with its baht at 1rem. */
export function amountRem(value: string, kind: AmountKind): number {
  const { baht, small } = widths(value, kind);
  return round(baht + small * SMALL_REM);
}

/** The font size that keeps a whole amount inside its query container, up to `fit`. */
export function fitAmount(value: string, kind: AmountKind, fit: string, inset = "0rem"): string {
  const { baht, small } = widths(value, kind);
  // The small text is the larger of two sizes, so the amount has to fit with either of them.
  return `min(${fit}, (100cqi - ${inset}) / ${round(baht + small * SMALL_EM)}, `
    + `(100cqi - ${inset} - ${round(small)} * ${SMALL_MIN}) / ${round(baht)})`;
}

/**
 * Every amount on a page: bold, with smaller satang. `expense` and `income` carry their sign and
 * colour, `balance` is the month's result ("ติดลบ" below zero), and `total` is a standing figure
 * (an account, a goal, a table cell) that has a sign only below zero.
 */
export function Amount({ value, kind, fit, inset, className = "" }: {
  value: string;
  kind: AmountKind;
  // The largest font size. With it the amount shrinks rather than leave its query container, of
  // which `inset` is taken by something else (padding, a label).
  fit?: string;
  inset?: string;
  className?: string;
}) {
  const { whole, satang, negative } = signedBaht(value, kind);
  const showNegativeLabel = kind === "balance" && negative;
  const color = negative ? "text-expense-ink" : kind === "income" ? "text-income-ink" : "";
  const small = "text-[max(0.6em,0.75rem,12px)]";
  return (
    <span className={`font-bold whitespace-nowrap tabular-nums ${color} ${className}`}
      style={fit ? { fontSize: fitAmount(value, kind, fit, inset) } : undefined}>
      {showNegativeLabel && <span className={small}>ติดลบ{" "}</span>}
      {whole}<span className={small}>{satang}</span>
    </span>
  );
}
