import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { App } from "../App";
import type { DailyAnalytics } from "../api";
import { CumulativeChart } from "../components/CumulativeChart";
import { previewRead } from "../dev/fixtures";
import type { PreviewScenario } from "../dev/mode";
import { amountText } from "./amount_text";

vi.mock("../dev/mode", () => ({ previewMode: false, previewSheet: "" }));
vi.mock("../liff", () => ({
  initLiff: vi.fn(async () => {}), idToken: () => "test-token", isInitialized: () => true,
  login: vi.fn(), tripFundUrl: () => null, canSendToChat: () => false,
}));
const chart = vi.hoisted(() => ({ line: vi.fn() }));
vi.mock("react-chartjs-2", () => ({ Bar: () => <canvas />, Line: (props: { "aria-label": string; onClick: () => void }) => {
  chart.line(props);
  return <canvas role="img" aria-label={props["aria-label"]} onClick={props.onClick} />;
} }));

const scrollDescriptor = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollIntoView");
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
  if (scrollDescriptor) Object.defineProperty(HTMLElement.prototype, "scrollIntoView", scrollDescriptor);
  else Reflect.deleteProperty(HTMLElement.prototype, "scrollIntoView");
  window.history.replaceState({}, "", "/");
});

function start(path: string, scenario: PreviewScenario = "full") {
  window.history.replaceState({}, "", `/app${path}`);
  const requests = vi.fn(async (resource: string) => Response.json(previewRead(resource, scenario)));
  vi.stubGlobal("fetch", requests);
  render(<App />);
  return requests;
}

it.each([[true, "auto"], [false, "smooth"]] as const)("navigates to a prior-month day and scrolls with reduced motion=%s", async (matches, behavior) => {
  vi.stubGlobal("matchMedia", vi.fn((query: string) => ({ matches: matches && query.includes("reduced-motion"), addEventListener: vi.fn(), removeEventListener: vi.fn() })));
  const scroll = vi.fn(function (this: HTMLElement, _options: ScrollIntoViewOptions) { return this.dataset.day; });
  Object.defineProperty(HTMLElement.prototype, "scrollIntoView", { configurable: true, value: scroll });
  const requests = start("/analysis");
  const table = await screen.findByRole("table", { name: "ปฏิทินรายจ่ายรายวัน" });
  expect(within(table).getAllByRole("columnheader").map((cell) => cell.textContent)).toEqual(["อา", "จ", "อ", "พ", "พฤ", "ศ", "ส"]);
  expect(within(table).getAllByRole("button")).toHaveLength(31);
  fireEvent.click(screen.getByRole("button", { name: "เดือนปฏิทินรายจ่าย: เดือนก่อนหน้า" }));
  const day = await screen.findByRole("button", { name: /29 พ\.ย\. 2569 รายจ่าย ฿690\.00/ });
  fireEvent.click(day);
  expect(day.getAttribute("aria-pressed")).toBe("true");
  expect(screen.getByText(amountText("−฿690.00"))).toBeTruthy();
  const link = screen.getByRole("link", { name: "ดูรายการวันที่ 29 พ.ย." });
  expect(link.getAttribute("href")).toBe("/app/transactions?date=2026-11-29");
  fireEvent.click(link);
  const row = await screen.findByText("รองเท้าไปเรียน");
  const target = row.closest("[data-day]");
  expect(target?.id).toBe("transactions-2026-11-29");
  // The focus and the scroll happen in an effect, which can run after the rows are on screen.
  await waitFor(() => expect(document.activeElement).toBe(target));
  expect(scroll).toHaveBeenCalledWith({ block: "start", behavior });
  expect(scroll.mock.results[0].value).toBe("2026-11-29");
  expect(requests.mock.calls.some(([path]) => path === "/api/me/transactions?month=2026-11")).toBe(true);
});

it("ignores an impossible date without changing the default transaction month", async () => {
  const requests = start("/transactions?date=2026-02-30");
  expect(await screen.findByText("ข้าวกะเพราไข่ดาว")).toBeTruthy();
  expect(requests.mock.calls.some(([path]) => path === "/api/me/transactions?month=2026-02")).toBe(false);
  expect(document.querySelector("[data-day][tabindex]")).toBeNull();
});

