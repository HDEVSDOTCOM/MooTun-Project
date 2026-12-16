import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
import type { DailyAnalytics } from "../api";
import { previewRead } from "../dev/fixtures";
import type { PreviewScenario } from "../dev/mode";
import { releaseScroll } from "../scroll";
import { amountText } from "./amount_text";

vi.mock("../dev/mode", () => ({ previewMode: false, previewSheet: "" }));
vi.mock("../liff", () => ({
  initLiff: vi.fn(async () => {}), idToken: () => "test-token", isInitialized: () => true,
  login: vi.fn(), tripFundUrl: () => null, canSendToChat: () => false,
}));
vi.mock("react-chartjs-2", () => ({ Bar: () => <canvas />, Line: () => <canvas /> }));

const DECEMBER = "/api/me/analytics/daily?month=2026-12";
const NOVEMBER = "/api/me/analytics/daily?month=2026-11";
const daily = previewRead(DECEMBER) as DailyAnalytics;
const intoView = vi.fn(function (this: HTMLElement, _options?: ScrollIntoViewOptions) {});
let reads: string[];

type Answer = (path: string) => Response | Promise<Response> | null;
async function start(path = "/analysis", scenario: PreviewScenario = "full", over: Answer = () => null) {
  window.history.replaceState({}, "", `/app${path}`);
  vi.stubGlobal("fetch", vi.fn(async (resource: string) => {
    reads.push(resource);
    return over(resource) ?? Response.json(previewRead(resource, scenario));
  }));
  render(<App />);
  await screen.findByRole("heading", { name: "ประวัติรายรับรายจ่าย" });
}
const compared = (comparison: Partial<DailyAnalytics["comparison"]>): Answer => (path) =>
  path === DECEMBER ? Response.json({ ...daily, comparison: { ...daily.comparison, ...comparison } }) : null;
const hero = () => screen.getByText("รายจ่ายเดือนนี้จนถึงวันนี้").closest("section")!;
const settled = () => waitFor(() => expect(document.querySelector("main [aria-busy]")).toBeNull());
const dailyReads = () => reads.filter((path) => path.includes("/analytics/daily"));
const month = (name: string) => screen.getByRole("button", { name: `เดือนปฏิทินรายจ่าย: ${name}` });

const before = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollIntoView");
beforeEach(() => {
  reads = [];
  Object.defineProperty(HTMLElement.prototype, "scrollIntoView", { configurable: true, value: intoView });
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
});
afterEach(() => {
  cleanup();
  releaseScroll();
  vi.clearAllMocks();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  if (before) Object.defineProperty(HTMLElement.prototype, "scrollIntoView", before);
  else Reflect.deleteProperty(HTMLElement.prototype, "scrollIntoView");
  window.history.replaceState({}, "", "/");
});

it.each([
  ["more", {}, "−฿11,116.50", "ถึงวันนี้ใช้มากกว่าเดือนก่อน ฿2,692.25"],
  ["less", { direction: "less", difference_baht: "12.34" }, "−฿11,116.50", "ถึงวันนี้ใช้น้อยกว่าเดือนก่อน ฿12.34"],
  ["same", { direction: "same", difference_baht: "0.00" }, "−฿11,116.50", "ถึงวันนี้ใช้เท่ากับเดือนก่อน"],
] as const)("opens with this month's spending and the comparison: %s", async (_, comparison, amount, line) => {
  await start("/analysis", "full", compared(comparison));
  await settled();
  expect(document.querySelector("main .space-y-6")!.firstElementChild).toBe(hero());
  expect(within(hero()).getByRole("heading", { name: "ธ.ค. 2569" })).toBeTruthy();
  expect(within(hero()).getByText(amountText(amount))).toBeTruthy();
  expect([...hero().querySelectorAll("p")].map((node) => node.textContent)).toContain(line);
});

it("stays calm without any spending: words, not a red zero", async () => {
  await start("/analysis", "empty");
  await settled();
  expect(within(hero()).getByText("ยังไม่มีรายจ่าย")).toBeTruthy();
  expect(within(hero()).getByText("เมื่อบันทึกรายจ่าย ระบบจะเทียบกับเดือนก่อน")).toBeTruthy();
  expect(hero().textContent).not.toMatch(/฿/);
});

it("still compares when only last month has spending", async () => {
  await start("/analysis", "full", compared({ direction: "less", current_expense_baht: "0.00", difference_baht: "8424.25" }));
  await settled();
  expect(within(hero()).getByText("ยังไม่มีรายจ่าย")).toBeTruthy();
  expect(hero().textContent).toContain("ถึงวันนี้ใช้น้อยกว่าเดือนก่อน ฿8,424.25");
});

it("shows an error and no amount when the month cannot be read, and reads it once for a retry", async () => {
  let down = true;
  await start("/analysis", "full", (path) =>
    down && path === DECEMBER ? Response.json({ code: "DATA_UNAVAILABLE" }, { status: 503 }) : null);
  await waitFor(() => expect(screen.getAllByRole("alert")).toHaveLength(2)); // The hero and the calendar share it.
  expect(screen.queryByText("รายจ่ายเดือนนี้จนถึงวันนี้")).toBeNull();
  down = false;
  reads = [];
  fireEvent.click(within(screen.getAllByRole("alert")[0]).getByRole("button", { name: "ลองอีกครั้ง" }));
  await waitFor(() => expect(hero().textContent).toContain("฿11,116.50"));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(dailyReads()).toEqual([DECEMBER]);
});

it("reads each month once: the calendar shares the hero's, and the hero stays on this month", async () => {
  await start();
  await settled();
  expect(dailyReads()).toEqual([DECEMBER]);

  let answer!: () => void;
  const fetcher = globalThis.fetch;
  vi.stubGlobal("fetch", vi.fn(async (path: string) => {
    if (path === NOVEMBER) await new Promise<void>((resolve) => { answer = resolve; });
    return fetcher(path);
  }));
  fireEvent.click(month("เดือนก่อนหน้า"));
  expect(hero().hasAttribute("aria-busy")).toBe(false);
  await waitFor(() => expect(answer).toBeTruthy());
  await act(async () => answer());
  await screen.findByRole("button", { name: /^9 พ\.ย\. 2569/ });
  expect(dailyReads()).toEqual([DECEMBER, NOVEMBER]);
  expect(hero().textContent).toContain("ธ.ค. 2569");
  expect(hero().textContent).toContain("฿11,116.50");

  // Back to this month: it is still there, so nothing is read and nothing goes blank.
  fireEvent.click(month("เดือนถัดไป"));
  expect(screen.getByRole("button", { name: /^9 ธ\.ค\. 2569/ })).toBeTruthy();
  await settled();
  expect(dailyReads()).toEqual([DECEMBER, NOVEMBER]);
});

it("brings the categories into view for the rich menu's หมวด/งบ link, and only for it", async () => {
  await start("/analysis?section=categories");
  await waitFor(() => expect(intoView).toHaveBeenCalled());
  expect(intoView.mock.calls[0][0]).toEqual({ block: "start" });
  const target = intoView.mock.contexts[0] as HTMLElement;
  expect(within(target).getByRole("heading", { name: "รายจ่ายตามหมวด" })).toBeTruthy();
  expect(target.previousElementSibling?.tagName).toBe("SECTION"); // The hero is right above it.
  cleanup();
  intoView.mockClear();
  await start("/analysis");
  await settled();
  expect(intoView).not.toHaveBeenCalled();
});
