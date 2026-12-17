import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { previewRead } from "../dev/fixtures";

const line = vi.hoisted(() => ({ token: "test-token" as string | null }));
vi.mock("../dev/mode", () => ({ previewMode: false, previewSheet: "" }));
vi.mock("../liff", () => ({
  initLiff: vi.fn(async () => {}), idToken: () => line.token, isInitialized: () => true,
  login: vi.fn(), tripFundUrl: () => null, canSendToChat: () => false,
}));
vi.mock("react-chartjs-2", () => ({ Bar: () => <canvas />, Line: () => <canvas /> }));

let writes: { method: string; path: string; body: Record<string, unknown> }[];
let answer: (path: string) => Promise<Response>;
const stored = vi.spyOn(Storage.prototype, "setItem");

beforeEach(() => {
  writes = [];
  answer = async () => Response.json({});
  line.token = "test-token";
  vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
    if (!init?.method) return Response.json(previewRead(path));
    writes.push({ method: init.method, path, body: JSON.parse(String(init.body)) });
    return answer(path);
  }));
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  stored.mockClear();
});

afterEach(() => {
  cleanup();
  setHidden(false);
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
});

function setHidden(value: boolean) {
  Object.defineProperty(document, "hidden", { configurable: true, get: () => value });
}
async function turn(hidden: boolean) {
  setHidden(hidden);
  await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
}
async function awayAndBack() {
  await turn(true);
  expect(screen.queryByRole("dialog")).toBeNull();
  await turn(false);
}

const tap = async (name: string | RegExp) => { await act(async () => { fireEvent.click(screen.getByRole("button", { name })); }); };
const field = (label: string) => screen.getByLabelText(label, { exact: true }) as HTMLInputElement;
const type = (label: string, value: string) => fireEvent.change(field(label), { target: { value } });
const question = () => screen.queryByRole("alertdialog");

const editors = {
  accounts: { row: "จัดการบัญชี", item: /^เงินเก็บ/, add: "เพิ่มบัญชี", name: "ชื่อบัญชี", value: "เงินเก็บ", list: "จัดการบัญชี", edit: "แก้ไขบัญชี", back: "กลับ", save: "บันทึกบัญชี" },
  categories: { row: /^จัดการหมวดหมู่/, item: "แก้ไขหมวด กาแฟ", add: "เพิ่มหมวด", name: "ชื่อหมวด", value: "กาแฟ", list: "หมวดหมู่", edit: "แก้ไขหมวด", back: "ยกเลิก", save: "บันทึก" },
} as const;

