import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { previewRead } from "../dev/fixtures";
import { releaseScroll } from "../scroll";

vi.mock("../dev/mode", () => ({ previewMode: false, previewSheet: "" }));
vi.mock("../liff", () => ({
  initLiff: vi.fn(async () => {}), idToken: () => "test-token", isInitialized: () => true,
  login: vi.fn(), tripFundUrl: () => null, canSendToChat: () => false,
}));
vi.mock("react-chartjs-2", () => ({ Bar: () => <canvas />, Line: () => <canvas /> }));

// jsdom has no layout: the page's position, height and resize notices are all stand-ins.
const page = { y: 0, height: 2000 };
const resizes = new Set<() => void>();
const scrollTo = vi.fn();
const intoView = vi.fn(function (this: HTMLElement) {});
const stored = vi.spyOn(Storage.prototype, "setItem");
let reads: string[];

class FakeResizeObserver {
  constructor(private readonly callback: () => void) {}
  observe() { resizes.add(this.callback); }
  disconnect() { resizes.delete(this.callback); }
}

function grow(height: number) {
  page.height = height;
  act(() => { resizes.forEach((notify) => notify()); });
}

const positions = () => scrollTo.mock.calls.map(([, y]) => y);

function setHidden(value: boolean) {
  Object.defineProperty(document, "hidden", { configurable: true, get: () => value });
}

async function flip(hidden: boolean) {
  setHidden(hidden);
  await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
  // With its pages gone the document is one short card, and the browser is back at its top.
  if (hidden) page.y = 0;
}

beforeEach(() => {
  page.y = 0;
  page.height = 2000;
  reads = [];
  vi.stubGlobal("ResizeObserver", FakeResizeObserver);
  vi.stubGlobal("fetch", vi.fn(async (path: string) => {
    reads.push(path);
    return Response.json(previewRead(path));
  }));
  vi.spyOn(window, "scrollTo").mockImplementation(scrollTo);
  Object.defineProperty(window, "scrollY", { configurable: true, get: () => page.y });
  Object.defineProperty(document.documentElement, "scrollHeight", { configurable: true, get: () => page.height });
  HTMLElement.prototype.scrollIntoView = intoView;
  stored.mockClear();
});

afterEach(() => {
  cleanup();
  releaseScroll();
  setHidden(false);
  resizes.clear();
  scrollTo.mockClear();
  intoView.mockClear();
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
});

function start(path: string) {
  window.history.replaceState({}, "", `/app${path}`);
  render(<App />);
}

const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const tab = (name: string) => fireEvent.click(screen.getByRole("link", { name }));
const filter = (name: string) => within(screen.getByRole("radiogroup", { name: "ประเภทรายการ" })).getByRole("radio", { name });
const checked = (node: HTMLElement) => node.getAttribute("aria-checked");

it("brings the list back with its month, filter and position, and reads it again", async () => {
  start("/transactions");
  await screen.findByText("หนังสือเรียน");
  press("เดือนก่อนหน้า");
  await screen.findByText("รองเท้าไปเรียน");
  fireEvent.click(filter("รายจ่าย"));
  await screen.findByText("อุปกรณ์ทำรายงาน");
  page.y = 640;
  await flip(true);
  expect(screen.queryByText("อุปกรณ์ทำรายงาน")).toBeNull();

  reads = [];
  scrollTo.mockClear();
  await flip(false);
  await screen.findByText("อุปกรณ์ทำรายงาน");
  expect(screen.getByText("พ.ย. 2569")).toBeTruthy();
  expect(checked(filter("รายจ่าย"))).toBe("true");
  expect(reads).toContain("/api/me/transactions?month=2026-11&type=expense");
  expect(reads.some((path) => path.startsWith("/api/me/transactions?month=2026-12"))).toBe(false);
  expect(new Set(positions())).toEqual(new Set([640]));
  // Asked for again as the list grows, until the reader moves the page.
  const before = positions().length;
  grow(2600);
  expect(positions()).toHaveLength(before + 1);
  fireEvent.touchStart(window);
  grow(3000);
  expect(positions()).toHaveLength(before + 1);
  expect(stored).not.toHaveBeenCalled();
});

