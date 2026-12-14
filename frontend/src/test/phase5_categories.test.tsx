import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Categories, CategoryItem } from "../api";

const DEFAULT_ITEMS: CategoryItem[] = [
  ["expense", "อาหาร", "food", "orange"], ["expense", "อื่นๆ", "other", "grey"],
  ["income", "เงินเดือน", "salary", "green"], ["income", "รายรับอื่นๆ", "other-income", "grey"],
].map(([transaction_type, name, icon, hue]) => ({
  id: null, name, transaction_type: transaction_type as "income" | "expense", icon, hue, keywords: [], is_default: true,
}));

const COFFEE: CategoryItem = {
  id: 4, name: "กาแฟ", transaction_type: "expense", icon: "coffee", hue: "amber", keywords: ["ลาเต้"], is_default: false,
};
const POCKET: CategoryItem = {
  id: 5, name: "ค่าขนม", transaction_type: "income", icon: "family", hue: "teal", keywords: [], is_default: false,
};

function categoriesOf(items: CategoryItem[]): Categories {
  return {
    expense: items.filter((item) => item.transaction_type === "expense").map((item) => item.name),
    income: items.filter((item) => item.transaction_type === "income").map((item) => item.name),
    items,
  };
}

const state = vi.hoisted(() => ({
  categories: null as unknown,
  versions: [] as number[],
  send: null as unknown as ReturnType<typeof vi.fn<(...args: unknown[]) => Promise<unknown>>>,
}));

vi.mock("../session", () => ({
  useSession: () => ({ token: "tok", requireAuth: () => {} }),
  useMe: (path: string, version = 0) => {
    if (path === "/api/me/categories") state.versions.push(version);
    return { data: path === "/api/me/categories" ? state.categories : null, error: null, loading: false, retry: () => {} };
  },
}));

vi.mock("../api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../api")>()),
  sendMe: (...args: unknown[]) => state.send(...args),
}));

const { ApiError } = await import("../api");
const { CategoriesSheet } = await import("../components/CategoriesSheet");
const { AddSheet } = await import("../components/AddSheet");
const { CategoryLookupProvider } = await import("../categories");
const { DataBumpContext } = await import("../data_version");

const bump = vi.fn();

function Harness() {
  const [screenName, setScreen] = useState<"categories" | "add">("categories");
  return (
    <DataBumpContext.Provider value={bump}>
      <CategoryLookupProvider>
        <button type="button" onClick={() => setScreen("add")}>open-add</button>
        {screenName === "categories"
          ? <CategoriesSheet onClose={() => {}} />
          : <AddSheet onClose={() => {}} onSaved={() => {}} />}
      </CategoryLookupProvider>
    </DataBumpContext.Provider>
  );
}

function call(index = 0) {
  return state.send.mock.calls[index] as [string, string, string, Record<string, unknown>];
}

beforeEach(() => {
  state.categories = categoriesOf([...DEFAULT_ITEMS, COFFEE, POCKET]);
  state.versions = [];
  state.send = vi.fn<(...args: unknown[]) => Promise<unknown>>();
  bump.mockReset();
});

afterEach(cleanup);

