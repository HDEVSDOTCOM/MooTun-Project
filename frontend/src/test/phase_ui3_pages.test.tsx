import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
import type { EditBody, Savings as SavingsData, TransactionItem } from "../api";
import { previewRead } from "../dev/fixtures";
import { fromSatang, toSatang } from "../money";

vi.mock("../dev/mode", () => ({ previewMode: false, previewSheet: "" }));
vi.mock("../liff", () => ({
  initLiff: vi.fn(async () => {}), idToken: () => "test-token", isInitialized: () => true,
  login: vi.fn(), tripFundUrl: () => null, canSendToChat: () => false,
}));
vi.mock("react-chartjs-2", () => ({ Bar: () => <canvas />, Line: () => <canvas /> }));

const DECEMBER = "/api/me/analytics/categories?month=2026-12";
const ROW = { name: "ข้าวกะเพราไข่ดาว", before: "65.50", after: "99.00" };

// A small server: December's answers follow the writes, and reads wait while `held` is set.
let reads: string[];
let bodies: Record<string, unknown>[];
let held: (() => void)[] | null;
let edited: number | null; // satang the row gained, or null before any write
let saved: number; // satang added to the goal

function answer(path: string): unknown {
  const data = JSON.parse(JSON.stringify(previewRead(path)));
  if (path === "/api/me/savings") {
    const goal = (data as SavingsData).goal!;
    return { ...data, goal: { ...goal, saved_baht: fromSatang(toSatang(goal.saved_baht) + saved), remaining_baht: fromSatang(toSatang(goal.remaining_baht) - saved) } };
  }
  if (edited === null) return data;
  const move = (value: string, by: number) => fromSatang(toSatang(value) + by);
  if (path === "/api/me/summary") {
    return { ...data, expense_baht: move(data.expense_baht, edited), balance_baht: move(data.balance_baht, -edited) };
  }
  if (path === `${DECEMBER}&type=expense`) return { ...data, total_baht: move(data.total_baht, edited) };
  if (Array.isArray(data.items) && path.startsWith("/api/me/transactions")) {
    const amount = move(ROW.before, edited);
    return { ...data, items: (data.items as TransactionItem[]).flatMap((item) =>
      item.description !== ROW.name ? [item] : toSatang(amount) === 0 ? [] : [{ ...item, amount_baht: amount }]) };
  }
  return data;
}

async function server(path: string, init?: RequestInit): Promise<Response> {
  if (init?.method) {
    const body = init.body ? JSON.parse(String(init.body)) : {};
    bodies.push(body);
    if (path === "/api/me/savings/progress") {
      saved += toSatang(`${body.amount_baht}.00`);
      return Response.json(answer("/api/me/savings"));
    }
    if (init.method === "DELETE") {
      edited = -toSatang(ROW.before);
      return new Response(null, { status: 204 });
    }
    if (init.method === "PATCH" && path.startsWith("/api/me/transactions/")) {
      edited = toSatang(`${(body as unknown as EditBody).amount_baht}.00`) - toSatang(ROW.before);
    }
    return Response.json({ id: 1 });
  }
  reads.push(path);
  if (held) await new Promise<void>((resolve) => held!.push(resolve));
  return Response.json(answer(path));
}

async function release() {
  const waiting = held ?? [];
  held = null;
  await act(async () => { waiting.forEach((resolve) => resolve()); });
}

const skeletons = () => document.querySelectorAll("main .animate-pulse").length;
const text = () => document.querySelector("main")!.textContent!;
const button = (name: string | RegExp) => screen.getByRole("button", { name });

async function start(path: string) {
  window.history.replaceState({}, "", `/app${path}`);
  render(<App />);
  await waitFor(() => {
    expect(document.querySelector("main .space-y-6, main .space-y-5")).toBeTruthy();
    expect(skeletons()).toBe(0);
    expect(document.querySelector("main [aria-busy]")).toBeNull();
  });
  reads = [];
}

beforeEach(() => {
  localStorage.removeItem("mootun:checklist-done"); // The full fixture completes it.
  reads = [];
  bodies = [];
  held = null;
  edited = null;
  saved = 0;
  vi.stubGlobal("fetch", vi.fn(server));
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
});

