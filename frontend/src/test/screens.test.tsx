import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { TransactionItem } from "../api";
import { AddSheetProvider } from "../add_sheet";
import { TabBar } from "../components/TabBar";
import { amountText } from "./amount_text";

const state = vi.hoisted(() => ({
  resource: { data: null as unknown, error: null as unknown, loading: false, retry: () => {} },
  paths: [] as (string | null)[],
  listVersion: 0,
  phase: undefined as "ready" | undefined,
  refreshSummary: vi.fn(),
  categories: null as unknown,
  send: vi.fn(),
  monthTotals: { expense: "1910.00", income: "20000.00" } as Record<string, string> | null,
}));

vi.mock("../session", () => ({
  useDaily: () => ({ data: null, error: null, loading: true, retry: () => {} }),
  useInsights: () => ({ data: null, error: null, loading: false, retry: () => {} }),
  useSession: () => ({
    phase: state.phase,
    signal: null,
    summary: {
      year_ce: 2026,
      year_be: 2569,
      month: 1,
      income_baht: "1000.00",
      expense_baht: "50.00",
      balance_baht: "950.00",
      transaction_count: 2,
      as_of: "2026-01-03T12:00:00+07:00",
    },
    summaryError: null,
    reload: () => {},
    refreshSummary: state.refreshSummary,
    token: "tok",
    requireAuth: () => {},
  }),
  useMe: (path: string | null, version = 0) => {
    state.paths.push(path);
    if (path?.startsWith("/api/me/transactions?")) state.listVersion = version;
    if (path === "/api/me/accounts") {
      return { data: { items: [] }, error: null, loading: false, retry: () => {} };
    }
    if (path === "/api/me/categories" && state.categories) {
      return { data: state.categories, error: null, loading: false, retry: () => {} };
    }
    // The รายการ tab's month totals; the list itself comes from state.resource.
    if (path?.startsWith("/api/me/analytics/categories") && state.monthTotals) {
      const type = path.endsWith("type=income") ? "income" : "expense";
      return { data: { type, total_baht: state.monthTotals[type], total_satang: 0, items: [], as_of: "" }, error: null, loading: false, retry: () => {} };
    }
    // The edit sheet's own reads stay loading here; edit.test.tsx covers the sheet.
    if (path && /^\/api\/me\/(categories|transactions\/[0-9]+)$/.test(path)) {
      return { data: null, error: null, loading: true, retry: () => {} };
    }
    if (path?.startsWith("/api/me/transactions?") && state.resource.data) {
      const params = new URLSearchParams(path.split("?")[1]);
      const [year_ce, month] = params.get("month")!.split("-").map(Number);
      return { ...state.resource, data: { year_ce, year_be: year_ce + 543, month, type: params.get("type"), ...(state.resource.data as object) } };
    }
    return state.resource;
  },
}));

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  sendMe: (...args: unknown[]) => state.send(...args),
}));

const { Transactions, groupByDay } = await import("../routes/Transactions");
const { Summary } = await import("../routes/Summary");
const { Savings } = await import("../routes/Savings");
const { Settings } = await import("../routes/Settings");
const { rememberedEdit } = await import("../components/EditSheet");

let nextId = 1;

// The list read; the month totals' own reads come after it in each render.
const lastListPath = () => state.paths.filter((path) => path?.startsWith("/api/me/transactions?")).at(-1);

function item(occurred_on: string, amount_baht: string, transaction_type: "income" | "expense" = "expense"): TransactionItem {
  return { id: nextId++, transaction_type, amount_baht, category: "อาหาร", description: `<b>${amount_baht}</b>`, occurred_on, occurred_time: null, created_at: amount_baht };
}

function renderAt(ui: ReactNode, path = "/transactions") {
  return render(<MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>);
}

afterEach(() => {
  cleanup();
  rememberedEdit.forget();
  vi.useRealTimers();
  state.paths = [];
  state.phase = undefined;
  state.listVersion = 0;
  state.categories = null;
  state.refreshSummary.mockReset();
  state.send.mockReset();
  state.resource = { data: null, error: null, loading: false, retry: () => {} };
});

describe("groupByDay", () => {
  it("keeps API order and groups consecutive days", () => {
    const groups = groupByDay([item("2026-01-03", "1.00"), item("2026-01-03", "2.00"), item("2026-01-01", "3.00")]);
    expect(groups.map(([day, items]) => [day, items.length])).toEqual([["2026-01-03", 2], ["2026-01-01", 1]]);
  });
});

