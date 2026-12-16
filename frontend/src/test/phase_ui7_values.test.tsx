import { readFileSync } from "node:fs";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DailyAnalytics, SavingsGoal } from "../api";
import { HeroAmount } from "../components/HeroAmount";
import { SpendingHero } from "../components/SpendingHero";
import { previewRead } from "../dev/fixtures";
import { Savings } from "../routes/Savings";

const state = vi.hoisted(() => ({ goal: null as unknown, error: null as unknown, send: vi.fn() }));
vi.mock("../session", async (original) => ({
  ...(await original<typeof import("../session")>()),
  useMe: () => ({ data: state.error ? null : { goal: state.goal }, error: state.error, loading: false, refreshing: false, retry: () => {} }),
  useSession: () => ({ token: "tok", requireAuth: vi.fn() }),
}));
vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()), sendMe: (...args: unknown[]) => state.send(...args),
}));

const GOAL: SavingsGoal = {
  title: "ไปเที่ยวญี่ปุ่น", target_baht: "2000.00", saved_baht: "500.00", remaining_baht: "1500.00",
  progress_percent: "25.00", deadline: null,
};
const saved = (baht: number, change: Partial<SavingsGoal> = {}): SavingsGoal => ({
  ...GOAL, saved_baht: `${baht}.00`, remaining_baht: `${Math.max(0, 2000 - baht)}.00`, ...change,
});

function motion(allowed: boolean) {
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: query.includes("no-preference") === allowed }));
}
const bar = () => screen.getByRole<HTMLProgressElement>("progressbar").value;
const pass = (ms: number) => act(async () => { vi.advanceTimersByTime(ms); });
const pigs = () => [...document.querySelectorAll("img")].map((image) => /pig-(\w+)/.exec(image.src)![1]);
const celebration = () => document.querySelector(".pig-arrive");

let view: ReturnType<typeof render>;
const read = (goal: SavingsGoal) => { // The page reads the goal again.
  state.goal = goal;
  view.rerender(<Savings />);
};
async function save(goal: SavingsGoal) {
  state.send.mockResolvedValue({ goal });
  fireEvent.change(screen.getByLabelText("จำนวนเงินที่ต้องการออม (บาท)"), { target: { value: "100" } });
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "เพิ่มเงินออม" })); });
  read(goal);
}

beforeEach(() => {
  vi.useFakeTimers();
  motion(true);
  state.goal = GOAL;
  state.error = null;
  state.send.mockReset();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("the savings bar", () => {
  beforeEach(() => { view = render(<Savings />); });

  it("goes from the old to the new value in 500 ms after an amount is saved", async () => {
    expect(bar()).toBe(2500);
    await save(saved(1000));
    expect(bar()).toBe(2500);
    expect(screen.getByRole("progressbar").getAttribute("aria-valuetext")).toBe("50%");
    expect(screen.getByText("50%")).toBeTruthy(); // Only the bar moves; the words are there at once.
    await pass(100);
    const early = bar();
    expect(early).toBeGreaterThan(3500); // Ease-out: most of the way comes first.
    await pass(150);
    expect(bar()).toBeGreaterThan(early);
    expect(bar()).toBeLessThan(5000);
    await pass(270);
    expect(bar()).toBe(5000);
  });

  it("carries on from where it is when a second amount follows", async () => {
    await save(saved(1000));
    await pass(100);
    const here = bar();
    await save(saved(1500));
    expect(bar()).toBe(here);
    await pass(520);
    expect(bar()).toBe(7500);
  });

  it("does not move on a first load, a refresh, or a change that came from elsewhere", async () => {
    expect(bar()).toBe(2500);
    read({ ...GOAL });
    expect(bar()).toBe(2500);
    read(saved(1000));
    expect(bar()).toBe(5000);
  });

  it.each<[string, Partial<SavingsGoal>]>([
    ["target", { target_baht: "4000.00" }], ["title", { title: "ซื้อรถ" }], ["deadline", { deadline: "2027-05-01" }],
  ])("does not move for a goal with another %s", async (_, change) => {
    await save(saved(1000, change));
    expect(bar()).toBe(change.target_baht ? 2500 : 5000);
    await pass(600);
    expect(bar()).toBe(change.target_baht ? 2500 : 5000);
  });

  it("does not move with the read after the one that followed the save", async () => {
    await save(saved(500));
    read(saved(1000));
    expect(bar()).toBe(5000);
  });

  it("shows the new value at once when the read failed first", async () => {
    state.send.mockResolvedValue({ goal: saved(1000) });
    fireEvent.change(screen.getByLabelText("จำนวนเงินที่ต้องการออม (บาท)"), { target: { value: "100" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "เพิ่มเงินออม" })); });
    state.error = new Error("offline");
    view.rerender(<Savings />);
    state.error = null;
    read(saved(1000));
    expect(bar()).toBe(5000);
  });

  it("is at its end at once with reduced motion", async () => {
    motion(false);
    await save(saved(1000));
    expect(bar()).toBe(5000);
  });
});

