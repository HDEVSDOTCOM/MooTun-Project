import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { previewRead } from "../dev/fixtures";
import { initLiff } from "../liff";

vi.mock("../dev/mode", () => ({ previewMode: false, previewSheet: "" }));
vi.mock("../liff", () => ({
  initLiff: vi.fn(async () => {}),
  idToken: () => "test-token",
  isInitialized: () => true,
  login: vi.fn(),
  tripFundUrl: () => null,
  canSendToChat: () => false,
}));
vi.mock("react-chartjs-2", () => ({ Bar: () => <canvas />, Line: () => <canvas /> }));

const summary = "/api/me/summary";
const month = "/api/me/analytics/categories?month=2026-12";
const category = `${month}&type=expense`;
const list = "/api/me/transactions?month=2026-12";
const newEntry = { id: 101, transaction_type: "expense", amount_baht: "80.00", category: "อาหาร",
  description: "รายการที่เพิ่งบันทึก", occurred_on: "2026-12-13", occurred_time: null, created_at: "2026-12-13T14:32:00+07:00" };
const tabs = [
  { tab: "summary", label: "สรุป", reads: [summary, category, "/api/me/analytics/daily?month=2026-12", "/api/me/transactions/recent", "/api/me/insights", "/api/me/accounts"] },
  { tab: "analysis", label: "วิเคราะห์", reads: ["/api/me/analytics/daily?month=2026-12", "/api/me/analytics/monthly?months=6", category] },
  { tab: "transactions", label: "รายการ", reads: [list, category, `${month}&type=income`, "/api/me/accounts"] },
  { tab: "savings", label: "การออม", reads: ["/api/me/savings"] },
  { tab: "settings", label: "ตั้งค่า", reads: [] },
];

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
  window.history.replaceState({}, "", "/");
});

it.each(tabs)("opens the single nav + on /$tab and refreshes only the visible tab after save", async ({ tab, label, reads }) => {
  window.history.replaceState({}, "", `/app/${tab}`);
  let saved = false;
  const requests = vi.fn(async (path: string, init?: RequestInit) => {
    if (init?.method === "POST" && path === "/api/me/transactions") {
      saved = true;
      return Response.json(newEntry, { status: 201 });
    }
    const fixture = previewRead(path);
    if (saved && path === list) {
      const data = fixture as { items: unknown[] };
      return Response.json({ ...data, items: [newEntry, ...data.items] });
    }
    return Response.json(fixture);
  });
  vi.stubGlobal("fetch", requests);
  render(<App />);

  const add = await screen.findByRole("button", { name: "เพิ่มรายการ" });
  const nav = screen.getByRole("navigation", { name: "เมนูหลัก" });
  expect(screen.getAllByRole("button", { name: "เพิ่มรายการ" })).toEqual([add]);
  expect(within(nav).getByRole("link", { name: label }).getAttribute("aria-current")).toBe("page");
  expect(Array.from(nav.querySelectorAll("a, button"), (node) => node.getAttribute("href") ?? node.getAttribute("aria-label")))
    .toEqual(["/app/summary", "/app/analysis", "เพิ่มรายการ", "/app/transactions", "/app/savings", "/app/settings"]);
  await waitFor(() => {
    for (const path of reads) expect(requests.mock.calls.some(([seen]) => seen === path)).toBe(true);
  });

  fireEvent.click(add);
  const sheet = screen.getByRole("dialog", { name: "เพิ่มรายการ" });
  expect(screen.getAllByRole("dialog")).toEqual([sheet]);
  const amount = await within(sheet).findByLabelText("จำนวนเงิน");
  await waitFor(() => expect((within(sheet).getByLabelText("บัญชี") as HTMLSelectElement).disabled).toBe(false));
  const beforeSave = requests.mock.calls.length;
  fireEvent.change(amount, { target: { value: "80" } });
  fireEvent.click(within(sheet).getByRole("button", { name: "บันทึก" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull(), { timeout: 2500 });
  const sinceSave = () => requests.mock.calls.slice(beforeSave);
  const writes = sinceSave().filter(([, init]) => init?.method === "POST");
  expect(writes).toHaveLength(1);
  expect(writes[0][0]).toBe("/api/me/transactions");
  expect(JSON.parse(String(writes[0][1]?.body))).toMatchObject({ transaction_type: "expense", amount_baht: "80" });
  await waitFor(() => {
    const refreshed = sinceSave().filter(([, init]) => init?.method !== "POST").map(([path]) => path);
    expect(refreshed.sort()).toEqual([...reads].sort());
  });
  expect(initLiff).toHaveBeenCalledOnce();
  expect(window.location.pathname).toBe(`/app/${tab}`);
  if (tab === "transactions") expect(await screen.findByText(newEntry.description)).toBeTruthy();
});