describe("Transactions", () => {
  it("shows exact month totals and each day's spending and income", () => {
    state.resource.data = {
      items: [item("2026-01-03", "45.50"), item("2026-01-03", "64.50"), item("2026-01-03", "900.00", "income"), item("2026-01-01", "3.00")],
      truncated: false, limit: 500,
    };
    renderAt(<Transactions />);
    expect(screen.getByText("รายจ่าย", { selector: "dt" }).classList.contains("text-expense-ink")).toBe(true);
    expect(screen.getByText("รายรับ", { selector: "dt" }).classList.contains("text-income-ink")).toBe(true);
    expect(screen.getByText(amountText("−฿1,910.00")).classList.contains("text-expense-ink")).toBe(true);
    expect(screen.getByText(amountText("+฿20,000.00")).classList.contains("text-income-ink")).toBe(true);
    const dayExpense = screen.getByText((_, node) => node?.tagName === "SPAN" && node.textContent === "รายจ่ายของวัน −฿110.00");
    const dayIncome = screen.getByText((_, node) => node?.tagName === "SPAN" && node.textContent === "รายรับของวัน +฿900.00");
    expect(within(dayExpense).getByText(amountText("−฿110.00")).classList.contains("text-expense-ink")).toBe(true);
    expect(within(dayIncome).getByText(amountText("+฿900.00")).classList.contains("text-income-ink")).toBe(true);
    expect(screen.getByText(amountText("−฿45.50")).classList.contains("text-expense-ink")).toBe(true);
    const income = screen.getAllByText(amountText("+฿900.00")); // The day's total, then the row.
    expect(income).toHaveLength(2);
    for (const amount of income) expect(amount.classList.contains("text-income-ink")).toBe(true);
    expect(screen.getByText((_, node) => node?.tagName === "SPAN" && node.textContent === "รายจ่ายของวัน −฿3.00")).toBeTruthy();
  });

  it("starts at the server month and requests filter and month changes", () => {
    state.resource.data = { items: [item("2026-01-03", "50.00")], truncated: false, limit: 500 };
    renderAt(<Transactions />);
    expect(lastListPath()).toBe("/api/me/transactions?month=2026-01");
    expect(screen.getByText("ม.ค. 2569")).toBeTruthy();
    // User text renders as text, never markup.
    expect(screen.getByText("<b>50.00</b>")).toBeTruthy();

    fireEvent.click(screen.getByRole("radio", { name: "รายรับ" }));
    expect(lastListPath()).toBe("/api/me/transactions?month=2026-01&type=income");
    fireEvent.click(screen.getByRole("button", { name: "เดือนก่อนหน้า" }));
    expect(lastListPath()).toBe("/api/me/transactions?month=2025-12&type=income");
    expect(screen.getByText("ธ.ค. 2568")).toBeTruthy();
  });

  it("explains truncation and empty months", () => {
    state.resource.data = { items: [item("2026-01-03", "50.00")], truncated: true, limit: 500 };
    renderAt(<Transactions />);
    expect(screen.getByText(/แสดง 500 รายการล่าสุดของเดือน/)).toBeTruthy();
    cleanup();
    state.resource.data = { items: [], truncated: false, limit: 500 };
    renderAt(<AddSheetProvider><Transactions /></AddSheetProvider>);
    expect(screen.getByText("ไม่มีรายการในเดือนนี้")).toBeTruthy();
  });

  it("offers a retry on errors", () => {
    const retry = vi.fn();
    state.resource = { data: null, error: { code: "DATA_UNAVAILABLE" }, loading: false, retry };
    renderAt(<Transactions />);
    fireEvent.click(screen.getByRole("button", { name: "ลองอีกครั้ง" }));
    expect(retry).toHaveBeenCalledOnce();
  });
});

describe("Transactions without rows", () => {
  it.each([
    ["ทั้งหมด", "ไม่มีรายการในเดือนนี้", "รายจ่าย"],
    ["รายรับ", "ไม่มีรายรับในเดือนนี้", "รายรับ"],
    ["โอน", "ไม่มีรายการโอนในเดือนนี้", "รายจ่าย"],
  ])("filtered by %s says so and opens the add sheet", (filter, title, type) => {
    state.phase = "ready";
    state.resource.data = { items: [], truncated: false, limit: 500 };
    state.categories = { expense: ["อาหาร", "อื่นๆ"], income: ["เงินเดือน"] };
    renderAt(<AddSheetProvider><Transactions /></AddSheetProvider>);
    fireEvent.click(screen.getByRole("radio", { name: filter }));
    const card = screen.getByText(title).closest("section")!;
    // The example in the hint is of the kind being looked for.
    expect(card.textContent!.includes("ข้าว 50")).toBe(filter === "ทั้งหมด");
    expect(card.querySelector("img")).toBeTruthy();
    fireEvent.click(within(card).getByRole("button", { name: "บันทึกรายการ" }));
    const sheet = screen.getByRole("dialog", { name: "เพิ่มรายการ" });
    expect(within(sheet).getByRole("radio", { name: type }).getAttribute("aria-checked")).toBe("true");
  });
});

