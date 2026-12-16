import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Accounts, Categories, CategoryTotals, Savings } from "../api";

const signal = new AbortController().signal;
const network = vi.fn();

// The switches are read once when the module loads, so each test loads it again under its URL.
async function preview(query: string) {
  window.history.replaceState({}, "", `/app/summary?preview=1${query}`);
  vi.resetModules();
  vi.stubGlobal("fetch", network);
  const api = await import("../api");
  return { ...api, read: <T,>(path: string) => api.getMe<T>(path, "fixture", signal) };
}

afterEach(() => {
  cleanup();
  expect(network).not.toHaveBeenCalled();
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
});

it("holds only what the server accepts in &scenario=worst", async () => {
  const { read } = await preview("&scenario=worst");
  const own = (await read<Categories>("/api/me/categories")).items!.filter((item) => !item.is_default);
  expect(own).toHaveLength(30);
  expect(new Set(own.map((item) => `${item.transaction_type} ${item.name}`)).size).toBe(30);
  expect(Math.max(...own.map((item) => item.name.length))).toBe(40);
  expect(Math.max(...own.map((item) => item.keywords.length))).toBe(20);
  expect(Math.max(...own.flatMap((item) => item.keywords.map((word) => word.length)))).toBeLessThanOrEqual(40);
  const { items } = await read<Accounts>("/api/me/accounts");
  expect(items.filter((item) => item.archived)).toHaveLength(2);
  expect(items[0].balance_baht).toMatch(/^-/);
  expect(Math.max(...items.map((item) => item.name.length))).toBe(40);
  expect((await read<Savings>("/api/me/savings")).goal!.title.length).toBeLessThanOrEqual(200);
  expect((await read<CategoryTotals>("/api/me/analytics/categories?type=expense")).items.length).toBeGreaterThan(20);
});

it("saves accounts and categories in memory with &write=ok", async () => {
  const { sendMe, read } = await preview("&write=ok");
  const account = { name: "กระปุก", kind: "savings" as const, icon: "other", hue: "teal", opening_balance_baht: "-12.5" };
  const body = { ...account, request_id: "a".repeat(32) };
  await sendMe("POST", "/api/me/accounts", "t", body);
  await sendMe("POST", "/api/me/accounts", "t", body);
  const names = async () => (await read<Accounts>("/api/me/accounts")).items.map((item) => `${item.name} ${item.balance_baht}`);
  expect((await names()).filter((name) => name === "กระปุก -12.50")).toHaveLength(1);
  await expect(sendMe("DELETE", "/api/me/accounts/2", "t", { confirm: true })).resolves.toEqual({ archived: true });

  await sendMe("PATCH", "/api/me/categories/1", "t", { name: "ชา", icon: "coffee", hue: "green", keywords: [] });
  expect((await read<Categories>("/api/me/categories")).expense).toContain("ชา");
  await sendMe("DELETE", "/api/me/categories/1", "t", { confirm: true });
  expect((await read<Categories>("/api/me/categories")).expense).not.toContain("ชา");
});

it("fails a write like one without an answer with &write=lost", async () => {
  const { sendMe } = await preview("&write=lost");
  await expect(sendMe("DELETE", "/api/me/transactions/1", "t")).rejects.toBeInstanceOf(TypeError);
});

it.each([
  ["connecting", "กำลังเชื่อมต่อ LINE…"], ["auth", "ต้องยืนยันตัวตน LINE อีกครั้ง"], ["error", "เชื่อมต่อ LINE ไม่สำเร็จ"],
  ["down", "หน้าเว็บไม่พร้อมใช้งานชั่วคราว"], ["hidden", "กลับมาที่หน้านี้"],
])("stays on the %s screen with &screen", async (name, words) => {
  await preview(`&screen=${name}`);
  const { App } = await import("../App");
  render(<App />);
  expect((await screen.findByRole("status")).textContent).toContain(words);
});