describe("categories sheet", () => {
  it("shows the defaults read-only and only the user's own categories as editable", () => {
    render(<Harness />);
    const list = screen.getByRole("list", { name: "หมวดรายจ่าย" });
    expect(within(list).getByText("อาหาร")).toBeTruthy();
    expect(within(list).getAllByText("ตั้งต้น")).toHaveLength(2);
    const editable = screen.getAllByRole("button", { name: /^แก้ไขหมวด/ }).map((button) => button.getAttribute("aria-label"));
    expect(editable).toEqual(["แก้ไขหมวด กาแฟ"]);

    fireEvent.click(screen.getByRole("radio", { name: "รายรับ" }));
    const income = screen.getAllByRole("button", { name: /^แก้ไขหมวด/ }).map((button) => button.getAttribute("aria-label"));
    expect(income).toEqual(["แก้ไขหมวด ค่าขนม"]);
    expect(screen.queryByRole("button", { name: "แก้ไขหมวด เงินเดือน" })).toBeNull();
  });

  it("adds a category with a client request_id and the picker then lists it", async () => {
    const created: CategoryItem = {
      id: 6, name: "ชานม", transaction_type: "expense", icon: "coffee", hue: "violet", keywords: ["ไข่มุก"], is_default: false,
    };
    state.send.mockImplementation(async () => {
      state.categories = categoriesOf([...DEFAULT_ITEMS, COFFEE, POCKET, created]);
      return created;
    });
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "เพิ่มหมวด" }));
    fireEvent.change(screen.getByLabelText("ชื่อหมวด"), { target: { value: " ชานม " } });
    fireEvent.click(screen.getByRole("radio", { name: "กาแฟ" }));
    fireEvent.click(screen.getByRole("radio", { name: "ม่วง" }));
    const keyword = screen.getByLabelText(/คำที่ใช้จับคู่/, { selector: "input" });
    fireEvent.change(keyword, { target: { value: "ไข่มุก" } });
    fireEvent.keyDown(keyword, { key: "Enter" });
    expect(screen.getByRole("button", { name: "ลบคำ ไข่มุก" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));

    expect(await screen.findByText("เพิ่มหมวด ชานม เรียบร้อยแล้ว")).toBeTruthy();
    const [method, path, token, body] = call();
    expect([method, path, token]).toEqual(["POST", "/api/me/categories", "tok"]);
    expect(Object.keys(body).sort()).toEqual(["hue", "icon", "keywords", "name", "request_id", "transaction_type"]);
    expect(body).toMatchObject({ transaction_type: "expense", name: "ชานม", icon: "coffee", hue: "violet", keywords: ["ไข่มุก"] });
    expect(body.request_id).toMatch(/^[0-9a-f]{32}$/);
    // The write re-read the categories and bumped the data version.
    expect(state.versions.some((version) => version > 0)).toBe(true);
    expect(bump).toHaveBeenCalledOnce();
    expect(screen.getByRole("button", { name: "แก้ไขหมวด ชานม" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "open-add" }));
    const picker = screen.getByLabelText("หมวด") as HTMLSelectElement;
    expect(Array.from(picker.options).map((option) => option.value)).toEqual(["อาหาร", "อื่นๆ", "กาแฟ", "ชานม"]);
  });

  it("edits a category with exactly name, icon, hue and keywords", async () => {
    state.send.mockResolvedValue({ ...COFFEE, name: "กาแฟเย็น", keywords: [] });
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "แก้ไขหมวด กาแฟ" }));
    const name = screen.getByLabelText("ชื่อหมวด") as HTMLInputElement;
    expect(name.value).toBe("กาแฟ");
    expect(screen.getByRole("radio", { name: "กาแฟ" }).getAttribute("aria-checked")).toBe("true");
    expect(screen.getByRole("radio", { name: "เหลืองอำพัน" }).getAttribute("aria-checked")).toBe("true");
    fireEvent.change(name, { target: { value: "กาแฟเย็น" } });
    fireEvent.click(screen.getByRole("button", { name: "ลบคำ ลาเต้" }));
    fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));

    expect(await screen.findByText("บันทึกหมวด กาแฟเย็น เรียบร้อยแล้ว")).toBeTruthy();
    expect(call()).toEqual(["PATCH", "/api/me/categories/4", "tok", { name: "กาแฟเย็น", icon: "coffee", hue: "amber", keywords: [] }]);
    expect(bump).toHaveBeenCalledOnce();
  });

  it("deletes only after an explicit confirmation step", async () => {
    state.send.mockResolvedValue({ moved: 3, moved_to: "อื่นๆ" });
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "แก้ไขหมวด กาแฟ" }));
    fireEvent.click(screen.getByRole("button", { name: "ลบหมวดนี้" }));
    expect(state.send).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toContain("อื่นๆ");

    // Cancelling the confirm step sends nothing.
    fireEvent.click(within(screen.getByRole("alert")).getByRole("button", { name: "ยกเลิก" }));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(state.send).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "ลบหมวดนี้" }));
    fireEvent.click(screen.getByRole("button", { name: "ยืนยันลบ" }));
    expect(await screen.findByText("ลบหมวด กาแฟ เรียบร้อยแล้ว ย้าย 3 รายการไปที่ อื่นๆ")).toBeTruthy();
    expect(call()).toEqual(["DELETE", "/api/me/categories/4", "tok", { confirm: true }]);
    expect(bump).toHaveBeenCalledOnce();
  });

  it("shows a 422 name message under the name field and reuses request_id on an identical retry", async () => {
    state.send.mockRejectedValue(new ApiError(422, "INVALID_FIELD", "name", "ชื่อนี้ซ้ำกับหมวดตั้งต้น ลองใช้ชื่ออื่นครับ"));
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "เพิ่มหมวด" }));
    const name = screen.getByLabelText("ชื่อหมวด") as HTMLInputElement;
    fireEvent.change(name, { target: { value: "อาหาร" } });
    fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));

    const hint = await screen.findByText("ชื่อนี้ซ้ำกับหมวดตั้งต้น ลองใช้ชื่ออื่นครับ");
    expect(name.parentElement?.contains(hint)).toBe(true);
    expect(name.getAttribute("aria-invalid")).toBe("true");
    expect(bump).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    await screen.findByText("ชื่อนี้ซ้ำกับหมวดตั้งต้น ลองใช้ชื่ออื่นครับ");
    expect(state.send).toHaveBeenCalledTimes(2);
    expect(call(1)[3].request_id).toBe(call(0)[3].request_id);

    fireEvent.change(name, { target: { value: "ชาไข่มุก" } });
    fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    await vi.waitFor(() => expect(state.send).toHaveBeenCalledTimes(3));
    expect(call(2)[3].request_id).not.toBe(call(0)[3].request_id);
  });

  it("checks the name before sending anything", () => {
    render(<Harness />);
    fireEvent.click(screen.getByRole("button", { name: "เพิ่มหมวด" }));
    fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    expect(screen.getByText("กรุณาระบุชื่อหมวด")).toBeTruthy();
    expect(state.send).not.toHaveBeenCalled();
  });
});
