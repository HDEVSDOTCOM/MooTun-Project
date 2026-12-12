import { describe, expect, it } from "vitest";
import type { MonthlySeries, SavingsGoal } from "../api";
import { dayTotals } from "../routes/Transactions";
import { monthBalance, monthlyAverages } from "../routes/Analysis";
import { pacePlan, wholePercent } from "../routes/Savings";
import { fromSatang, toSatang } from "../money";

const row = (month: number, expense: string, income: string): MonthlySeries["items"][number] => ({
  year_ce: 2026, year_be: 2569, month, expense_baht: expense, income_baht: income,
  expense_satang: toSatang(expense), income_satang: toSatang(income),
});

const goal = (remaining: string, deadline: string | null): SavingsGoal => ({
  title: "ทริป", target_baht: "30000.00", saved_baht: "12500.00", remaining_baht: remaining,
  progress_percent: "41.67", deadline,
});

describe("satang helpers", () => {
  it("round-trips exact decimal strings", () => {
    expect(toSatang("1290.05")).toBe(129005);
    expect(toSatang("-0.10")).toBe(-10);
    expect(fromSatang(129005)).toBe("1290.05");
    expect(fromSatang(-5)).toBe("-0.05");
    expect(fromSatang(toSatang("999999999.99"))).toBe("999999999.99");
  });
});

describe("analysis", () => {
  it("averages only months with entries, rounding half up to the satang", () => {
    const series = { months: 3, as_of: "", items: [row(10, "0.00", "0.00"), row(11, "100.00", "0.00"), row(12, "0.01", "0.00")] };
    expect(monthlyAverages(series)).toEqual({ expense: "50.01", income: "0.00", months: 2 });
  });

  it("is null when the range has no entries", () => {
    expect(monthlyAverages({ months: 1, as_of: "", items: [row(12, "0.00", "0.00")] })).toBeNull();
  });

  it("gives each month's balance, negative when spending wins", () => {
    expect(monthBalance(row(12, "1910.00", "20000.00"))).toBe("18090.00");
    expect(monthBalance(row(12, "500.50", "100.00"))).toBe("-400.50");
  });
});

describe("day totals", () => {
  it("sums each kind and leaves a missing kind out", () => {
    const tx = (type: "income" | "expense", amount: string) => ({
      id: 1, transaction_type: type, amount_baht: amount, category: "อาหาร", description: null,
      occurred_on: "2026-12-12", created_at: "",
    });
    expect(dayTotals([tx("expense", "0.10"), tx("expense", "0.20")])).toEqual({ expense: "0.30", income: null });
    expect(dayTotals([tx("income", "5.00")])).toEqual({ expense: null, income: "5.00" });
  });
});

describe("savings", () => {
  it("floors the ring percent and only shows 100 once the goal is met", () => {
    expect(wholePercent("41.67", false)).toBe("41");
    expect(wholePercent("99.99", false)).toBe("99");
    expect(wholePercent("100.00", true)).toBe("100");
  });

  it("splits what is left over the months to the deadline, rounded up", () => {
    // December to March: four months for an April deadline.
    expect(pacePlan(goal("17500.00", "2027-04-01"), "2026-12-12")).toBe("ออมเดือนละ ฿4,375.00 จะถึงเป้าทันกำหนด");
    expect(pacePlan(goal("100.00", "2027-03-15"), "2026-12-12")).toBe("ออมเดือนละ ฿33.34 จะถึงเป้าทันกำหนด");
  });

  it("covers a deadline this month or next, a past one, and no deadline", () => {
    expect(pacePlan(goal("500.00", "2026-12-31"), "2026-12-12")).toBe("ต้องออมอีก ฿500.00 ก่อนถึงกำหนด");
    expect(pacePlan(goal("500.00", "2027-01-05"), "2026-12-12")).toBe("ต้องออมอีก ฿500.00 ก่อนถึงกำหนด");
    expect(pacePlan(goal("500.00", "2026-12-01"), "2026-12-12")).toBe("เลยกำหนดแล้ว ยังขาด ฿500.00");
    expect(pacePlan(goal("500.00", null), "2026-12-12")).toBeNull();
    expect(pacePlan(goal("0.00", "2027-04-01"), "2026-12-12")).toBeNull();
  });
});