const SUMMARY_READS = ["/api/me/accounts", "/api/me/analytics/daily?month=2026-12", "/api/me/insights", "/api/me/summary", "/api/me/transactions/recent", `${DECEMBER}&type=expense`];
const LIST_READS = ["/api/me/accounts", "/api/me/summary", "/api/me/transactions?month=2026-12", `${DECEMBER}&type=expense`, `${DECEMBER}&type=income`];

it.each([
  ["edit", "/summary", SUMMARY_READS, "฿11,116.50", "฿11,150.00"],
  ["delete", "/summary", SUMMARY_READS, "฿11,116.50", "฿11,051.00"],
  ["edit", "/transactions", LIST_READS, "฿11,116.50", "฿11,150.00"],
  ["delete", "/transactions", LIST_READS, "฿11,116.50", "฿11,051.00"],
])("after an %s on %s reads each once and keeps the old numbers until the new ones", async (action, tab, expected, before, after) => {
  await start(tab);
  expect(text()).toContain(before);
  const card = screen.getByText(ROW.name).closest("section")!;

  fireEvent.click(screen.getByText(ROW.name).closest("button")!);
  const sheet = screen.getByRole("dialog", { name: "แก้ไขรายการ" });
  const amount = await within(sheet).findByLabelText("จำนวนเงิน");
  if (action === "edit") {
    fireEvent.change(amount, { target: { value: "99" } });
    fireEvent.click(within(sheet).getByRole("button", { name: "บันทึก" }));
  } else {
    fireEvent.click(within(sheet).getByRole("button", { name: "ลบรายการนี้" }));
    await new Promise((resolve) => setTimeout(resolve, 450));
    fireEvent.click(within(sheet).getByRole("button", { name: "แตะอีกครั้งเพื่อลบ" }));
  }
  await waitFor(() => expect(edited).not.toBeNull());
  reads = [];
  held = [];
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull(), { timeout: 3000 });

  // The reads start in an effect, which can run after the sheet is gone from the screen.
  await waitFor(() => expect([...reads].sort()).toEqual([...expected].sort()));
  expect(text()).toContain(before);
  expect(text()).not.toContain(after);
  expect(skeletons()).toBe(0);
  expect(card.isConnected).toBe(true);
  expect(card.getAttribute("aria-busy")).toBe("true");

  await release();
  await waitFor(() => expect(text()).toContain(after));
  expect(text()).not.toContain(before);
  expect(card.isConnected).toBe(true);
  expect(document.querySelector("main [aria-busy]")).toBeNull();
  expect(reads).toHaveLength(expected.length);
});

it("shows an error instead of the old totals when the summary cannot be read after a save", async () => {
  await start("/summary");
  const hero = () => screen.queryByText("สุทธิเดือนนี้")?.closest("section") ?? null;
  expect(hero()!.textContent).toContain("฿17,383.50");
  fireEvent.click(screen.getByText(ROW.name).closest("button")!);
  const sheet = screen.getByRole("dialog", { name: "แก้ไขรายการ" });
  fireEvent.change(await within(sheet).findByLabelText("จำนวนเงิน"), { target: { value: "99" } });
  let down = true;
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => down && path === "/api/me/summary"
    ? Response.json({ code: "DATA_UNAVAILABLE" }, { status: 503 }) : server(path, init)));
  fireEvent.click(within(sheet).getByRole("button", { name: "บันทึก" }));
  const alert = await screen.findByRole("alert", undefined, { timeout: 3000 });
  expect(hero()).toBeNull();
  expect(text()).not.toContain("฿17,383.50");

  down = false;
  fireEvent.click(within(alert).getByRole("button", { name: "ลองอีกครั้ง" }));
  await waitFor(() => expect(hero()?.textContent).toContain("฿17,350.00"));
  expect(screen.queryByRole("alert")).toBeNull();
});