describe.each(Object.entries(editors))("the editor of %s", (_, ui) => {
  async function open(target: string | RegExp = ui.item) {
    window.history.replaceState({}, "", "/app/settings");
    render(<App />);
    fireEvent.click(await screen.findByRole("button", { name: ui.row }));
    await screen.findByRole("button", { name: ui.item });
    await tap(target);
  }

  it.each(["ปิด", "Escape", "back"])("asks before %s throws typed text away", async (way) => {
    await open();
    const leave = async () => {
      if (way === "Escape") await act(async () => { fireEvent.keyDown(window, { key: "Escape" }); });
      else await tap(way === "back" ? ui.back : way);
    };
    type(ui.name, "ชื่อใหม่");
    await leave();
    expect(question()!.textContent).toContain("ละทิ้งข้อมูลที่กรอกไว้หรือไม่");
    await tap("กรอกต่อ");
    expect(question()).toBeNull();
    expect(field(ui.name).value).toBe("ชื่อใหม่");
    await leave();
    await tap("ละทิ้ง");
    expect(question()).toBeNull();
    // Back goes to the list of the same sheet; the others close it.
    if (way === "back") expect(screen.getByRole("dialog", { name: ui.list })).toBeTruthy();
    else expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("goes back without a question when nothing was typed, or it was typed back", async () => {
    await open();
    type(ui.name, "ชื่อใหม่");
    type(ui.name, ui.value);
    await tap(ui.back);
    expect(question()).toBeNull();
    expect(screen.getByRole("dialog", { name: ui.list })).toBeTruthy();
  });

  it("comes back with what was typed after the app was hidden, in memory only", async () => {
    await open();
    type(ui.name, "ชื่อใหม่");
    await awayAndBack();
    await screen.findByRole("dialog", { name: ui.edit });
    expect((await screen.findByLabelText(ui.name) as HTMLInputElement).value).toBe("ชื่อใหม่");
    // Still compared with the saved name, so leaving asks.
    await tap("ปิด");
    expect(question()).toBeTruthy();
    expect(JSON.stringify(stored.mock.calls)).not.toContain("ชื่อใหม่");
  });

  it("forgets the draft once the sheet is closed", async () => {
    await open();
    type(ui.name, "ชื่อใหม่");
    await tap("ปิด");
    await tap("ละทิ้ง");
    await awayAndBack();
    await screen.findByRole("button", { name: ui.row });
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: ui.row }));
    fireEvent.click(await screen.findByRole("button", { name: ui.item }));
    expect(field(ui.name).value).toBe(ui.value);
  });

  it("forgets the draft when the sign-in is lost", async () => {
    await open();
    type(ui.name, "ชื่อใหม่");
    await turn(true);
    line.token = null;
    await turn(false);
    await screen.findByRole("button", { name: "เข้าสู่ระบบ LINE" });
    line.token = "someone-else";
    await tap("ลองอีกครั้ง");
    await screen.findByRole("button", { name: ui.row });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("adds one row when the answer was lost while the app was hidden", async () => {
    answer = async () => { throw new TypeError("Failed to fetch"); };
    await open(ui.add);
    type(ui.name, "ใหม่");
    await tap(ui.save);
    expect(screen.getByRole("alert").textContent).toContain("ไม่สำเร็จ");
    await awayAndBack();
    answer = async () => Response.json({}, { status: 201 });
    await screen.findByLabelText(ui.name);
    await tap(ui.save);
    await waitFor(() => expect(screen.getByRole("dialog", { name: ui.list })).toBeTruthy());
    expect(writes).toHaveLength(2);
    expect(writes[0].body.request_id).toMatch(/^[a-f0-9]{32}$/);
    expect(writes[1].body).toEqual(writes[0].body);
  });

  it("edits the row of a first try whose answer was lost, instead of adding a second one", async () => {
    answer = async () => { throw new TypeError("Failed to fetch"); };
    await open(ui.add);
    type(ui.name, "ก่อน");
    await tap(ui.save);
    answer = async () => Response.json({ id: 77 });
    await awayAndBack();
    await screen.findByLabelText(ui.name);
    type(ui.name, "หลัง");
    await tap(ui.save);
    expect(await screen.findByRole("dialog", { name: ui.list })).toBeTruthy();
    expect(writes.map(({ method }) => method)).toEqual(["POST", "POST", "PATCH"]);
    expect(writes[1]).toEqual(writes[0]);
    expect(writes[2].path).toBe(`${writes[0].path}/77`);
    expect(writes[2].body.name).toBe("หลัง");
    expect(writes[2].body).not.toHaveProperty("request_id");
    expect(writes[2].body).not.toHaveProperty("transaction_type");
  });

  it("adds changed values as a new row once the first try is known to have saved nothing", async () => {
    answer = async () => { throw new TypeError("Failed to fetch"); };
    await open(ui.add);
    type(ui.name, "ก่อน");
    await tap(ui.save);
    answer = async () => (writes.length === 2
      ? Response.json({ code: "INVALID_FIELD", field: "name", message: "ชื่อซ้ำ" }, { status: 422 })
      : Response.json({ id: 78 }, { status: 201 }));
    type(ui.name, "หลัง");
    await tap(ui.save);
    expect(await screen.findByRole("dialog", { name: ui.list })).toBeTruthy();
    expect(writes.map(({ method, body }) => [method, body.name])).toEqual([["POST", "ก่อน"], ["POST", "ก่อน"], ["POST", "หลัง"]]);
    expect(writes[2].body.request_id).not.toBe(writes[0].body.request_id);
  });

  it("says that it is saving, and stays open until the answer", async () => {
    let finish = (_: Response) => {};
    answer = () => new Promise((resolve) => { finish = resolve; });
    await open();
    type(ui.name, "ชื่อใหม่");
    await tap(ui.save);
    expect(screen.getByRole("button", { name: "กำลังบันทึก…" }).matches(":disabled")).toBe(true);
    await tap("ปิด");
    expect(question()).toBeNull();
    expect(screen.getByRole("dialog", { name: ui.edit })).toBeTruthy();
    await act(async () => { finish(Response.json({})); });
    expect(await screen.findByRole("dialog", { name: ui.list })).toBeTruthy();
    expect(screen.getByRole("status").textContent).toContain("เรียบร้อยแล้ว");
  });

  it("takes the focus to the title with each view", async () => {
    await open();
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: ui.edit }));
    await tap(ui.back);
    expect(document.activeElement).toBe(screen.getByRole("heading", { name: ui.list }));
  });

  it("takes a refusal to its field and ties the message to it", async () => {
    await open(ui.add);
    await tap(ui.save);
    const input = field(ui.name);
    expect(document.activeElement).toBe(input);
    expect(input.getAttribute("aria-invalid")).toBe("true");
    expect(document.getElementById(input.getAttribute("aria-describedby")!)!.textContent).toMatch(/^กรุณา/);
    type(ui.name, "ใหม่");
    expect(input.getAttribute("aria-invalid")).toBe("false");
    expect(input.getAttribute("aria-describedby")).toBeNull();
  });
});

