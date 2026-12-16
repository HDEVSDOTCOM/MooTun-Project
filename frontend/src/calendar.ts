import type { YearMonth } from "./money";

/** Sunday-first calendar. Padding cells contain no day and are not interactive. */
export function monthGrid({ yearCe, month }: YearMonth): (number | null)[][] {
  const start = new Date(Date.UTC(yearCe, month - 1, 1)).getUTCDay();
  const days = new Date(Date.UTC(yearCe, month, 0)).getUTCDate();
  return Array.from({ length: Math.ceil((start + days) / 7) }, (_, week) =>
    Array.from({ length: 7 }, (_, weekday) => {
      const day = week * 7 + weekday - start + 1;
      return day >= 1 && day <= days ? day : null;
    }),
  );
}

export function parseCalendarLink(date: string | null): YearMonth | null {
  if (date?.length !== 10 || !/^(19[0-9]{2}|20[0-9]{2})-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$/.test(date)) return null;
  const [yearCe, month, day] = date.split("-").map(Number);
  if (day > new Date(Date.UTC(yearCe, month, 0)).getUTCDate()) return null;
  return { yearCe, month };
}

// ceil(4 * value / max), without fractional money or a rounded intermediate.
export function spendingLevel(value: number, max: number): number {
  return value > 0 && max > 0 ? Number((4n * BigInt(value) + BigInt(max) - 1n) / BigInt(max)) : 0;
}

/**
 * What was spent up to and including a day of the month, in exact satang. A month shorter than that
 * day is taken whole, as the server compares them; a day still to come (after the cutoff) has none.
 */
export function runningTotal(expenses: readonly number[], day: number, cutoff = expenses.length): number | null {
  if (day > cutoff && cutoff < expenses.length) return null;
  return expenses.slice(0, day).reduce((total, value) => total + value, 0);
}

/** Integer satang for drawing only. Days beyond the cutoff have no plotted point. */
export function cumulativeSatang(expenses: readonly number[], cutoff = expenses.length): (number | null)[] {
  let total = 0;
  return expenses.map((value, index) => index < cutoff ? (total += value) : null);
}
