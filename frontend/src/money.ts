// Display helpers for exact decimal strings from the API. Never parse money as a float.

const DECIMAL = /^(-?)(\d+)\.(\d{2})$/;

export function baht(value: string): string {
  const match = DECIMAL.exec(value);
  if (!match) throw new Error("INVALID_AMOUNT");
  const [, sign, integer, fraction] = match;
  const grouped = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  return `${sign ? "−" : ""}฿${grouped}.${fraction}`;
}

// expense and income are movements and always signed. A total is a standing figure: an account, a
// goal or a table cell, signed only below zero.
export type AmountKind = "balance" | "income" | "expense" | "transfer" | "total";

export function signedBaht(value: string, kind: AmountKind) {
  const formatted = baht(value).replace(/^−/, "");
  const negative = kind === "expense" || ((kind === "balance" || kind === "total") && isNegative(value));
  const sign = negative ? "−" : kind === "transfer" || kind === "total" ? "" : "+";
  return { whole: `${sign}${formatted.slice(0, -3)}`, satang: formatted.slice(-3), negative };
}

// Exact satang from an API decimal string, and back. Integers only, never float maths.
export function toSatang(value: string): number {
  const match = DECIMAL.exec(value);
  if (!match) throw new Error("INVALID_AMOUNT");
  const [, sign, integer, fraction] = match;
  const satang = Number(integer) * 100 + Number(fraction);
  return sign ? -satang : satang;
}

export function fromSatang(satang: number): string {
  if (!Number.isSafeInteger(satang)) throw new Error("INVALID_AMOUNT");
  const magnitude = Math.abs(satang);
  const fraction = String(magnitude % 100).padStart(2, "0");
  return `${satang < 0 ? "-" : ""}${Math.floor(magnitude / 100)}.${fraction}`;
}

export function isNegative(value: string): boolean {
  return value.startsWith("-") && !/^-0\.00$/.test(value);
}

const THAI_MONTHS = [
  "ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.",
  "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค.",
];

export function monthLabel(month: number, yearBe: number): string {
  return `${THAI_MONTHS[month - 1]} ${yearBe}`;
}

// "2026-10-02" -> "2 ต.ค."
export function dayMonth(value: string): string {
  const [, month, day] = value.split("-").map(Number);
  return `${day} ${THAI_MONTHS[month - 1]}`;
}

// "2026-10-02" (CE calendar date) -> "2 ต.ค. 2569"
export function calendarDate(value: string): string {
  const [year] = value.split("-").map(Number);
  return `${dayMonth(value)} ${year + 543}`;
}

// The heading of a day: "วันนี้ · 13 ธ.ค.", "เมื่อวาน · 12 ธ.ค.", "11 ธ.ค.", or with its year when
// that is not the year of `today`. Both are ISO dates on the Bangkok calendar.
export function dayLabel(value: string, today: string): string {
  if (value === today) return `วันนี้ · ${dayMonth(value)}`;
  if (Date.parse(today) - Date.parse(value) === 86_400_000) return `เมื่อวาน · ${dayMonth(value)}`;
  return value.slice(0, 4) === today.slice(0, 4) ? dayMonth(value) : calendarDate(value);
}

export function monthParam(yearCe: number, month: number): string {
  return `${yearCe}-${String(month).padStart(2, "0")}`;
}

export interface YearMonth {
  yearCe: number;
  month: number;
}

// Matches the API's accepted range (1900-01 .. 2099-12).
export function shiftMonth({ yearCe, month }: YearMonth, delta: number): YearMonth | null {
  const index = yearCe * 12 + (month - 1) + delta;
  const next = { yearCe: Math.floor(index / 12), month: (index % 12) + 1 };
  return next.yearCe < 1900 || next.yearCe > 2099 ? null : next;
}

// Fallback when the server summary is unavailable: today's month in Bangkok.
export function bangkokMonth(now: Date = new Date()): YearMonth {
  const parts = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Bangkok", year: "numeric", month: "2-digit" })
    .formatToParts(now);
  const value = (type: string) => Number(parts.find((part) => part.type === type)?.value);
  return { yearCe: value("year"), month: value("month") };
}

export function percentWidth(value: string): string {
  // Display-only geometry from an exact percent string; clamp to the drawable range.
  const number = Number(value);
  return `${Math.min(100, Math.max(0, Number.isFinite(number) ? number : 0))}%`;
}