it("keeps the goal card and the form in place while added savings load", async () => {
  await start("/savings");
  const card = screen.getByRole("heading", { name: "เงินเก็บไปเที่ยวเชียงใหม่" }).closest("section")!;
  const bar = screen.getByRole("progressbar");
  const amount = screen.getByLabelText<HTMLInputElement>("จำนวนเงินที่ต้องการออม (บาท)");
  held = [];
  fireEvent.change(amount, { target: { value: "100" } });
  fireEvent.click(button("เพิ่มเงินออม"));
  await screen.findByText("เพิ่มเงินออมเรียบร้อยแล้ว");

  await waitFor(() => expect(reads).toEqual(["/api/me/savings"]));
  expect(text()).toContain("฿4,650.50");
  expect(skeletons()).toBe(0);
  expect(card.getAttribute("aria-busy")).toBe("true");
  await release();
  await waitFor(() => expect(text()).toContain("฿4,750.50"));
  expect(screen.getByRole("heading", { name: "เงินเก็บไปเที่ยวเชียงใหม่" }).closest("section")).toBe(card);
  expect(screen.getByRole("progressbar")).toBe(bar);
  expect(screen.getByLabelText("จำนวนเงินที่ต้องการออม (บาท)")).toBe(amount);
  expect(card.hasAttribute("aria-busy")).toBe(false);
  expect(bodies).toHaveLength(1);
});

it("holds the goal form back until the goal just saved has been read", async () => {
  await start("/savings");
  fireEvent.click(button("แก้ไขเป้าหมาย"));
  held = [];
  fireEvent.click(button("บันทึกเป้าหมาย"));
  await screen.findByText("อัปเดตเป้าหมายการออมเรียบร้อยแล้ว");
  fireEvent.click(button("แก้ไขเป้าหมาย"));
  const form = screen.getByLabelText("ชื่อเป้าหมาย").closest("form")!;
  expect(form.parentElement!.hasAttribute("inert")).toBe(true);
  await release();
  await waitFor(() => expect(form.parentElement!.hasAttribute("inert")).toBe(false));
});

it("reads the accounts once after one is changed in its sheet, with the list still there", async () => {
  await start("/settings");
  fireEvent.click(button("จัดการบัญชี"));
  fireEvent.click(await screen.findByRole("button", { name: /บัตรเครดิต/ }));
  reads = [];
  held = [];
  fireEvent.click(button("บันทึกบัญชี"));
  await screen.findByText("บันทึกบัญชีเรียบร้อยแล้ว");
  // Still the old rows, so none can be opened: its form would send the old values back.
  const list = screen.getByRole("button", { name: /บัตรเครดิต/ }).closest("ul")!;
  expect(list.hasAttribute("inert")).toBe(true);
  expect(list.getAttribute("aria-busy")).toBe("true");
  await release();
  await waitFor(() => expect(list.hasAttribute("inert")).toBe(false));
  expect(list.isConnected).toBe(true);
  expect(reads.filter((path) => path === "/api/me/accounts")).toHaveLength(1);
});

it("never shows a number under a month, filter or range it was not read for", async () => {
  await start("/transactions");
  held = [];
  fireEvent.click(button("เดือนก่อนหน้า"));
  expect(screen.getByText("พ.ย. 2569")).toBeTruthy();
  expect(text()).not.toMatch(/฿/);
  // Back before November answered: December is read again, not taken from before.
  fireEvent.click(button("เดือนถัดไป"));
  expect(text()).not.toMatch(/฿/);
  fireEvent.click(button("เดือนก่อนหน้า"));
  await release();
  await screen.findByText("รองเท้าไปเรียน");
  expect(screen.queryByText(ROW.name)).toBeNull();

  held = [];
  fireEvent.click(within(screen.getByRole("radiogroup", { name: "ประเภทรายการ" })).getByRole("radio", { name: "รายรับ" }));
  expect(screen.queryByText("รองเท้าไปเรียน")).toBeNull();
  expect(text()).toContain("฿10,644.75"); // The month's totals do not follow the filter.
  await release();
  await screen.findByText("รับค่าช่วยจัดงาน");
});