describe("Transactions edit entry", () => {
  it("opens the sheet for ?edit= from a chat card", () => {
    state.resource.data = { items: [], truncated: false, limit: 500 };
    renderAt(<AddSheetProvider><Transactions /></AddSheetProvider>, "/transactions?edit=12");
    expect(screen.getByRole("dialog", { name: "แก้ไขรายการ" })).toBeTruthy();
    expect(state.paths).toContain("/api/me/transactions/12");
  });

  it.each(["abc", "1.5", "1234567890", ""])("ignores ?edit=%s", (value) => {
    state.resource.data = { items: [], truncated: false, limit: 500 };
    renderAt(<AddSheetProvider><Transactions /></AddSheetProvider>, `/transactions?edit=${value}`);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("opens the sheet when a row is tapped", () => {
    const row = item("2026-01-03", "50.00");
    state.resource.data = { items: [row], truncated: false, limit: 500 };
    renderAt(<Transactions />);
    fireEvent.click(screen.getByRole("button", { name: /<b>50.00<\/b>/ }));
    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(state.paths).toContain(`/api/me/transactions/${row.id}`);
  });

  it("reopens a sheet from the list after the app was hidden", () => {
    const row = item("2026-01-03", "50.00");
    state.resource.data = { items: [row], truncated: false, limit: 500 };
    renderAt(<Transactions />);
    fireEvent.click(screen.getByRole("button", { name: /<b>50.00<\/b>/ }));
    Object.defineProperty(document, "hidden", { configurable: true, get: () => true });
    cleanup(); // hiding the app unmounts every screen
    Object.defineProperty(document, "hidden", { configurable: true, get: () => false });
    state.paths = [];
    renderAt(<Transactions />);
    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(state.paths).toContain(`/api/me/transactions/${row.id}`);
  });

  it("opens AddSheet from the tab bar, invalidates the list after save, and shows the updated empty hint", async () => {
    vi.useFakeTimers();
    state.phase = "ready";
    state.resource = { data: { items: [], truncated: false, limit: 500 }, error: null, loading: false, retry: () => {} };
    state.categories = { expense: ["อาหาร", "อื่นๆ"], income: ["เงินเดือน"] };
    state.send = vi.fn(async () => item("2026-01-03", "80.00"));
    renderAt(<AddSheetProvider><Transactions /><TabBar /></AddSheetProvider>);

    expect(state.listVersion).toBe(0);
    expect(screen.getByText(/บันทึกได้ที่นี่/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "เพิ่มรายการ" }));
    expect(screen.getByRole("dialog", { name: "เพิ่มรายการ" })).toBeTruthy();

    fireEvent.change(screen.getByLabelText("จำนวนเงิน"), { target: { value: "80" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    });
    await act(async () => vi.advanceTimersByTime(800));

    expect(state.listVersion).toBe(1);
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("Summary", () => {
  it("refreshes summary totals when mounted so totals are never stale after writes", () => {
    state.resource.data = { items: [] };
    renderAt(<AddSheetProvider><Summary /></AddSheetProvider>, "/summary");
    expect(state.refreshSummary).toHaveBeenCalledOnce();
    expect(screen.getByText("+฿950").textContent).toBe("+฿950.00");
  });

  it("opens the edit sheet from a recent row", () => {
    const row = item("2026-01-03", "50.00");
    state.resource.data = { items: [row] };
    state.paths = [];
    renderAt(<AddSheetProvider><Summary /></AddSheetProvider>, "/summary");
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /50\.00/ }));
    expect(screen.getByRole("dialog", { name: "แก้ไขรายการ" })).toBeTruthy();
    expect(state.paths).toContain(`/api/me/transactions/${row.id}`);
  });
});

describe("Savings", () => {
  it("shows exact API strings for a goal", () => {
    state.resource.data = {
      goal: { title: "หนังสือ", target_baht: "1500.00", saved_baht: "500.00", remaining_baht: "1000.00",
        progress_percent: "33.33", deadline: "2026-12-31" },
    };
    render(<Savings />);
    expect(screen.getByText("33%")).toBeTruthy();
    expect(screen.getByText(amountText("฿1,000.00"))).toBeTruthy();
    expect(screen.getByText("กำหนด 31 ธ.ค. 2569")).toBeTruthy();
  });

  it("guides the user when no goal exists", () => {
    state.resource.data = { goal: null };
    render(<Savings />);
    expect(screen.getByText("ยังไม่มีเป้าหมาย")).toBeTruthy();
  });
});

describe("Settings", () => {
  it("explains that transactions can be edited and deleted in the app", () => {
    render(<Settings />);
    expect(screen.getByText(/เพิ่ม แก้ไข หรือลบรายการได้/)).toBeTruthy();
    expect(screen.queryByText(/ดูข้อมูลอย่างเดียว/)).toBeNull();
  });

  it("puts the irreversible delete-all card last", () => {
    render(<Settings />);
    const titles = screen.getAllByRole("heading", { level: 2 }).map((node) => node.textContent);
    expect(titles[titles.length - 1]).toBe("ลบข้อมูลทั้งหมด");
  });
});