it("gives an empty month all day buttons but no transaction link or drawn chart", async () => {
  start("/analysis", "empty");
  const table = await screen.findByRole("table", { name: "ปฏิทินรายจ่ายรายวัน" });
  const days = within(table).getAllByRole("button");
  expect(days).toHaveLength(31);
  expect(days.every((button) => button.getAttribute("data-level") === "0")).toBe(true);
  fireEvent.click(days[0]);
  expect(screen.getByText(amountText("−฿0.00"))).toBeTruthy();
  expect(screen.queryByRole("link", { name: /^ดูรายการ/ })).toBeNull();
  expect(screen.getByText("ยังไม่มีรายจ่ายให้เปรียบเทียบ")).toBeTruthy();
  expect(chart.line).not.toHaveBeenCalled();
});

const daily = previewRead("/api/me/analytics/daily?month=2026-12") as DailyAnalytics;
it.each([["more", "มากกว่า"], ["less", "น้อยกว่า"], ["same", "เท่ากับ"]] as const)("uses exact API strings in the %s caption", (direction, word) => {
  const difference_baht = direction === "same" ? "0.00" : "12.34";
  render(<CumulativeChart data={{ ...daily, comparison: { ...daily.comparison, direction, difference_baht } }} />);
  expect(screen.getByText(`ถึงวันนี้ใช้${word}เดือนก่อน ฿${difference_baht}`)).toBeTruthy();
  const totals = screen.getByRole("table", { name: /ยอดรายจ่ายสะสมถึงวันที่ 13/ });
  expect(within(totals).getAllByRole("row")).toHaveLength(2);
});

it("separates the date from the spending comparison for a past month", () => {
  const past = previewRead("/api/me/analytics/daily?month=2026-11") as DailyAnalytics;
  render(<CumulativeChart data={past} />);
  expect(screen.getByText("ถึงวันที่ 30 ใช้มากกว่าเดือนก่อน ฿10,644.75")).toBeTruthy();
});

it("draws only the current days to date and makes the previous series dashed", async () => {
  render(<CumulativeChart data={daily} />);
  await waitFor(() => expect(chart.line).toHaveBeenCalled());
  const { data, options } = chart.line.mock.calls[0][0];
  expect(data.datasets[0].data.slice(13)).toEqual(Array(18).fill(null));
  expect(data.datasets[1].data.slice(13).every((value: number | null) => Number.isInteger(value))).toBe(true);
  expect(data.datasets[0].borderDash).toBeUndefined();
  expect(data.datasets[1].borderDash).toEqual([5, 4]);
  expect(options.animation).toBe(false);
});

// The chart is a stand-in here, with days 10px apart from the canvas's left edge.
function tap(clientX: number) {
  chart.line.mock.calls.at(-1)![0].ref.current = { scales: { x: { getValueForPixel: (x: number) => Math.round(x / 10) } } };
  fireEvent.click(screen.getByRole("img", { name: /^กราฟรายจ่ายสะสม/ }), { clientX });
}
const readout = () => screen.getByText(/^(แตะกราฟ|ยอดสะสมถึงวันที่ \d+$)/).parentElement!;

it("shows the running total of a tapped day for both months, and keeps the table", () => {
  render(<CumulativeChart data={daily} />);
  expect(readout().textContent).toBe("แตะกราฟเพื่อดูยอดสะสมรายวันธ.ค. 2569พ.ย. 2569");
  tap(80);
  expect(readout().textContent).toBe("ยอดสะสมถึงวันที่ 9ธ.ค. 2569฿9,819.00พ.ย. 2569฿7,505.00");
  expect(chart.line.mock.calls.at(-1)![0].options.plugins.dayLine.index).toBe(8);
  // Today's running total is the server's own.
  tap(123);
  expect(readout().textContent).toContain(`฿${"11,116.50"}`);
  expect(readout().textContent).toContain(`฿${"8,424.25"}`);
  expect(within(screen.getByRole("table", { name: /ยอดรายจ่ายสะสมถึงวันที่ 13/ })).getAllByRole("row")).toHaveLength(2);
});

it("says so for a day still to come, and takes a shorter month whole", () => {
  render(<CumulativeChart data={daily} />);
  tap(345); // Right of the last day still means the last day.
  expect(readout().textContent).toBe("ยอดสะสมถึงวันที่ 31ธ.ค. 2569ยังไม่ถึงวันที่ 31พ.ย. 2569฿10,644.75");
});

it("forgets the tapped day when another month is shown, and keeps it when the same one is read again", () => {
  const { rerender } = render(<CumulativeChart data={daily} />);
  tap(40);
  rerender(<CumulativeChart data={{ ...daily }} busy />);
  expect(readout().textContent).toContain("ยอดสะสมถึงวันที่ 5");
  rerender(<CumulativeChart data={previewRead("/api/me/analytics/daily?month=2026-11") as DailyAnalytics} />);
  expect(readout().textContent).toContain("แตะกราฟ");
});
