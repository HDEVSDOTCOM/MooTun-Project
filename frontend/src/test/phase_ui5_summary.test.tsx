import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
import type { DailyAnalytics } from "../api";
import { previewRead } from "../dev/fixtures";
import type { PreviewScenario } from "../dev/mode";

vi.mock("../dev/mode", () => ({ previewMode: false, previewSheet: "" }));
vi.mock("../liff", () => ({
  initLiff: vi.fn(async () => {}), idToken: () => "test-token", isInitialized: () => true,
  login: vi.fn(), tripFundUrl: () => null, canSendToChat: () => false,
}));
vi.mock("react-chartjs-2", () => ({ Bar: () => <canvas />, Line: () => <canvas /> }));

const DAILY = "/api/me/analytics/daily?month=2026-12";
const daily = previewRead(DAILY) as DailyAnalytics;
let reads: string[];

type Answer = (path: string) => Response | Promise<Response> | null;
function start(scenario: PreviewScenario = "full", over: Answer = () => null) {
  window.history.replaceState({}, "", "/app/summary");
  vi.stubGlobal("fetch", vi.fn(async (path: string) => {
    reads.push(path);
    return over(path) ?? Response.json(previewRead(path, scenario));
  }));
  render(<App />);
}
const compared = (comparison: Partial<DailyAnalytics["comparison"]>): Answer => (path) =>
  path === DAILY ? Response.json({ ...daily, comparison: { ...daily.comparison, ...comparison } }) : null;
const hero = async () => (await screen.findByText("สุทธิเดือนนี้")).closest("section")!;

beforeEach(() => {
  localStorage.removeItem("mootun:checklist-done");
  reads = [];
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
});

it.each([
  ["full", ["ธ.ค. 2569", "สวัสดีตอนบ่าย", "หมูตุ๋นแนะนำ", "ทางลัด", "รายการล่าสุด", "รายจ่ายตามหมวด", "บัญชี"]],
  ["new", ["ธ.ค. 2569", "สวัสดีตอนบ่าย", "เริ่มต้นกับหมูตุ๋น", "ทางลัด", "รายการล่าสุด", "รายจ่ายตามหมวด", "บัญชี"]],
] as const)("puts the answer first, then the blocks in their order (%s)", async (scenario, order) => {
  start(scenario);
  await screen.findByText(order[2]);
  await waitFor(() => expect(document.querySelector("main [aria-busy]")).toBeNull());
  const titles = [...document.querySelectorAll("main h2, main h3")].map((node) => node.textContent);
  expect(titles).toEqual(order);
});

it("says that the net is income less spending, not money in the bank", async () => {
  start();
  expect((await hero()).textContent).toContain("19 รายการ · รายรับลบรายจ่าย ไม่ใช่เงินในธนาคาร");
  expect(document.querySelector("main")!.textContent).not.toContain("คงเหลือ");
});

it.each([
  ["more", {}, "ถึงวันนี้ใช้มากกว่าเดือนก่อน ฿2,692.25"],
  ["less", { direction: "less", difference_baht: "12.34" }, "ถึงวันนี้ใช้น้อยกว่าเดือนก่อน ฿12.34"],
  ["same", { direction: "same", difference_baht: "0.00" }, "ถึงวันนี้ใช้เท่ากับเดือนก่อน"],
  ["empty", { direction: "same", difference_baht: "0.00", current_expense_baht: "0.00", previous_expense_baht: "0.00" },
    "ยังไม่มีรายจ่ายให้เปรียบเทียบ"],
] as const)("compares spending with last month in one line: %s", async (_, comparison, line) => {
  start("full", compared(comparison));
  await screen.findByText((_text, node) => node?.tagName === "P" && node.textContent === line);
  expect((await hero()).textContent).toContain(line);
  expect(reads.filter((path) => path.includes("/analytics/daily"))).toEqual([DAILY]);
});

it("holds the line's place while it is read, and does without it when that fails", async () => {
  let answer!: (response: Response) => void;
  start("full", (path) => path === DAILY ? new Promise<Response>((resolve) => { answer = resolve; }) : null);
  const card = await hero();
  const before = card.querySelectorAll("p").length;
  expect(card.querySelectorAll(".animate-pulse")).toHaveLength(1);
  expect(card.getAttribute("aria-busy")).toBe("true");
  // The read starts in an effect, which a busy machine can run a moment after the card is there.
  await waitFor(() => expect(answer).toBeTypeOf("function"));
  await act(async () => answer(Response.json({ code: "DATA_UNAVAILABLE" }, { status: 503 })));
  await waitFor(() => expect(card.querySelector(".animate-pulse")).toBeNull());
  await waitFor(() => expect(document.querySelector("main [aria-busy]")).toBeNull());
  expect(card.querySelectorAll("p")).toHaveLength(before - 1);
  expect(card.textContent).toContain("+฿17,383.50");
  expect(card.textContent).not.toContain("เดือนก่อน");
  expect(screen.queryByRole("alert")).toBeNull();
});

it("links the tips to วิเคราะห์, whatever they say, with a pig of their own", async () => {
  start();
  const tips = await screen.findByRole("region", { name: "หมูตุ๋นแนะนำ" });
  const pose = (root: Element) => root.querySelector("img")!.getAttribute("src");
  expect(pose(tips.parentElement!)).not.toBe(pose(await hero()));
  fireEvent.click(within(tips).getByRole("link", { name: "ดูหน้าวิเคราะห์" }));
  expect(window.location.pathname + window.location.search).toBe("/app/analysis");
});
