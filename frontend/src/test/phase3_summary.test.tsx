import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import type { Insights } from "../api";
import { previewRead } from "../dev/fixtures";
import { openExternalUrl } from "../liff";

const mode = vi.hoisted(() => ({ preview: false }));
vi.mock("../dev/mode", () => ({ get previewMode() { return mode.preview; }, previewScenario: "empty", previewSheet: "" }));
vi.mock("../liff", () => ({
  initLiff: vi.fn(async () => {}),
  idToken: () => "test-token",
  isInitialized: () => true,
  login: vi.fn(),
  tripFundUrl: () => null,
  canSendToChat: () => false,
  openExternalUrl: vi.fn(() => true),
}));

const storageKey = "mootun:checklist-done";
const exportUrl = "https://example.com/export.csv";
const empty = previewRead("/api/me/insights", "empty") as Insights;
const ready = previewRead("/api/me/insights", "full") as Insights;

function showSummary(insights: Insights = empty) {
  window.history.replaceState({}, "", "/app/summary");
  const requests = vi.fn(async (path: string, init?: RequestInit) => {
    if (path === "/api/me/export" && init?.method === "POST") return Response.json({ url: exportUrl });
    return Response.json(path === "/api/me/insights" ? insights : previewRead(path));
  });
  vi.stubGlobal("fetch", requests);
  return { ...render(<App />), requests };
}

afterEach(() => {
  cleanup();
  localStorage.removeItem(storageKey);
  mode.preview = false;
  window.history.replaceState({}, "", "/");
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

it.each([
  ["บันทึกรายจ่าย", "รายจ่าย"],
  ["บันทึกรายรับ", "รายรับ"],
  ["บันทึกรายการแรก", "รายจ่าย"],
  ["บันทึกครบ 3 วันติดต่อกัน", "รายจ่าย"],
])("opens the real AddSheet in the correct mode from %s", async (label, type) => {
  showSummary();
  fireEvent.click(await screen.findByRole("button", { name: label }));
  const sheet = screen.getByRole("dialog", { name: "เพิ่มรายการ" });
  const radio = await within(sheet).findByRole("radio", { name: type });
  expect(radio.getAttribute("aria-checked")).toBe("true");
});

it.each(["ออม", "ตั้งเป้าหมายการออม"])("navigates to the savings tab from %s", async (label) => {
  showSummary();
  fireEvent.click(await screen.findByRole("link", { name: label }));
  expect(window.location.pathname).toBe("/app/savings");
  expect(screen.getByRole("link", { name: "การออม" }).getAttribute("aria-current")).toBe("page");
});

it("posts an authenticated export and opens the returned link", async () => {
  const { requests } = showSummary();
  fireEvent.click(await screen.findByRole("button", { name: "ส่งออก CSV" }));
  expect(await screen.findByText(/กำลังเปิดลิงก์ดาวน์โหลด CSV/)).toBeTruthy();
  const [, init] = requests.mock.calls.find(([path]) => path === "/api/me/export")!;
  expect(init?.method).toBe("POST");
  expect(new Headers(init?.headers).get("Authorization")).toBe("Bearer test-token");
  expect(JSON.parse(String(init?.body))).toEqual({});
  expect(openExternalUrl).toHaveBeenCalledExactlyOnceWith(exportUrl);
});

it("does not offer export in preview", async () => {
  mode.preview = true;
  showSummary();
  expect(await screen.findByRole("region", { name: "ทางลัด" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "ส่งออก CSV" })).toBeNull();
});

it("hides the complete checklist and remembers it across remounts after the streak lapses", async () => {
  expect(ready.checklist.complete).toBe(true);
  const mounted = showSummary(ready);
  await screen.findByText(`บันทึกต่อเนื่อง ${ready.streak.days} วัน`);
  await waitFor(() => expect(localStorage.getItem(storageKey)).toBe("1"));
  expect(screen.queryByRole("region", { name: "เริ่มต้นกับหมูตุ๋น" })).toBeNull();
  mounted.unmount();
  showSummary({ ...empty, greeting: "สวัสดีหลังสตรีคขาด" });
  await screen.findByRole("heading", { name: "สวัสดีหลังสตรีคขาด" });
  expect(screen.queryByRole("region", { name: "เริ่มต้นกับหมูตุ๋น" })).toBeNull();
});

it("shows the greeting and checklist progress, but no advice or streak for an empty account", async () => {
  showSummary();
  expect(await screen.findByRole("heading", { name: empty.greeting })).toBeTruthy();
  const checklist = screen.getByRole("region", { name: "เริ่มต้นกับหมูตุ๋น" });
  expect(within(checklist).getByText("0/3")).toBeTruthy();
  expect(within(checklist).getAllByRole("listitem")).toHaveLength(3);
  expect(screen.queryByRole("region", { name: "หมูตุ๋นแนะนำ" })).toBeNull();
  expect(screen.queryByText(/บันทึกต่อเนื่อง/)).toBeNull();
});

it("shows at most two pieces of advice in API order", async () => {
  showSummary({ ...empty, advice: ["ข้อแรก", "ข้อสอง", "ข้อสาม"] });
  const advice = await screen.findByRole("region", { name: "หมูตุ๋นแนะนำ" });
  expect(within(advice).getAllByRole("listitem").map((item) => item.textContent)).toEqual(["ข้อแรก", "ข้อสอง"]);
});

it.each([
  ["17383.50", "+฿17,383.50", ["bg-income-soft", "text-income-ink"]],
  ["-10.50", "ติดลบ −฿10.50", ["bg-expense-soft", "text-expense-ink"]],
  ["0.00", "+฿0.00", []],
])("colours this month's balance %s by its sign", async (balance, shown, colours) => {
  window.history.replaceState({}, "", "/app/summary");
  vi.stubGlobal("fetch", vi.fn(async (path: string) => {
    const body = previewRead(path) as object;
    return Response.json(path === "/api/me/summary" ? { ...body, balance_baht: balance } : body);
  }));
  render(<App />);
  const amount = (await screen.findByText("คงเหลือเดือนนี้")).closest("section")!.querySelector("p.\\@container > span")!;
  expect(amount.textContent).toBe(shown);
  expect([...amount.classList].filter((name) => /(income|expense)/.test(name)).sort()).toEqual([...colours].sort());
});