it("keeps the calendar and the comparison card in place while another month loads, without old values", async () => {
  await start("/analysis");
  const comparison = screen.getByRole("heading", { name: "รายจ่ายสะสมเทียบเดือนก่อน" }).closest("section")!;
  const calendar = screen.getByRole("heading", { name: "ปฏิทินรายจ่าย" }).closest("section")!;
  expect(comparison.textContent).toContain("฿11,116.50");
  held = [];
  fireEvent.click(button("เดือนปฏิทินรายจ่าย: เดือนก่อนหน้า"));

  await waitFor(() => expect(reads).toEqual(["/api/me/analytics/daily?month=2026-11"]));
  expect(screen.getByRole("heading", { name: "รายจ่ายสะสมเทียบเดือนก่อน" }).closest("section")).toBe(comparison);
  for (const card of [comparison, calendar]) {
    expect(card.getAttribute("aria-busy")).toBe("true");
    expect(card.textContent).not.toMatch(/฿/);
  }
  expect(comparison.textContent).not.toMatch(/2569/);
  // November's own weeks and blank days, out of reach until they can be used.
  expect(calendar.querySelectorAll("tbody tr")).toHaveLength(5);
  expect(calendar.querySelectorAll("tbody span")).toHaveLength(30);
  expect(within(calendar).queryByRole("table")).toBeNull();

  await release();
  expect(await within(calendar).findAllByRole("button", { name: /พ\.ย\. 2569 รายจ่าย/ })).toHaveLength(30);
  expect(comparison.textContent).toContain("฿10,644.75");
  expect(comparison.isConnected).toBe(true);
});

it("gives the history one placeholder row per month of the chosen range", async () => {
  await start("/analysis");
  const card = screen.getByRole("heading", { name: "ประวัติรายรับรายจ่าย" }).closest("section")!;
  held = [];
  fireEvent.click(screen.getByRole("radio", { name: "12 เดือน" }));
  expect(card.textContent).not.toMatch(/฿/);
  expect(card.querySelectorAll(".h-16")).toHaveLength(12);
  await release();
  // Two months have records; the other ten share one line.
  await waitFor(() => expect(within(card).getAllByRole("listitem")).toHaveLength(3));
  expect(within(card).getByText("ไม่มีรายการ 10 เดือน")).toBeTruthy();
});

// Opens สรุป with the reads after the session's own held back, as its first picture.
async function startHeld(over: (path: string) => object | null) {
  window.history.replaceState({}, "", "/app/summary");
  const asked: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (path: string) => {
    asked.push(path);
    if (path !== "/api/me/summary") await new Promise<void>((resolve) => (held ??= []).push(resolve));
    return Response.json({ ...(answer(path) as object), ...over(path) });
  }));
  render(<App />);
  const region = await screen.findByRole("region", { name: "จากหมูตุ๋น" });
  // The reads start in an effect, which can run after the region is there. One that starts after
  // release() would wait for ever.
  await waitFor(() => expect(asked).toContain("/api/me/insights"));
  return region;
}
const placeholder = (region: HTMLElement) => region.querySelector(":scope section .animate-pulse");
const tips = (advice: string[], complete = false) => (path: string) => path === "/api/me/insights"
  ? { advice, checklist: { items: [{ key: "first_transaction", done: true }, { key: "savings_goal", done: false },
      { key: "three_day_streak", done: false }], done_count: 1, total: 3, complete } } : null;

it("holds the place of the greeting and the tips from the first render", async () => {
  const region = await startHeld(tips(["ข้อแรก"]));
  expect(region.getAttribute("aria-busy")).toBe("true");
  expect(placeholder(region)).toBeTruthy();
  await release();
  await screen.findByText("ข้อแรก");
  expect(screen.getByRole("region", { name: "จากหมูตุ๋น" })).toBe(region);
  expect(placeholder(region)).toBeNull();
  expect(region.hasAttribute("aria-busy")).toBe(false);
});

it("gives the place of the tips up when there is nothing to say", async () => {
  const region = await startHeld(tips([]));
  expect(placeholder(region)).toBeTruthy();
  await release();
  await screen.findByRole("heading", { name: "สวัสดีตอนบ่าย" });
  expect(region.querySelector("section")).toBeNull();
});

it.each([
  [0, false, false], [2, false, false], [2, true, true], [3, false, true],
])("with %i records and finished=%s holds a place for tips: %s", async (count, finished, expected) => {
  if (finished) localStorage.setItem("mootun:checklist-done", "1");
  const region = await startHeld((path) => path === "/api/me/summary" ? { transaction_count: count } : null);
  expect(placeholder(region) !== null).toBe(expected);
  // The checklist's place is held too, unless it was completed on this device.
  expect(document.querySelectorAll("main .h-11.box-content")).toHaveLength(finished ? 0 : 3);
});
