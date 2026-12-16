import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Savings as SavingsData, SavingsGoal } from "../api";
import { Savings } from "../routes/Savings";
import { amountText } from "./amount_text";

const resource = vi.hoisted(() => ({ data: null as SavingsData | null, error: null, loading: false, retry: vi.fn() }));
vi.mock("../session", () => ({
  useMe: () => resource,
  useSession: () => ({ token: "tok", requireAuth: vi.fn() }),
}));

const baseGoal: SavingsGoal = {
  title: "ไปเที่ยวญี่ปุ่น",
  target_baht: "2000.00",
  saved_baht: "500.00",
  remaining_baht: "1500.00",
  progress_percent: "25.00",
  deadline: null,
};

function showGoal(goal: SavingsGoal | null) {
  resource.data = { goal, as_of: "2026-12-12T12:00:00+07:00" };
  render(<Savings />);
}

function progressBar() {
  return screen.getByRole<HTMLProgressElement>("progressbar", { name: "ความคืบหน้าเป้าหมายการออม" });
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-12T05:00:00Z"));
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("Phase 3 savings goal card", () => {
  it("lets users set their first goal and hides unavailable progress actions", () => {
    showGoal(null);
    expect(screen.getByText("ยังไม่มีเป้าหมาย")).toBeTruthy();
    expect(screen.getByRole("button", { name: "ตั้งเป้าหมาย" })).toBeTruthy();
    expect(screen.queryByRole("progressbar")).toBeNull();
    expect(screen.queryByRole("button", { name: /ออมเพิ่ม|เพิ่มเงินออม/ })).toBeNull();
  });

  it("shows the API amounts, a progress bar and no monthly pace without a deadline", () => {
    showGoal(baseGoal);
    const card = within(screen.getByRole("heading", { name: baseGoal.title }).closest("section")!);
    expect(card.getByText("ไม่มีกำหนด")).toBeTruthy();
    expect(card.getByText(amountText("฿500.00"))).toBeTruthy();
    expect(card.getByText(amountText("฿1,500.00"))).toBeTruthy();
    expect(card.getByText(amountText("฿2,000.00"))).toBeTruthy();
    expect(card.queryByText(/ออมเดือนละ/)).toBeNull();
    expect(progressBar().value).toBe(2500);
    expect(progressBar().max).toBe(10_000);
    expect(card.getByText("25%")).toBeTruthy();

    // The one action is the form's own button, not a second one that only moved the focus.
    expect(card.getAllByRole("button").map((button) => button.textContent)).toEqual(["แก้ไขเป้าหมาย"]);
  });

  it("shows the deadline and pacePlan's rounded-up monthly amount", () => {
    showGoal({ ...baseGoal, saved_baht: "1900.00", remaining_baht: "100.00", progress_percent: "95.00", deadline: "2027-03-15" });
    expect(screen.getByText("กำหนด 15 มี.ค. 2570")).toBeTruthy();
    expect(screen.getByText("ควรออมเดือนละ ฿33.34 เพื่อให้ถึงเป้าหมายทันกำหนด")).toBeTruthy();
  });

  it("shows 100% and completion instead of overdue advice even with a past deadline", () => {
    showGoal({ ...baseGoal, saved_baht: "2050.02", remaining_baht: "0.00", progress_percent: "100.00", deadline: "2026-12-01" });
    expect(screen.getByText("ถึงเป้าหมายแล้ว")).toBeTruthy();
    expect(screen.getByText("100%")).toBeTruthy();
    expect(screen.getByText(amountText("฿0.00"))).toBeTruthy();
    expect(screen.getByText(amountText("฿2,050.02"))).toBeTruthy();
    expect(progressBar().value).toBe(progressBar().max);
    expect(screen.queryByText(/เลยกำหนดแล้ว|ออมเดือนละ/)).toBeNull();
  });

  it("shows what is still owed when overdue, without rounding an incomplete bar up to 100%", () => {
    showGoal({ ...baseGoal, saved_baht: "1999.99", remaining_baht: "0.01", progress_percent: "100.00", deadline: "2026-12-01" });
    expect(screen.getByText("เลยกำหนดแล้ว ยังขาด ฿0.01")).toBeTruthy();
    expect(screen.getByText("99%")).toBeTruthy();
    expect(screen.queryByText("ถึงเป้าหมายแล้ว")).toBeNull();
    expect(progressBar().value).toBe(9999);
    expect(screen.queryByText(/ออมเดือนละ/)).toBeNull();
  });
});