it("keeps the first position when the app hides again before it got there", async () => {
  start("/transactions");
  await screen.findByText("หนังสือเรียน");
  page.y = 640;
  await flip(true);
  setHidden(false);
  document.dispatchEvent(new Event("visibilitychange")); // still connecting
  await flip(true);
  await flip(false);
  await screen.findByText("หนังสือเรียน");
  expect(positions().at(-1)).toBe(640);
  page.y = 200; // the list is still too short for it
  await flip(true);
  scrollTo.mockClear();
  await flip(false);
  await screen.findByText("หนังสือเรียน");
  expect(positions().at(-1)).toBe(640);
});

it("brings วิเคราะห์ back with its calendar month, history range and category choices", async () => {
  start("/analysis");
  await screen.findByRole("button", { name: /^9 ธ\.ค\. 2569/ });
  press("เดือนปฏิทินรายจ่าย: เดือนก่อนหน้า");
  fireEvent.click(screen.getByRole("radio", { name: "12 เดือน" }));
  press("เดือนก่อนหน้า");
  fireEvent.click(screen.getByRole("radio", { name: "รายรับ" }));
  await waitFor(() => expect(reads).toContain("/api/me/analytics/categories?month=2026-11&type=income"));
  await flip(true);
  reads = [];
  await flip(false);
  await screen.findByRole("button", { name: /^9 พ\.ย\. 2569/ });
  expect(checked(screen.getByRole("radio", { name: "12 เดือน" }))).toBe("true");
  expect(screen.getByRole("heading", { name: "รายรับตามหมวด" })).toBeTruthy();
  expect(reads.filter((path) => path.includes("/analytics/")).sort()).toEqual([
    "/api/me/analytics/categories?month=2026-11&type=income",
    "/api/me/analytics/daily?month=2026-11",
    "/api/me/analytics/daily?month=2026-12", // The hero stays on the current month.
    "/api/me/analytics/monthly?months=12",
  ]);
});

it("starts another visit to the tab afresh", async () => {
  start("/transactions");
  await screen.findByText("หนังสือเรียน");
  press("เดือนก่อนหน้า");
  await screen.findByText("รองเท้าไปเรียน");
  await flip(true);
  await flip(false);
  await screen.findByText("รองเท้าไปเรียน");
  tab("การออม");
  tab("รายการ");
  await screen.findByText("หนังสือเรียน");
  expect(screen.getByText("ธ.ค. 2569")).toBeTruthy();
});

it("lets a linked day win over the month, filter and position left on the tab", async () => {
  start("/transactions");
  await screen.findByText("หนังสือเรียน");
  press("เดือนก่อนหน้า");
  fireEvent.click(filter("รายรับ"));
  await flip(true);
  await flip(false);
  tab("วิเคราะห์");
  fireEvent.click(await screen.findByRole("button", { name: /^9 ธ\.ค\. 2569/ }));
  fireEvent.click(screen.getByRole("link", { name: "ดูรายการวันที่ 9 ธ.ค." }));
  await screen.findByText("หนังสือเรียน");
  expect(checked(filter("ทั้งหมด"))).toBe("true");
  await waitFor(() => expect(intoView).toHaveBeenCalled());

  // Still in the address after hiding, so the day is where the page lands again.
  page.y = 1200;
  await flip(true);
  intoView.mockClear();
  await flip(false);
  await screen.findByText("หนังสือเรียน");
  await waitFor(() => expect(intoView).toHaveBeenCalled());
  expect(intoView.mock.contexts[0]).toBe(document.getElementById("transactions-2026-12-09"));
  const restored = positions().length;
  grow(2800);
  expect(positions()).toHaveLength(restored);
  expect(intoView).toHaveBeenCalledTimes(2);
});

it("puts the page back behind a sheet that is already being used", async () => {
  start("/transactions");
  await screen.findByText("หนังสือเรียน");
  page.y = 640;
  press("เพิ่มรายการ");
  fireEvent.change(await screen.findByLabelText("จำนวนเงิน"), { target: { value: "80" } });
  await flip(true);
  await flip(false);
  const amount = await screen.findByLabelText<HTMLInputElement>("จำนวนเงิน");
  expect(amount.value).toBe("80");
  fireEvent.pointerDown(amount);
  fireEvent.keyDown(amount, { key: "5" });
  scrollTo.mockClear();
  grow(2600);
  expect(positions()).toEqual([640]);
});