async function openItem(row: string | RegExp, item: string | RegExp) {
  window.history.replaceState({}, "", "/app/settings");
  render(<App />);
  fireEvent.click(await screen.findByRole("button", { name: row }));
  fireEvent.click(await screen.findByRole("button", { name: item }));
}

it("asks before archiving an account gives up what was typed", async () => {
  await openItem("จัดการบัญชี", /^เงินเก็บ/);
  type("ชื่อบัญชี", "ชื่อใหม่");
  await tap("เก็บถาวร");
  expect(writes).toHaveLength(0);
  await tap("ละทิ้ง");
  expect(writes).toEqual([{ method: "PATCH", path: "/api/me/accounts/2", body: expect.objectContaining({ name: "เงินเก็บ", archived: true }) }]);
  expect((await screen.findByRole("status")).textContent).toBe("เก็บบัญชีถาวรเรียบร้อยแล้ว");
});

it("names the action under way while a category's delete question is open", async () => {
  answer = () => new Promise(() => {});
  await openItem(/^จัดการหมวดหมู่/, "แก้ไขหมวด กาแฟ");
  await tap("ลบหมวดนี้");
  await tap("บันทึก");
  const labels = within(screen.getByRole("dialog")).getAllByRole("button").map((button) => button.textContent);
  expect(labels).toContain("กำลังบันทึก…");
  expect(labels).toContain("ยืนยันลบ");
});

it("keeps the word still in the keyword box in the draft", async () => {
  await openItem(/^จัดการหมวดหมู่/, "แก้ไขหมวด กาแฟ");
  fireEvent.change(screen.getByPlaceholderText("เช่น ลาเต้"), { target: { value: "มอคค่า" } });
  await awayAndBack();
  expect((await screen.findByPlaceholderText("เช่น ลาเต้") as HTMLInputElement).value).toBe("มอคค่า");
});

it("says that a category is gone, beside the values that could not be saved", async () => {
  answer = async () => Response.json({ code: "NOT_FOUND" }, { status: 404 });
  await openItem(/^จัดการหมวดหมู่/, "แก้ไขหมวด กาแฟ");
  type("ชื่อหมวด", "ชื่อใหม่");
  await tap("บันทึก");
  expect((await screen.findByRole("alert")).textContent).toContain("ไม่พบหมวดนี้");
  expect(field("ชื่อหมวด").value).toBe("ชื่อใหม่");
});
