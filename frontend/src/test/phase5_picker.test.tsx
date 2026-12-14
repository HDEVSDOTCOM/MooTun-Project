import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Categories, CategoryTotals, TransactionItem } from "../api";
import { iconPath } from "../category_style";

const DEFAULT_ITEMS = [
  ["expense", "อาหาร", "food", "orange"], ["expense", "อื่นๆ", "other", "grey"],
  ["income", "เงินเดือน", "salary", "green"], ["income", "รายรับอื่นๆ", "other-income", "grey"],
].map(([transaction_type, name, icon, hue]) => ({
  id: null, name, transaction_type: transaction_type as "income" | "expense", icon, hue, keywords: [], is_default: true,
}));

const CATEGORIES: Categories = {
  expense: ["อาหาร", "อื่นๆ", "กาแฟ"],
  income: ["เงินเดือน", "รายรับอื่นๆ", "ค่าขนม"],
  items: [
    ...DEFAULT_ITEMS,
    { id: 4, name: "กาแฟ", transaction_type: "expense", icon: "coffee", hue: "amber", keywords: ["ลาเต้"], is_default: false },
    { id: 5, name: "ค่าขนม", transaction_type: "income", icon: "family", hue: "teal", keywords: [], is_default: false },
  ],
};

const LEGACY: TransactionItem = {
  id: 9, transaction_type: "expense", amount_baht: "80.00", category: "หมวดที่ลบไปแล้ว", description: "ของเก่า",
  occurred_on: "2026-12-01", occurred_time: null, created_at: "2026-12-01T12:00:00+07:00",
};

const state = vi.hoisted(() => ({
  item: null as unknown,
  versions: [] as number[],
  categoryReads: 0,
}));

vi.mock("../session", () => ({
  useSession: () => ({ token: "tok", requireAuth: () => {} }),
  useMe: (path: string, version = 0) => {
    if (path === "/api/me/categories") {
      state.categoryReads += 1;
      state.versions.push(version);
      return { data: CATEGORIES, error: null, loading: false, retry: () => {} };
    }
    return { data: state.item, error: null, loading: false, retry: () => {} };
  },
}));

const { AddSheet } = await import("../components/AddSheet");
const { EditSheet, rememberedEdit } = await import("../components/EditSheet");
const { TransactionRow } = await import("../components/TransactionRow");
const { ShareBar } = await import("../components/ShareBar");
const { CategoryLookupProvider, useRefreshCategories } = await import("../categories");
const { DataVersionContext } = await import("../data_version");

function picker(): HTMLSelectElement {
  return screen.getByLabelText("หมวด") as HTMLSelectElement;
}

function options(): string[] {
  return Array.from(picker().options).map((option) => option.value);
}

// The icon shown beside the picker for the chosen category.
function pickerIcon(): HTMLElement {
  const icon = picker().parentElement?.querySelector<HTMLElement>("span[aria-hidden='true']");
  if (!icon) throw new Error("no icon beside the picker");
  return icon;
}

beforeEach(() => {
  state.item = LEGACY;
  state.versions = [];
  state.categoryReads = 0;
});

afterEach(() => {
  cleanup();
  rememberedEdit.forget();
});

