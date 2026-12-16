import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { previewRead } from "../dev/fixtures";

vi.mock("../dev/mode", () => ({ previewMode: false, previewSheet: "" }));
vi.mock("../liff", () => ({
  initLiff: vi.fn(async () => {}), idToken: () => "test-token", isInitialized: () => true,
  login: vi.fn(), tripFundUrl: () => null, canSendToChat: () => false,
}));
vi.mock("react-chartjs-2", () => ({ Bar: () => <canvas />, Line: () => <canvas /> }));

beforeEach(() => {
  // The fixtures' own today, as Bangkok sees it: still the 12th in UTC.
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-12T17:30:00Z") });
  vi.stubGlobal("fetch", vi.fn(async (resource: string) => Response.json(previewRead(resource))));
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
});

function start(path: string) {
  window.history.replaceState({}, "", `/app${path}`);
  render(<App />);
}

it("heads each day of the list with its name, and keeps the heading at the top of its own day", async () => {
  start("/transactions?date=2026-12-12");
  await screen.findByRole("heading", { name: "เมื่อวาน · 12 ธ.ค." });
  const days = screen.getAllByRole("heading", { level: 2 });
  expect(days.slice(0, 3).map((node) => node.textContent)).toEqual(["วันนี้ · 13 ธ.ค.", "เมื่อวาน · 12 ธ.ค.", "11 ธ.ค."]);
  for (const heading of days) {
    const bar = heading.parentElement!;
    expect(bar.classList.contains("sticky")).toBe(true);
    // In the flow and first in its group, which is what ?date= brings to the top.
    expect(bar.parentElement!.hasAttribute("data-day")).toBe(true);
    expect(bar.previousElementSibling).toBeNull();
    expect(bar.nextElementSibling?.tagName).toBe("UL");
    // Opaque, in the colour of what it lies on.
    expect(bar.classList.contains(heading.textContent!.startsWith("เมื่อวาน") ? "bg-brand-soft" : "bg-card")).toBe(true);
  }
});

it("names the day picked on the calendar in the same way", async () => {
  start("/analysis");
  fireEvent.click(await screen.findByRole("button", { name: /^13 ธ\.ค\. 2569/ }));
  expect(screen.getByText("วันนี้ · 13 ธ.ค.")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /^9 ธ\.ค\. 2569/ }));
  expect(screen.getByText("9 ธ.ค.")).toBeTruthy();
});

it("says that a row opens the edit sheet without adding a second control", async () => {
  start("/transactions");
  const row = (await screen.findByText("ข้าวกะเพราไข่ดาว")).closest("li")!;
  const button = within(row).getByRole("button");
  expect(button.parentElement).toBe(row); // The whole row, and the only control in it.
  expect(button.getAttribute("aria-haspopup")).toBe("dialog");
  expect(button.querySelector("svg.text-muted")?.getAttribute("aria-hidden")).toBe("true");
  fireEvent.click(button);
  expect(await screen.findByRole("dialog", { name: "แก้ไขรายการ" })).toBeTruthy();
});
