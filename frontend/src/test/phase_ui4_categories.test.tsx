import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { iconPath } from "../category_style";
import { previewRead } from "../dev/fixtures";
import type { MonthTransactions, TransactionItem } from "../api";

vi.mock("../dev/mode", () => ({ previewMode: false, previewSheet: "" }));
vi.mock("../liff", () => ({
  initLiff: vi.fn(async () => {}), idToken: () => "test-token", isInitialized: () => true,
  login: vi.fn(), tripFundUrl: () => null, canSendToChat: () => false,
}));
vi.mock("react-chartjs-2", () => ({ Bar: () => <canvas />, Line: () => <canvas /> }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
});

// One row for each kind of category the list can hold.
const row = (id: number, category: string, transaction_type: TransactionItem["transaction_type"] = "expense"): TransactionItem =>
  ({ id, category, transaction_type, description: `แถว ${id}`, amount_baht: "50.00", occurred_on: "2026-12-11", occurred_time: null, created_at: "x" });
const rows = [row(1, "อาหาร"), row(2, "กาแฟ"), row(3, "หมวดที่ลบไปแล้ว"), row(4, "เงินเดือน", "income"), row(5, "โอน", "transfer")];

function start(path: string) {
  window.history.replaceState({}, "", `/app${path}`);
  vi.stubGlobal("fetch", vi.fn(async (resource: string) => {
    const data = previewRead(resource);
    const list = resource.startsWith("/api/me/transactions?") || resource === "/api/me/transactions/recent";
    return Response.json(list ? { ...(data as MonthTransactions), items: rows } : data);
  }));
  render(<App />);
}

const look = (name: string) => {
  const icon = screen.getByText(name).closest("li")!.querySelector<HTMLElement>("span[aria-hidden='true']")!;
  return { path: icon.querySelector("path")!.getAttribute("d"), style: icon.getAttribute("style")! };
};

it.each(["/summary", "/transactions"])("draws the same category icons on the rows of %s", async (path) => {
  start(path);
  await screen.findByText("แถว 1");
  // The user's own categories arrive with their own read.
  await waitFor(() => expect(look("แถว 2").style).toContain("--color-hue-amber"));
  for (const [name, icon, color] of [
    ["แถว 1", "food", "--color-food)"], ["แถว 2", "coffee", "--color-hue-amber)"],
    ["แถว 3", "other", "--color-other)"], ["แถว 4", "salary", "--color-salary)"],
    ["แถว 5", "other", "--color-other)"], // A transfer stays neutral.
  ] as const) {
    expect(look(name).path, name).toBe(iconPath(icon));
    expect(look(name).style, name).toContain(color);
  }
  const transfer = screen.getByText("แถว 5").closest("li")!;
  expect(transfer.querySelector("[class*='text-expense'], [class*='text-income']")).toBeNull();
});

it("lists the categories of วิเคราะห์ as สรุป does, with headings in plain ink", async () => {
  const list = async (path: string) => {
    start(path);
    const html = (await screen.findByRole("list", { name: "สัดส่วนแต่ละหมวด" })).outerHTML;
    const heading = screen.getByRole("heading", { name: "รายจ่ายตามหมวด" });
    expect(heading.outerHTML).not.toContain("text-expense");
    cleanup();
    return html;
  };
  expect(await list("/analysis")).toBe(await list("/summary"));
});
