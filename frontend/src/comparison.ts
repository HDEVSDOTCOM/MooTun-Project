// The words that compare a month's spending with the month before. Kept away from the charts, so
// that สรุป can use them without loading Chart.js.
import type { DailyAnalytics } from "./api";
import { baht, toSatang } from "./money";

/** "ถึงวันนี้ใช้มากกว่าเดือนก่อน", without the amount. */
export function comparisonWords({ month, today, comparison }: DailyAnalytics): string {
  const prefix = month === today.slice(0, 7) ? "ถึงวันนี้" : `ถึงวันที่ ${comparison.as_of_day} `;
  const direction = { more: "มากกว่า", less: "น้อยกว่า", same: "เท่ากับ" }[comparison.direction];
  return `${prefix}ใช้${direction}เดือนก่อน`;
}

export function comparisonCaption(data: DailyAnalytics): string {
  return `${comparisonWords(data)} ${baht(data.comparison.difference_baht)}`;
}

/** Nothing was spent up to this day in either month, so there is nothing to compare. */
export function nothingSpent({ comparison }: DailyAnalytics): boolean {
  return toSatang(comparison.current_expense_baht) === 0 && toSatang(comparison.previous_expense_baht) === 0;
}
