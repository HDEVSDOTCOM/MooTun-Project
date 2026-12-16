import { expect, it } from "vitest";
import { cumulativeSatang, monthGrid, parseCalendarLink, runningTotal, spendingLevel } from "../calendar";

it.each([[2026, 2, 28, 0], [2028, 2, 29, 2], [2026, 4, 30, 3], [2026, 12, 31, 2]])(
  "lays out %i-%i as %i days starting in Sunday-based column %i", (yearCe, month, days, start) => {
    const weeks = monthGrid({ yearCe, month });
    const cells = weeks.flat();
    expect(weeks.every((week) => week.length === 7)).toBe(true);
    expect(cells.indexOf(1)).toBe(start);
    expect(cells.slice(0, start)).toEqual(Array(start).fill(null));
    expect(cells.filter((day) => day !== null)).toEqual(Array.from({ length: days }, (_, i) => i + 1));
    expect(cells.slice(start + days).every((day) => day === null)).toBe(true);
  },
);

it("uses integer ceiling boundaries for all spending levels", () => {
  expect([0, 1, 25, 26, 50, 51, 75, 76, 100].map((value) => spendingLevel(value, 100)))
    .toEqual([0, 1, 1, 2, 2, 3, 3, 4, 4]);
  expect(spendingLevel(0, 0)).toBe(0);
  const boundary = Math.floor(Number.MAX_SAFE_INTEGER / 4);
  expect(spendingLevel(boundary + 1, boundary * 4 + 1)).toBe(2);
});

it("creates cumulative drawing values without plotting dates after the cutoff", () => {
  expect(cumulativeSatang([1234, 0, 1, 987], 3)).toEqual([1234, 1234, 1235, null]);
  expect(cumulativeSatang([0, 1])).toEqual([0, 1]);
});

it("adds a day's running total in whole satang", () => {
  // 0.10 + 0.20 + 0.70 is 0.9999999999999999 in floats.
  expect([1, 2, 3].map((day) => runningTotal([10, 20, 70], day))).toEqual([10, 30, 100]);
  // Days still to come have no total, not the one so far.
  expect([2, 3, 5].map((day) => runningTotal([10, 20, 70, 0, 0], day, 2))).toEqual([30, null, null]);
  // A month that ended before this day number is taken whole.
  expect(runningTotal([10, 20, 70], 31)).toBe(100);
  expect(runningTotal([10, 20, 70], 31, 3)).toBe(100);
});

it("rejects malformed and impossible transaction links", () => {
  expect(parseCalendarLink("2028-02-29")).toEqual({ yearCe: 2028, month: 2 });
  for (const date of [null, "2026-02-29", "2026-04-31", "2026-2-09", "2026-01-00", "2026-01-01x", "2026-01-01\n"]) {
    expect(parseCalendarLink(date)).toBeNull();
  }
});
