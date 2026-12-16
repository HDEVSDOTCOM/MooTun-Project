import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { dayBefore, TransactionFormFields } from "../components/TransactionSheetFields";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

function renderFields(date: string, onDateChange = vi.fn()) {
  render(
    <TransactionFormFields
      kind="expense" amount="" category="อาหาร" categories={["อาหาร"]} description="" date={date}
      fieldError={null} onKindChange={() => {}} onAmountChange={() => {}} onCategoryChange={() => {}}
      accounts={{ data: null, error: null, loading: false, refreshing: false, retry: () => {} }}
      source={null} destination={undefined} onSourceChange={() => {}} onDestinationChange={() => {}}
      onDescriptionChange={() => {}} onDateChange={onDateChange} time="" onTimeChange={() => {}}
    />,
  );
  return onDateChange;
}

describe("date shortcuts", () => {
  it("steps back across month and year ends", () => {
    expect(dayBefore("2026-03-01")).toBe("2026-02-28");
    expect(dayBefore("2028-03-01")).toBe("2028-02-29");
    expect(dayBefore("2027-01-01")).toBe("2026-12-31");
  });

  it("sets today or yesterday in Bangkok and marks the one in use", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-01-31T18:30:00Z")); // 2026-02-01 in Asia/Bangkok
    const onDateChange = renderFields("2026-02-01");
    expect(screen.getByRole("button", { name: "วันนี้" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("button", { name: "เมื่อวาน" }).getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(screen.getByRole("button", { name: "เมื่อวาน" }));
    expect(onDateChange).toHaveBeenCalledWith("2026-01-31");
  });
});
