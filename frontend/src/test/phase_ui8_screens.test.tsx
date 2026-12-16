import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
import type { Accounts, Categories } from "../api";
import { previewRead, previewSheetState } from "../dev/fixtures";
import { forgetStart } from "../routes/Start";

const line = vi.hoisted(() => ({ init: async () => {} }));
vi.mock("../dev/mode", () => ({ previewMode: false, previewSheet: "" }));
vi.mock("../liff", () => ({
  initLiff: () => line.init(), idToken: () => "test-token", isInitialized: () => true,
  login: vi.fn(), tripFundUrl: () => null, canSendToChat: () => false, openExternalUrl: vi.fn(),
}));
vi.mock("react-chartjs-2", () => ({ Bar: () => <canvas />, Line: () => <canvas /> }));

let failing: string[];
let writes: string[];
let reads: (path: string) => unknown;

beforeEach(() => {
  failing = [];
  writes = [];
  reads = (path) => (path === "/api/me/sheet" ? previewSheetState("") : previewRead(path));
  line.init = async () => {};
  forgetStart();
  window.localStorage.clear();
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    if (init?.method) {
      writes.push(`${init.method} ${path}`);
      return Response.json(previewSheetState(init.method === "DELETE" ? "" : "pending"));
    }
    if (failing.includes(path)) return Response.json({ code: "DATA_UNAVAILABLE" }, { status: 503 });
    return Response.json(reads(path));
  }));
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  Element.prototype.scrollIntoView = vi.fn();
});

afterEach(() => {
  cleanup();
  setHidden(false);
  vi.useRealTimers();
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
});

function setHidden(value: boolean) {
  Object.defineProperty(document, "hidden", { configurable: true, get: () => value });
}
async function turn(hidden: boolean) {
  setHidden(hidden);
  await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
}
function start(path: string) {
  window.history.replaceState({}, "", path);
  render(<App />);
}
const tap = async (name: string) => { await act(async () => { fireEvent.click(screen.getByRole("button", { name })); }); };

it("keeps the steps to link a sheet open over the trip to Google Sheets, and not the link", async () => {
  const stored = vi.spyOn(Storage.prototype, "setItem");
  start("/app/settings");
  fireEvent.click(await screen.findByRole("button", { name: "เริ่มเชื่อมชีต" }));
  fireEvent.change(screen.getByLabelText("ลิงก์ของชีต"), { target: { value: "https://docs.google.com/x" } });
  await turn(true);
  await turn(false);
  expect((await screen.findByLabelText("ลิงก์ของชีต") as HTMLInputElement).value).toBe("");
  expect(JSON.stringify(stored.mock.calls)).not.toContain("docs.google.com");

  // Linked, then given up: it starts from the beginning.
  fireEvent.change(screen.getByLabelText("ลิงก์ของชีต"), { target: { value: "https://docs.google.com/x" } });
  await tap("สร้างรหัส");
  await tap("ยกเลิกและเริ่มใหม่");
  expect(await screen.findByRole("button", { name: "เริ่มเชื่อมชีต" })).toBeTruthy();
  expect(writes).toEqual(["POST /api/me/sheet/link", "DELETE /api/me/sheet"]);
});

it.each([
  ["sheets", "/api/me/sheet", "เชื่อม Google Sheets", "เริ่มเชื่อมชีต"],
  ["ai", "/api/me/ai-consent", "ให้ AI ช่วยอ่านข้อความ", "ให้ AI ช่วยอ่านข้อความ"],
])("says that the %s part could not be read, takes its link there, and reads it again", async (section, path, title, ready) => {
  failing = [path];
  start(`/app/settings?section=${section}`);
  const part = (await screen.findByRole("heading", { name: title })).parentElement!;
  expect(within(part).getByRole("alert").textContent).toContain("ข้อมูลไม่พร้อมใช้งานชั่วคราว");
  expect(vi.mocked(Element.prototype.scrollIntoView).mock.contexts).toContain(part);
  failing = [];
  await act(async () => { fireEvent.click(within(part).getByRole("button", { name: "ลองอีกครั้ง" })); });
  expect(await screen.findByRole(section === "ai" ? "switch" : "button", { name: ready })).toBeTruthy();
});

it("says nothing of Google Sheets when it cannot be read and was not offered the last time", async () => {
  window.localStorage.setItem("mootun:sheet-height", "0");
  failing = ["/api/me/sheet"];
  start("/app/settings");
  await screen.findByRole("switch");
  expect(screen.queryByText("เชื่อม Google Sheets")).toBeNull();
});