describe("reaching the goal", () => {
  const open = (goal: SavingsGoal) => { state.goal = goal; view = render(<Savings />); };

  it("brings the celebrating pig once, after the bar has filled up", async () => {
    open(saved(1500));
    await save(saved(2000));
    expect(screen.getByText("ถึงเป้าหมายแล้ว")).toBeTruthy(); // Nobody waits for the pig to know.
    expect(pigs()).toEqual(["savings"]);
    await pass(520);
    expect(bar()).toBe(10_000);
    expect(pigs()).toEqual(["celebrate", "savings"]); // The old one fades out over it.
    const pig = celebration();
    await pass(5000);
    expect(celebration()).toBe(pig);

    read({ ...saved(2000) });
    expect(celebration()).toBeNull();
    expect(pigs()).toEqual(["celebrate"]);
    await save(saved(2100));
    await pass(600);
    expect(celebration()).toBeNull();
    expect(pigs()).toEqual(["celebrate"]);
  });

  it("shows the same pig still when a reached goal is opened, or a lower target reaches it", async () => {
    open(saved(2000));
    await pass(1000);
    expect(pigs()).toEqual(["celebrate"]);
    expect(celebration()).toBeNull();
    cleanup();

    open(saved(1500));
    read({ ...saved(1500), target_baht: "1000.00", remaining_baht: "0.00" });
    await pass(1000);
    expect(pigs()).toEqual(["celebrate"]);
    expect(celebration()).toBeNull();
  });

  it("shows it still and at once with reduced motion", async () => {
    motion(false);
    open(saved(1500));
    await save(saved(2000));
    expect(pigs()).toEqual(["celebrate"]);
    expect(celebration()).toBeNull();
  });
});

describe("the hero's amount", () => {
  const hero = (month: string, value: string) => <p><HeroAmount month={month} kind="balance" value={value} look={() => "bg-card"} /></p>;
  const amounts = () => [...document.querySelectorAll("p > span")].map((node) => node.textContent);

  it("fades the old number out over the new one for 180 ms, unseen by screen readers", async () => {
    view = render(hero("2026-12", "100.00"));
    expect(amounts()).toEqual(["+฿100.00"]);
    view.rerender(hero("2026-12", "50.00"));
    expect(amounts()).toEqual(["+฿50.00", "+฿100.00"]);
    const old = document.querySelector("p > span:last-child")!;
    expect(old.getAttribute("aria-hidden")).toBe("true");
    expect(old.classList.contains("fade-away")).toBe(true);
    expect(old.querySelector(".bg-card")).not.toBeNull();
    await pass(179);
    expect(amounts()).toHaveLength(2);
    await pass(1);
    expect(amounts()).toEqual(["+฿50.00"]);
  });

  it("simply shows another month, the same number, and any number with reduced motion", () => {
    view = render(hero("2026-12", "100.00"));
    view.rerender(hero("2026-12", "100.00"));
    expect(amounts()).toEqual(["+฿100.00"]);
    view.rerender(hero("2026-11", "70.00"));
    expect(amounts()).toEqual(["+฿70.00"]);
    motion(false);
    view.rerender(hero("2026-11", "80.00"));
    expect(amounts()).toEqual(["+฿80.00"]);
  });
});

it("cross-fades what was spent on วิเคราะห์ too", async () => {
  const hero = (spent: string) => {
    const read = previewRead("/api/me/analytics/daily?month=2026-12") as DailyAnalytics;
    const data = { ...read, comparison: { ...read.comparison, current_expense_baht: spent } };
    return <SpendingHero month={{ yearCe: 2026, month: 12 }}
      daily={{ data, error: null, loading: false, refreshing: false, retry: () => {} }} />;
  };
  const amounts = () => [...document.querySelectorAll("p.relative > span")].map((node) => node.textContent);
  view = render(hero("100.00"));
  view.rerender(hero("150.00"));
  expect(amounts()).toEqual(["−฿150.00", "−฿100.00"]);
  await pass(180);
  expect(amounts()).toEqual(["−฿150.00"]);
});

describe("the entrance of สรุป", () => {
  it("is the hero's alone, and is not played again on the way back to the page", async () => {
    vi.useRealTimers();
    vi.resetModules();
    vi.doUnmock("../session");
    vi.doUnmock("../api");
    vi.doMock("../dev/mode", () => ({ previewMode: false, previewSheet: "" }));
    vi.doMock("../liff", () => ({
      initLiff: async () => {}, idToken: () => "tok", isInitialized: () => true,
      login: vi.fn(), tripFundUrl: () => null, canSendToChat: () => false,
    }));
    vi.stubGlobal("fetch", vi.fn(async (path: string) => Response.json(previewRead(path))));
    vi.spyOn(window, "scrollTo").mockImplementation(() => {});
    window.history.replaceState({}, "", "/app/summary");
    const { App } = await import("../App");
    render(<App />);
    const hero = async () => (await screen.findByText("สุทธิเดือนนี้")).closest("section")!;
    const first = await hero();
    expect([...document.querySelectorAll(".rise")]).toEqual([first]);
    fireEvent.click(screen.getByRole("link", { name: "การออม" }));
    await waitFor(() => expect(screen.queryByText("สุทธิเดือนนี้")).toBeNull());
    fireEvent.click(screen.getByRole("link", { name: "สรุป" }));
    await hero();
    expect(document.querySelector(".rise")).toBeNull();
    window.history.replaceState({}, "", "/");
  });
});

it("turns every animation off for reduced motion, and lists only transform and opacity", () => {
  const css = readFileSync("src/index.css", "utf8");
  expect(css).toMatch(/prefers-reduced-motion: reduce\) \{\s*\* \{\s*animation: none !important;\s*transition: none !important;/);
  const frames = [...css.matchAll(/@keyframes ([\w-]+) \{([\s\S]*?)\n\}/g)];
  expect(frames.map(([, name]) => name).sort()).toEqual(["backdrop-in", "backdrop-out", "fade-away", "pig-arrive", "rise-in", "sheet-in", "sheet-out"]);
  for (const [, name, body] of frames) {
    const properties = [...body.matchAll(/([\w-]+):/g)].map(([, property]) => property);
    expect(properties.every((property) => ["transform", "opacity"].includes(property)), name).toBe(true);
  }
});
