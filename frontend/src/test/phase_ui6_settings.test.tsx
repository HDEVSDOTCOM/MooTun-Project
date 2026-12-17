import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { previewRead, previewSheetState } from "../dev/fixtures";

vi.mock("../dev/mode", () => ({ previewMode: false, previewSheet: "" }));
vi.mock("../liff", () => ({
  initLiff: vi.fn(async () => {}), idToken: () => "test-token", isInitialized: () => true, openExternalUrl: () => true,
  login: vi.fn(), tripFundUrl: () => null, canSendToChat: () => true, sendChatMessage: async () => true,
}));

// Reads of the paths in `late` wait until release().
let late: string[];
let waiting: (() => void)[];
let writes: string[];

async function server(path: string, init?: RequestInit): Promise<Response> {
  if (init?.method) {
    writes.push(`${init.method} ${path}`);
    if (path === "/api/me/delete-all") {
      return Response.json({ action_id: "a".repeat(32), version: 1, transaction_count: 3, expires_at: "2026-12-13T12:02:00+07:00" });
    }
    return new Response(null, { status: 204 });
  }
  if (late.includes(path)) await new Promise<void>((resolve) => waiting.push(resolve));
  return Response.json(path === "/api/me/sheet" ? previewSheetState("") : previewRead(path));
}

async function open(search = "") {
  window.history.replaceState({}, "", `/app/settings${search}`);
  render(<App />);
  await screen.findByRole("heading", { level: 2, name: "บัญชีและหมวดหมู่" });
}
const release = () => act(async () => { waiting.splice(0).forEach((resolve) => resolve()); });
const group = (name: string) => within(screen.getByRole("region", { name }));
const details = (label: string) => screen.getByText(label).closest("details")!;

let landed: string[];
beforeEach(() => {
  localStorage.removeItem("mootun:sheet-height");
  late = [];
  waiting = [];
  writes = [];
  landed = [];
  vi.stubGlobal("fetch", vi.fn(server));
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  Element.prototype.scrollIntoView = function (this: Element) { landed.push(this.querySelector("h3")?.textContent ?? ""); };
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
});

it("groups the settings in the owner's order, with deleting everything last and apart", async () => {
  await open();
  await screen.findByRole("switch");
  expect(screen.getAllByRole("heading", { level: 2 }).map((heading) => heading.textContent)).toEqual([
    "บัญชีและหมวดหมู่", "การแสดงผล", "ข้อมูลและการเชื่อมต่อ", "ช่วยเหลือ", "ความเป็นส่วนตัว", "ลบข้อมูลทั้งหมด",
  ]);
});

it("still reaches every function by its name", async () => {
  await open();
  await screen.findByRole("switch");
  await screen.findByRole("button", { name: "เริ่มเชื่อมชีต" });
  const lists = group("บัญชีและหมวดหมู่");
  for (const name of ["จัดการบัญชี", "จัดการหมวดหมู่", "ล้างคำที่จำไว้"]) expect(lists.getByRole("button", { name })).toBeTruthy();
  expect(group("การแสดงผล").getByRole("radiogroup", { name: "ธีม" })).toBeTruthy();
  const data = group("ข้อมูลและการเชื่อมต่อ");
  for (const name of ["เริ่มเชื่อมชีต", "ดาวน์โหลด CSV"]) expect(data.getByRole("button", { name })).toBeTruthy();
  expect(data.getByRole("switch", { name: "ให้ AI ช่วยอ่านข้อความ" })).toBeTruthy();
  const help = group("ช่วยเหลือ");
  for (const name of ["แจ้งปัญหา", "ส่งข้อเสนอแนะ"]) expect(help.getByRole("button", { name })).toBeTruthy();
  expect(help.getByRole("radiogroup", { name: "คะแนนความพึงพอใจ" })).toBeTruthy();
  expect(details("คำสั่งในแชต").querySelectorAll("li")).toHaveLength(17);
  expect(details("การใช้และจัดเก็บข้อมูลของคุณ").querySelectorAll("li")).toHaveLength(5);
  // Pilot statistics (pilot_metrics.py) may be on, so the privacy text must say so.
  expect(details("การใช้และจัดเก็บข้อมูลของคุณ").textContent).toContain("อาจเก็บสถิติการใช้งาน");
  expect(screen.getByRole("button", { name: "ลบข้อมูลทั้งหมด" })).toBeTruthy();
});

