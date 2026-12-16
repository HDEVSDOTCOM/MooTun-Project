import { readFileSync } from "node:fs";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { SavingsGoal } from "../api";
import { Savings } from "../routes/Savings";

const state = vi.hoisted(() => ({ goal: null as unknown, send: vi.fn(), retry: vi.fn() }));
vi.mock("../session", () => ({
  useMe: () => ({ data: { goal: state.goal }, error: null, loading: false, refreshing: false, retry: state.retry }),
  useSession: () => ({ token: "tok", requireAuth: vi.fn() }),
}));
vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  sendMe: (...args: unknown[]) => state.send(...args),
}));

const goal: SavingsGoal = {
  title: "ไปเที่ยวญี่ปุ่น", target_baht: "2000.00", saved_baht: "500.00", remaining_baht: "1500.00",
  progress_percent: "25.00", deadline: null,
};
// What a reader can press in the main button style.
const primary = () => screen.getAllByRole("button")
  .filter((button) => button.classList.contains("bg-brand")).map((button) => button.textContent);

beforeEach(() => {
  state.goal = goal;
  state.send.mockReset().mockResolvedValue({ goal });
  state.retry.mockReset();
});
afterEach(cleanup);

it("has one main button: with a goal, without one, and while the goal is edited", () => {
  const view = render(<Savings />);
  expect(primary()).toEqual(["เพิ่มเงินออม"]);
  fireEvent.click(screen.getByRole("button", { name: "แก้ไขเป้าหมาย" }));
  expect(primary()).toEqual(["บันทึกเป้าหมาย"]);
  view.unmount();

  state.goal = null;
  render(<Savings />);
  expect(primary()).toEqual(["ตั้งเป้าหมาย"]);
  expect(screen.getByText("กรุณาตั้งเป้าหมายแรกด้านล่าง")).toBeTruthy();
});

it("keeps a typed amount while the goal is edited, and gives the focus back after it", () => {
  render(<Savings />);
  const amount = screen.getByLabelText<HTMLInputElement>("จำนวนเงินที่ต้องการออม (บาท)");
  fireEvent.change(amount, { target: { value: "250" } });
  const edit = screen.getByRole("button", { name: "แก้ไขเป้าหมาย" });
  fireEvent.click(edit);
  expect(screen.queryByRole("button", { name: "เพิ่มเงินออม" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "ยกเลิก" }));
  expect(document.activeElement).toBe(edit);
  expect(screen.getByLabelText("จำนวนเงินที่ต้องการออม (บาท)")).toBe(amount);
  expect(amount.value).toBe("250");
});

it("puts the saved notice in the place of the form's note, never above the goal", async () => {
  render(<Savings />);
  const note = screen.getByText("ยอดออมแยกจากรายรับรายจ่ายของเดือน");
  const amount = screen.getByLabelText("จำนวนเงินที่ต้องการออม (บาท)");
  fireEvent.change(amount, { target: { value: "100" } });
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "เพิ่มเงินออม" })); });
  const notice = screen.getByRole("status");
  expect(notice.textContent).toBe("เพิ่มเงินออมเรียบร้อยแล้ว");
  expect(notice.parentElement).toBe(note.parentElement);
  expect(note.classList.contains("invisible")).toBe(true); // Still there, so it keeps its height.

  fireEvent.change(amount, { target: { value: "5" } });
  expect(screen.queryByRole("status")).toBeNull();
});

it("leaves the goal's notice above the form when an amount is saved after it", async () => {
  render(<Savings />);
  fireEvent.click(screen.getByRole("button", { name: "แก้ไขเป้าหมาย" }));
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "บันทึกเป้าหมาย" })); });
  const notice = screen.getByText("อัปเดตเป้าหมายการออมเรียบร้อยแล้ว");
  fireEvent.change(screen.getByLabelText("จำนวนเงินที่ต้องการออม (บาท)"), { target: { value: "100" } });
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "เพิ่มเงินออม" })); });
  expect(screen.getByText("เพิ่มเงินออมเรียบร้อยแล้ว")).toBeTruthy();
  expect(notice.isConnected).toBe(true); // Taking it away would move the button just tapped.
  fireEvent.click(screen.getByRole("button", { name: "แก้ไขเป้าหมาย" }));
  expect(screen.queryByRole("status")).toBeNull();
});

it("shows the bar and its track at 3:1 or more on mint in both themes", () => {
  const css = readFileSync("src/index.css", "utf8");
  const dark = css.slice(css.indexOf('[data-theme="dark"]'));
  const luminance = (hex: string) => {
    const [r, g, b] = [1, 3, 5].map((at) => Number.parseInt(hex.slice(at, at + 2), 16) / 255)
      .map((value) => (value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  for (const theme of [css, dark]) {
    const token = (name: string) => luminance(new RegExp(`--color-${name}: (#[0-9a-f]{6})`).exec(theme)![1]);
    const contrast = (a: number, b: number) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    expect(contrast(token("income-ink"), token("hero-savings"))).toBeGreaterThanOrEqual(3);
    expect(contrast(token("income-ink"), token("hero-savings-track"))).toBeGreaterThanOrEqual(3);
    expect(contrast(token("on-hero-savings"), token("hero-savings"))).toBeGreaterThanOrEqual(4.5);
  }
  // The outline that marks the track is the colour measured above.
  expect(/\.savings-progress \{[^}]*border: 2px solid var\(--color-income-ink\)/.test(css)).toBe(true);
});
