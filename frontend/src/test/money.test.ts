import { describe, expect, it } from "vitest";
import { bangkokMonth, baht, calendarDate, dayLabel, isNegative, monthLabel, monthParam, percentWidth, shiftMonth } from "../money";

describe("baht", () => {
  it("groups exact decimal strings without float conversion", () => {
    expect(baht("0.00")).toBe("฿0.00");
    expect(baht("1234567.05")).toBe("฿1,234,567.05");
    expect(baht("90071992547409931.99")).toBe("฿90,071,992,547,409,931.99");
    expect(baht("-90.12")).toBe("−฿90.12");
  });

  it("rejects anything that is not a two-decimal string", () => {
    for (const bad of ["12", "12.3", "1e3", "", "12.345", "abc"]) {
      expect(() => baht(bad)).toThrow("INVALID_AMOUNT");
    }
  });
});

describe("isNegative", () => {
  it("treats negative zero as non-negative", () => {
    expect(isNegative("-0.01")).toBe(true);
    expect(isNegative("-0.00")).toBe(false);
    expect(isNegative("5.00")).toBe(false);
  });
});

describe("dates", () => {
  it("formats Buddhist Era labels", () => {
    expect(monthLabel(10, 2569)).toBe("ต.ค. 2569");
    expect(calendarDate("2026-01-02")).toBe("2 ม.ค. 2569");
    expect(monthParam(2026, 3)).toBe("2026-03");
  });
});

describe("months", () => {
  it("shifts across year boundaries within the API range", () => {
    expect(shiftMonth({ yearCe: 2026, month: 1 }, -1)).toEqual({ yearCe: 2025, month: 12 });
    expect(shiftMonth({ yearCe: 2026, month: 12 }, 1)).toEqual({ yearCe: 2027, month: 1 });
    expect(shiftMonth({ yearCe: 1900, month: 1 }, -1)).toBeNull();
    expect(shiftMonth({ yearCe: 2099, month: 12 }, 1)).toBeNull();
  });

  it("uses Bangkok time for the fallback month", () => {
    expect(bangkokMonth(new Date("2026-01-31T18:00:00Z"))).toEqual({ yearCe: 2026, month: 2 });
    expect(bangkokMonth(new Date("2026-01-31T16:59:59Z"))).toEqual({ yearCe: 2026, month: 1 });
  });

  it("names today and yesterday in a day's heading, and gives other days their date", () => {
    const today = "2026-12-13";
    expect(dayLabel("2026-12-13", today)).toBe("วันนี้ · 13 ธ.ค.");
    expect(dayLabel("2026-12-12", today)).toBe("เมื่อวาน · 12 ธ.ค.");
    expect(dayLabel("2026-12-11", today)).toBe("11 ธ.ค.");
    expect(dayLabel("2026-11-13", today)).toBe("13 พ.ย.");
    expect(dayLabel("2026-12-14", today)).toBe("14 ธ.ค."); // Ahead of today: never "yesterday".
    // Across a month and a year; an older year is named.
    expect(dayLabel("2026-02-28", "2026-03-01")).toBe("เมื่อวาน · 28 ก.พ.");
    expect(dayLabel("2025-12-31", "2026-01-01")).toBe("เมื่อวาน · 31 ธ.ค.");
    expect(dayLabel("2025-12-30", "2026-01-01")).toBe("30 ธ.ค. 2568");
  });

  it("clamps percent geometry", () => {
    expect(percentWidth("49.10")).toBe("49.1%");
    expect(percentWidth("150.00")).toBe("100%");
    expect(percentWidth("nope")).toBe("0%");
  });
});