describe("category pickers", () => {
  it("lists the user's categories after the defaults and shows the chosen one's icon and hue", () => {
    render(<AddSheet onClose={() => {}} onSaved={() => {}} />);
    expect(options()).toEqual(["อาหาร", "อื่นๆ", "กาแฟ"]);
    // A default keeps its fixed token.
    expect(pickerIcon().getAttribute("style")).toContain("--color-food");

    fireEvent.change(picker(), { target: { value: "กาแฟ" } });
    expect(picker().value).toBe("กาแฟ");
    expect(pickerIcon().getAttribute("style")).toContain("--color-hue-amber");
    expect(pickerIcon().getAttribute("style")).toContain("--color-hue-amber-soft");
    expect(pickerIcon().querySelector("path")?.getAttribute("d")).toBe(iconPath("coffee"));

    fireEvent.click(screen.getByRole("radio", { name: "รายรับ" }));
    expect(options()).toEqual(["เงินเดือน", "รายรับอื่นๆ", "ค่าขนม"]);
    fireEvent.change(picker(), { target: { value: "ค่าขนม" } });
    expect(pickerIcon().getAttribute("style")).toContain("--color-hue-teal");
    expect(pickerIcon().querySelector("path")?.getAttribute("d")).toBe(iconPath("family"));
  });

  it("reads the categories again after a category write refreshes them", () => {
    function RefreshButton() {
      const refresh = useRefreshCategories();
      return <button type="button" onClick={refresh}>refresh</button>;
    }
    render(
      <CategoryLookupProvider>
        <RefreshButton />
        <AddSheet onClose={() => {}} onSaved={() => {}} />
      </CategoryLookupProvider>,
    );
    expect(state.versions.every((version) => version === 0)).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "refresh" }));
    // Both the shared lookup and the open picker read again with the new revision.
    expect(state.versions.filter((version) => version === 1).length).toBeGreaterThanOrEqual(2);
  });

  it("does not read the categories again when only transactions changed", () => {
    const { rerender } = render(
      <DataVersionContext.Provider value={0}><CategoryLookupProvider><span /></CategoryLookupProvider></DataVersionContext.Provider>,
    );
    rerender(<DataVersionContext.Provider value={5}><CategoryLookupProvider><span /></CategoryLookupProvider></DataVersionContext.Provider>);
    expect(state.versions.every((version) => version === 0)).toBe(true);
  });

  it("keeps an unknown legacy category in the edit picker, with the Other icon", () => {
    render(<EditSheet id={9} fromChat={false} onClose={() => {}} onChanged={() => {}} />);
    expect(options()).toEqual(["หมวดที่ลบไปแล้ว", "อาหาร", "อื่นๆ", "กาแฟ"]);
    expect(picker().value).toBe("หมวดที่ลบไปแล้ว");
    expect(pickerIcon().getAttribute("style")).toContain("--color-other");
    expect(pickerIcon().querySelector("path")?.getAttribute("d")).toBe(iconPath("other"));

    fireEvent.change(picker(), { target: { value: "กาแฟ" } });
    expect(pickerIcon().getAttribute("style")).toContain("--color-hue-amber");
  });
});

describe("user category styles outside the pickers", () => {
  const row: TransactionItem = { ...LEGACY, id: 10, category: "กาแฟ", description: "ลาเต้เย็น" };

  it("draws a transaction row with the user's icon and hue token", () => {
    const { container } = render(
      <CategoryLookupProvider><ul><TransactionRow item={row} categoryStyle /></ul></CategoryLookupProvider>,
    );
    const icon = container.querySelector<HTMLElement>("li span[aria-hidden='true']")!;
    expect(icon.getAttribute("style")).toContain("--color-hue-amber");
    expect(icon.querySelector("path")?.getAttribute("d")).toBe(iconPath("coffee"));
  });

  it("falls back to the name when no category of that type has it", () => {
    const income: TransactionItem = { ...row, id: 11, transaction_type: "income", category: "กาแฟ" };
    const { container } = render(
      <CategoryLookupProvider><ul><TransactionRow item={income} categoryStyle /></ul></CategoryLookupProvider>,
    );
    // Only an expense "กาแฟ" exists; the name-only fallback still finds it for display.
    const icon = container.querySelector<HTMLElement>("li span[aria-hidden='true']")!;
    expect(icon.getAttribute("style")).toContain("--color-hue-amber");
  });

  it("colours the dashboard share bar with the user's hue", () => {
    const totals: CategoryTotals = {
      currency: "THB", type: "expense", year_ce: 2026, month: 12, total_baht: "100.00", total_satang: 10000,
      items: [{ category: "กาแฟ", amount_baht: "100.00", amount_satang: 10000, transaction_count: 1, share_percent: "100.00" }],
      as_of: "2026-12-13T09:00:00Z",
    } as unknown as CategoryTotals;
    const { container } = render(<CategoryLookupProvider><ShareBar totals={totals} /></CategoryLookupProvider>);
    const coloured = [...container.querySelectorAll<HTMLElement>("[style]")].map((node) => node.getAttribute("style") ?? "");
    expect(coloured.some((style) => style.includes("background-color: var(--color-hue-amber)"))).toBe(true);
    expect(coloured.some((style) => style.includes("--color-food"))).toBe(false);
  });

  it("draws the defaults exactly as before without a categories provider", () => {
    const { container } = render(<ul><TransactionRow item={{ ...row, category: "อาหาร" }} categoryStyle /></ul>);
    const icon = container.querySelector<HTMLElement>("li span[aria-hidden='true']")!;
    expect(icon.getAttribute("style")).toContain("--color-food");
    expect(icon.querySelector("path")?.getAttribute("d")).toBe(iconPath("food"));
  });
});
