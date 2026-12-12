import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { MonthPicker } from "../components/MonthPicker";

afterEach(cleanup);

describe("MonthPicker", () => {
  it("stops at the latest month but still goes back", () => {
    const onChange = vi.fn();
    render(<MonthPicker value={{ yearCe: 2026, month: 12 }} latest={{ yearCe: 2026, month: 12 }} onChange={onChange} />);
    expect((screen.getByRole("button", { name: "เดือนถัดไป" }) as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "เดือนก่อนหน้า" }));
    expect(onChange).toHaveBeenCalledWith({ yearCe: 2026, month: 11 });
  });

  it("moves forward across a year while before the latest month", () => {
    const onChange = vi.fn();
    render(<MonthPicker value={{ yearCe: 2025, month: 12 }} latest={{ yearCe: 2026, month: 1 }} onChange={onChange} />);
    fireEvent.click(screen.getByRole("button", { name: "เดือนถัดไป" }));
    expect(onChange).toHaveBeenCalledWith({ yearCe: 2026, month: 1 });
  });
});