it("keeps what the AI sends, the free-tier notice and the provider in view before the switch", async () => {
  await open();
  const toggle = await screen.findByRole("switch");
  for (const text of [/ให้บริการ AI ภายนอก/, /ตอนนี้เป็นบริการแบบฟรี/, /ผู้ให้บริการ: /]) {
    const line = screen.getByText(text);
    expect(line.closest("details")).toBeNull();
    expect(line.compareDocumentPosition(toggle) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  }
});

it.each([
  ["ai", "/api/me/ai-consent", "ให้ AI ช่วยอ่านข้อความ"],
  ["sheets", "/api/me/sheet", "เชื่อม Google Sheets"],
])("lands on ?section=%s once its late data is there", async (section, path, title) => {
  late = [path];
  await open(`?section=${section}`);
  await waitFor(() => expect(waiting).toHaveLength(1));
  expect(landed).toEqual([]);
  await release();
  await waitFor(() => expect(landed).toEqual([title]));
  expect(screen.getByRole("heading", { level: 3, name: title }).closest("details")).toBeNull();
});

it.each([
  ["30.81", "30.81rem"], // As tall as the last time.
  ["0", null], // The server had no such part.
  ["secret", ""], // Not a height: the usual place.
])("holds the late Google Sheets place for a remembered %s", async (stored, height) => {
  localStorage.setItem("mootun:sheet-height", stored);
  late = ["/api/me/sheet"];
  await open();
  const first = screen.getByRole("button", { name: "ดาวน์โหลด CSV" }).parentElement!.previousElementSibling;
  expect(first ? (first as HTMLElement).style.height : null).toBe(height);
});

it("remembers only the height of the Google Sheets part", async () => {
  const measured = vi.spyOn(HTMLElement.prototype, "offsetHeight", "get").mockReturnValue(493);
  await open();
  await screen.findByRole("button", { name: "เริ่มเชื่อมชีต" });
  await waitFor(() => expect(localStorage.getItem("mootun:sheet-height")).toBe("30.81"));
  measured.mockRestore();
});

it("folds the commands and the privacy text, closed at first, behind a native summary", async () => {
  await open();
  for (const label of ["คำสั่งในแชต", "การใช้และจัดเก็บข้อมูลของคุณ"]) {
    const fold = details(label);
    const summary = fold.querySelector("summary")!;
    expect(fold.open).toBe(false);
    // Native, so the browser itself puts it in the tab order and opens it with Enter or Space,
    // which it turns into this click.
    expect(summary.parentElement).toBe(fold);
    expect(summary.hasAttribute("tabindex")).toBe(false);
    summary.focus();
    expect(document.activeElement).toBe(summary);
    fireEvent.click(summary);
    await waitFor(() => expect(fold.open).toBe(true));
  }
});

it("keeps half-filled forms and the delete request while a group folds, and cancels it on leaving", async () => {
  await open();
  fireEvent.change(screen.getByLabelText("ข้อเสนอแนะเพิ่มเติม (ไม่บังคับ)"), { target: { value: "ใช้ง่าย" } });
  fireEvent.click(screen.getByRole("button", { name: "แจ้งปัญหา" }));
  fireEvent.change(screen.getByLabelText("รายละเอียดปัญหา"), { target: { value: "หน้าค้าง" } });
  fireEvent.click(screen.getByRole("button", { name: "ลบข้อมูลทั้งหมด" }));
  const confirm = await screen.findByRole("button", { name: "ยืนยันลบข้อมูลทั้งหมด" });

  for (const label of ["คำสั่งในแชต", "การใช้และจัดเก็บข้อมูลของคุณ", "คำสั่งในแชต"]) {
    await act(async () => { fireEvent.click(screen.getByText(label)); });
  }
  // Its own fold: what was typed is there again when it opens.
  fireEvent.click(screen.getByRole("button", { name: "แจ้งปัญหา" }));
  fireEvent.click(screen.getByRole("button", { name: "แจ้งปัญหา" }));
  expect(screen.getByLabelText<HTMLTextAreaElement>("รายละเอียดปัญหา").value).toBe("หน้าค้าง");
  expect(screen.getByLabelText<HTMLTextAreaElement>("ข้อเสนอแนะเพิ่มเติม (ไม่บังคับ)").value).toBe("ใช้ง่าย");
  expect(confirm.isConnected).toBe(true);
  expect(writes).toEqual(["POST /api/me/delete-all"]);

  fireEvent.click(screen.getByRole("link", { name: "การออม" }));
  await waitFor(() => expect(writes).toEqual(["POST /api/me/delete-all", "POST /api/me/delete-all/cancel"]));
});