it.each([
  ["/app/summary", "เพิ่มรายการ", "บันทึก", "จำนวนเงิน"],
  ["/app/transactions?edit=1", null, "บันทึก", "จำนวนเงิน"],
  ["/app/savings", null, "เพิ่มเงินออม", "จำนวนเงินที่ต้องการออม (บาท)"],
])("takes a refused form on %s to its field", async (path, open, save, label) => {
  start(path);
  if (open) fireEvent.click(await screen.findByRole("button", { name: open }));
  const input = await screen.findByLabelText(label) as HTMLInputElement;
  fireEvent.change(input, { target: { value: "" } });
  await act(async () => { (await screen.findByRole("button", { name: save })).focus(); });
  await tap(save);
  expect(document.activeElement).toBe(input);
  expect(document.getElementById(input.getAttribute("aria-describedby")!)!.getAttribute("role")).toBe("alert");
  expect(vi.mocked(Element.prototype.scrollIntoView).mock.contexts).toContain(input);
});

it("goes on from a balance below zero that was not changed, and still refuses a new one", async () => {
  const accounts = previewRead("/api/me/accounts") as Accounts;
  accounts.items[0].opening_balance_baht = "-500.00";
  reads = (path) => (path === "/api/me/accounts" ? accounts : previewRead(path));
  start("/app/start");
  fireEvent.click(await screen.findByRole("button", { name: "ข้าม" }));
  const money = await screen.findByLabelText(/^ยอดเงิน/) as HTMLInputElement;
  expect(money.value).toBe("-500");
  fireEvent.change(money, { target: { value: "-600" } });
  await tap("ถัดไป");
  expect(screen.getByRole("alert").textContent).toContain("ไม่น้อยกว่า 0");
  await tap("ข้าม");
  await tap("ย้อนกลับ");
  await tap("ถัดไป");
  expect(await screen.findByRole("heading", { name: "เป้าหมายการออมแรก" })).toBeTruthy();
  expect(writes).toEqual([]);
});

it("offers a way on when connecting takes too long, and not before", async () => {
  vi.useFakeTimers();
  line.init = () => new Promise(() => {});
  start("/app/summary");
  await act(async () => { await vi.advanceTimersByTimeAsync(7900); });
  expect(screen.queryByRole("button", { name: "ลองอีกครั้ง" })).toBeNull();
  expect(screen.getByRole("status").textContent).toBe("กำลังเชื่อมต่อ LINE…");
  await act(async () => { await vi.advanceTimersByTimeAsync(200); });
  expect(screen.getByRole("status").textContent).toContain("นานกว่าปกติ");
  expect(screen.getByRole("button", { name: "ลองอีกครั้ง" })).toBeTruthy();
});

it("moves through the icons and colours of a category with the arrow keys, one tab stop each", async () => {
  start("/app/settings");
  fireEvent.click(await screen.findByRole("button", { name: /^จัดการหมวดหมู่/ }));
  fireEvent.click(await screen.findByRole("button", { name: "แก้ไขหมวด กาแฟ" }));
  for (const [label, from, to] of [["ไอคอน", "กาแฟ", "สัตว์เลี้ยง"], ["สี", "เหลืองอำพัน", "เทา"]]) {
    const group = screen.getByRole("radiogroup", { name: label });
    const stops = () => within(group).getAllByRole("radio").filter((radio) => radio.tabIndex === 0).map((radio) => radio.getAttribute("aria-label"));
    expect(stops()).toEqual([from]);
    fireEvent.keyDown(within(group).getByRole("radio", { name: from }), { key: "ArrowRight" });
    await waitFor(() => expect(stops()).toEqual([to]));
    expect(document.activeElement).toBe(within(group).getByRole("radio", { name: to, checked: true }));
  }
  await tap("ลบคำ กาแฟ");
  expect(document.activeElement).toBe(screen.getByRole("button", { name: "ลบคำ ลาเต้" }));
  await tap("ลบคำ ลาเต้");
  expect(document.activeElement).toBe(screen.getByLabelText(/^คำที่ใช้จับคู่ \(/));
});

it("goes back to the list of the category's own type after a hide", async () => {
  const categories = structuredClone(previewRead("/api/me/categories")) as Categories;
  categories.income.push("ขายขนม");
  categories.items!.push({ id: 9, name: "ขายขนม", transaction_type: "income", icon: "coffee", hue: "teal", keywords: [], is_default: false });
  reads = (path) => (path === "/api/me/categories" ? categories : previewRead(path));
  start("/app/settings");
  fireEvent.click(await screen.findByRole("button", { name: /^จัดการหมวดหมู่/ }));
  fireEvent.click(await screen.findByRole("radio", { name: "รายรับ" }));
  fireEvent.click(await screen.findByRole("button", { name: "แก้ไขหมวด ขายขนม" }));
  await turn(true);
  await turn(false);
  fireEvent.click(await screen.findByRole("button", { name: "ยกเลิก" }));
  expect(await screen.findByRole("button", { name: "แก้ไขหมวด ขายขนม" })).toBeTruthy();
});
