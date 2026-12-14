import { signedBaht } from "../money";

export function Amount({ value, kind, fit, className = "" }: {
  value: string;
  kind: "expense" | "income" | "balance" | "transfer";
  fit?: string;
  className?: string;
}) {
  const { whole, satang, negative } = signedBaht(value, kind);
  const showNegativeLabel = kind === "balance" && negative;
  const color = negative ? "text-expense-ink" : kind === "income" ? "text-income-ink" : "";
  // Reserve room for the smaller decimals and the optional label at large values.
  // This scales the text in a query container without clipping or changing the amount.
  const widthInEm = whole.length * 0.62 + (showNegativeLabel ? 3 : 1.2);
  const style = fit ? { fontSize: `min(${fit}, ${100 / widthInEm}cqi)` } : undefined;
  return (
    <span className={`font-bold whitespace-nowrap tabular-nums ${color} ${className}`} style={style}>
      {showNegativeLabel && <span className="me-1 text-[0.6em]">ติดลบ{" "}</span>}
      {whole}<span className="text-[0.6em]">{satang}</span>
    </span>
  );
}
