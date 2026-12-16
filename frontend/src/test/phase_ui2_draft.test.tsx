import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import type { AddTransactionBody, EditBody, MonthTransactions, TransactionItem } from "../api";
import { previewRead } from "../dev/fixtures";
import { amountText } from "./amount_text";

const line = vi.hoisted(() => ({ token: "test-token" as string | null }));
vi.mock("../dev/mode", () => ({ previewMode: false, previewSheet: "" }));
vi.mock("../liff", () => ({
  initLiff: vi.fn(async () => {}), idToken: () => line.token, isInitialized: () => true,
  login: vi.fn(), tripFundUrl: () => null, canSendToChat: () => false,
}));
vi.mock("react-chartjs-2", () => ({ Bar: () => <canvas />, Line: () => <canvas /> }));

const ADD = "/api/me/transactions";
const PROPOSAL = "a1".repeat(16);

// What the next write meets: an answer, an answer lost on the way back, a request lost on the way
// there, one that stays open until `release` (and is refused then), or a refusal.
type Fate = "ok" | "answer lost" | "request lost" | "held" | "held, then refused" | Response;

let rows: Map<number, TransactionItem>;
let claims: Map<string, number>;
let fates: Fate[];
let writes: { method: string; path: string; body: Record<string, unknown> }[];
let reads: string[];
let release: () => void;
let offline: boolean;
const stored = vi.spyOn(Storage.prototype, "setItem");

const refuse = (status: number, code: string, field?: string, message?: string) =>
  Response.json({ code, field, message }, { status });

// POST and PATCH as webapp_routes.py answers them: a known request_id gets its own row again.
function apply(method: string, path: string, body: Record<string, unknown>): Response {
  const id = method === "POST" ? claims.get(String(body.request_id)) : Number(path.split("/").at(-1));
  if (method === "POST" && id !== undefined) {
    const row = rows.get(id);
    return row ? Response.json(row) : refuse(404, "NOT_FOUND");
  }
  if (method === "PATCH" && !rows.has(id!)) return refuse(404, "NOT_FOUND");
  const next = id ?? 1000 + claims.size;
  const entry = body as unknown as AddTransactionBody & EditBody;
  const row: TransactionItem = {
    id: next, transaction_type: entry.transaction_type, amount_baht: `${entry.amount_baht}.00`, category: entry.category,
    description: entry.description, occurred_on: "2026-12-13", occurred_time: entry.occurred_time, created_at: "2026-12-13T14:32:00+07:00",
    account_id: entry.account_id ?? null, to_account_id: entry.to_account_id ?? null,
  };
  rows.set(next, row);
  if (method === "POST") claims.set(entry.request_id, next);
  return Response.json(row, { status: method === "POST" ? 201 : 200 });
}

async function server(path: string, init?: RequestInit): Promise<Response> {
  if (!init?.method) {
    if (offline) throw new TypeError("Failed to fetch");
    reads.push(path);
    if (path === `/api/me/ai-proposals/${PROPOSAL}`) {
      return Response.json({ transaction_type: "income", amount_baht: "150.50", category: "เงินเดือน",
        description: "รายได้จากงาน", occurred_on: "2025-12-09", occurred_time: "14:30" });
    }
    const data = previewRead(path);
    if (!path.startsWith(`${ADD}?month=2026-12`)) return Response.json(data);
    return Response.json({ ...(data as MonthTransactions), items: [...rows.values(), ...(data as MonthTransactions).items] });
  }
  const body = JSON.parse(String(init.body)) as Record<string, unknown>;
  writes.push({ method: init.method, path, body });
  const fate = fates.shift() ?? "ok";
  if (fate instanceof Response) return fate;
  if (fate === "request lost") throw new TypeError("Failed to fetch");
  if (fate === "held, then refused") {
    await new Promise<void>((resolve) => { release = resolve; });
    return refuse(409, "CONFLICT");
  }
  const answer = apply(init.method, path, body);
  if (fate === "answer lost") throw new TypeError("Failed to fetch");
  if (fate === "held") await new Promise<void>((resolve) => { release = resolve; });
  return answer;
}

beforeEach(() => {
  rows = new Map();
  claims = new Map();
  fates = [];
  writes = [];
  reads = [];
  release = () => {};
  offline = false;
  line.token = "test-token";
  vi.stubGlobal("fetch", vi.fn(server));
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

async function hide() {
  setHidden(true);
  await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
}

async function show() {
  setHidden(false);
  await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
}

async function start(path = "/app/transactions") {
  window.history.replaceState({}, "", path);
  render(<App />);
  await screen.findByRole("button", { name: "เพิ่มรายการ" });
}

const field = (label: string) => screen.getByLabelText(label) as HTMLInputElement;
const type = (label: string, value: string) => fireEvent.change(field(label), { target: { value } });
const accountsReady = () => waitFor(() => expect(field("บัญชี").disabled).toBe(false));
const sheet = () => screen.findByRole("dialog", { name: "เพิ่มรายการ" });
const saveTap = async () => { await act(async () => { fireEvent.click(screen.getByRole("button", { name: "บันทึก" })); }); };
const kind = (name: string) => within(screen.getByRole("dialog")).getByRole("radio", { name });
const added = () => [...rows.values()].map(({ amount_baht, description, account_id }) => ({ amount_baht, description, account_id }));

async function openSheet() {
  fireEvent.click(screen.getByRole("button", { name: "เพิ่มรายการ" }));
  await screen.findByLabelText("จำนวนเงิน");
  await accountsReady();
}

async function back() {
  await show();
  await sheet();
  await screen.findByLabelText("จำนวนเงิน");
}

describe("the add sheet after the app was hidden", () => {
  it("comes back with everything typed, shows nothing while hidden and stores nothing", async () => {
    await start();
    await openSheet();
    fireEvent.click(kind("โอน"));
    type("จำนวนเงิน", "1234.5");
    type("บัญชีต้นทาง", "3");
    type("บัญชีปลายทาง", "2");
    type("รายละเอียด", "ชำระบัตร");
    type("วันที่", "2026-12-01");
    type("เวลา (ไม่บังคับ)", "09:45");

    await hide();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.body.innerHTML).not.toContain("1234.5");
    expect(document.body.innerHTML).not.toContain("ชำระบัตร");

    const before = reads.length;
    await back();
    expect(kind("โอน").getAttribute("aria-checked")).toBe("true");
    expect(field("จำนวนเงิน").value).toBe("1234.5");
    await waitFor(() => expect(field("บัญชีต้นทาง").value).toBe("3"));
    expect(field("บัญชีปลายทาง").value).toBe("2");
    expect(field("รายละเอียด").value).toBe("ชำระบัตร");
    expect(field("วันที่").value).toBe("2026-12-01");
    expect(field("เวลา (ไม่บังคับ)").value).toBe("09:45");
    // The page behind it is read again, and nothing was written anywhere.
    await waitFor(() => expect(reads.slice(before)).toEqual(expect.arrayContaining(
      ["/api/me/summary", "/api/me/transactions?month=2026-12", "/api/me/categories", "/api/me/accounts"])));
    expect(writes).toEqual([]);
    expect(stored).not.toHaveBeenCalled();
  });

  it("survives hiding again before it is back, and a reconnect that fails", async () => {
    await start();
    await openSheet();
    type("จำนวนเงิน", "80");
    await hide();
    setHidden(false);
    document.dispatchEvent(new Event("visibilitychange"));
    await hide();
    offline = true;
    await show();
    await screen.findByText(/เชื่อมต่อ LINE ไม่สำเร็จ/);
    expect(screen.queryByRole("dialog")).toBeNull();
    offline = false;
    fireEvent.click(screen.getByRole("button", { name: "ลองอีกครั้ง" }));
    await sheet();
    expect((await screen.findByLabelText<HTMLInputElement>("จำนวนเงิน")).value).toBe("80");
  });

  it("restores an AI proposal's values without reading the proposal again", async () => {
    await start(`/app/transactions?ai=${PROPOSAL}`);
    await sheet();
    await screen.findByLabelText("จำนวนเงิน");
    type("รายละเอียด", "แก้จากข้อเสนอ");
    await hide();
    await back();
    expect(field("จำนวนเงิน").value).toBe("150.50");
    expect(field("หมวด").value).toBe("เงินเดือน");
    expect(field("รายละเอียด").value).toBe("แก้จากข้อเสนอ");
    expect(field("วันที่").value).toBe("2025-12-09");
    expect(field("เวลา (ไม่บังคับ)").value).toBe("14:30");
    expect(reads.filter((path) => path.includes("ai-proposals"))).toHaveLength(1);
  });

  it("is forgotten once it was closed, or saved", async () => {
    await start();
    await openSheet();
    fireEvent.click(screen.getByRole("button", { name: "ปิด" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    await hide();
    await show();
    await screen.findByText("หนังสือเรียน");
    expect(screen.queryByRole("dialog")).toBeNull();

    await openSheet();
    type("จำนวนเงิน", "80");
    await saveTap();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull(), { timeout: 2000 });
    await hide();
    await show();
    await screen.findByText("หนังสือเรียน");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(added()).toHaveLength(1);
  });

  it("is forgotten when LINE sign-in is lost", async () => {
    await start();
    await openSheet();
    type("จำนวนเงิน", "80");
    await hide();
    line.token = null;
    await show();
    await screen.findByRole("button", { name: "เข้าสู่ระบบ LINE" });
    line.token = "another-user";
    fireEvent.click(screen.getByRole("button", { name: "ลองอีกครั้ง" }));
    await screen.findByText("หนังสือเรียน");
    expect(screen.queryByRole("dialog")).toBeNull();
    await openSheet();
    expect(field("จำนวนเงิน").value).toBe("");
  });

  it("is forgotten when a save answers 401", async () => {
    await start();
    await openSheet();
    type("จำนวนเงิน", "80");
    fates = [refuse(401, "UNAUTHORIZED")];
    await saveTap();
    await screen.findByRole("button", { name: "เข้าสู่ระบบ LINE" });
    fireEvent.click(screen.getByRole("button", { name: "ลองอีกครั้ง" }));
    await screen.findByText("หนังสือเรียน");
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("a save whose answer never arrived", () => {
  async function saveAndLose(fate: Fate) {
    await start();
    await openSheet();
    type("จำนวนเงิน", "80");
    type("บัญชี", "2");
    type("รายละเอียด", "ข้าวมันไก่");
    fates = [fate];
    await saveTap();
  }

  it.each(["held", "answer lost", "request lost"] as const)("makes one row from the same values (%s)", async (fate) => {
    await saveAndLose(fate);
    await hide();
    await back();
    expect(screen.getByRole("alert").textContent).toContain("ยังไม่ทราบผลการบันทึก");
    expect(field("จำนวนเงิน").value).toBe("80");
    await saveTap();
    await screen.findByText("บันทึกเรียบร้อยแล้ว");
    expect(writes).toHaveLength(2);
    expect(writes[1]).toEqual(writes[0]);
    expect(added()).toEqual([{ amount_baht: "80.00", description: "ข้าวมันไก่", account_id: 2 }]);
  });

  it("edits the saved row when the values changed since, the account included", async () => {
    await saveAndLose("held");
    await hide();
    await back();
    type("จำนวนเงิน", "95");
    await accountsReady();
    type("บัญชี", "main");
    await saveTap();
    await screen.findByText("บันทึกเรียบร้อยแล้ว");
    expect(writes.map(({ method, path }) => `${method} ${path}`)).toEqual([`POST ${ADD}`, `POST ${ADD}`, `PATCH ${ADD}/1000`]);
    expect(writes[1]).toEqual(writes[0]);
    expect(writes[2].body).toMatchObject({ amount_baht: "95", account_id: null });
    expect(writes[2].body).not.toHaveProperty("request_id");
    expect(added()).toEqual([{ amount_baht: "95.00", description: "ข้าวมันไก่", account_id: null }]);
  });

  it("does the same without leaving the page, and after the first request never got there", async () => {
    await saveAndLose("request lost");
    expect(screen.getByRole("alert").textContent).toContain("ระบบจะไม่บันทึกรายการซ้ำ");
    type("จำนวนเงิน", "95");
    await saveTap();
    await screen.findByText("บันทึกเรียบร้อยแล้ว");
    expect(added()).toEqual([{ amount_baht: "95.00", description: "ข้าวมันไก่", account_id: 2 }]);
  });

  it("sends the edit again when its answer is lost too, even if the first values are typed back", async () => {
    await saveAndLose("answer lost");
    type("จำนวนเงิน", "95");
    fates = ["ok", "answer lost"];
    await saveTap();
    expect(added()[0].amount_baht).toBe("95.00");
    type("จำนวนเงิน", "80");
    await saveTap();
    await screen.findByText("บันทึกเรียบร้อยแล้ว");
    expect(writes.map(({ method }) => method)).toEqual(["POST", "POST", "PATCH", "PATCH"]);
    expect(added()).toEqual([{ amount_baht: "80.00", description: "ข้าวมันไก่", account_id: 2 }]);
  });

  it("starts a new entry when the first row was deleted since", async () => {
    await saveAndLose("answer lost");
    rows.clear();
    type("จำนวนเงิน", "95");
    await saveTap();
    await screen.findByText("บันทึกเรียบร้อยแล้ว");
    expect(writes.map(({ method }) => method)).toEqual(["POST", "POST", "POST"]);
    expect(writes[2].body.request_id).not.toBe(writes[0].body.request_id);
    expect(added()).toEqual([{ amount_baht: "95.00", description: "ข้าวมันไก่", account_id: 2 }]);
  });

  it("keeps the first pair through a conflict and an unavailable server", async () => {
    await saveAndLose("answer lost");
    type("จำนวนเงิน", "95");
    fates = [refuse(409, "CONFLICT"), refuse(503, "DATA_UNAVAILABLE")];
    await saveTap();
    expect(screen.getByRole("alert").textContent).toContain("มีคำสั่งอื่นทำงานพร้อมกัน");
    await saveTap();
    await saveTap();
    await screen.findByText("บันทึกเรียบร้อยแล้ว");
    expect(new Set(writes.filter(({ method }) => method === "POST").map(({ body }) => body.request_id)).size).toBe(1);
    expect(added()).toHaveLength(1);
  });

  it("gives an entry that was refused outright a new request_id", async () => {
    await start();
    await openSheet();
    type("จำนวนเงิน", "80");
    fates = [refuse(422, "INVALID_FIELD", "category", "หมวดหมู่ไม่ถูกต้อง")];
    await saveTap();
    expect(screen.getByRole("alert").textContent).toBe("หมวดหมู่ไม่ถูกต้อง");
    type("หมวด", "เดินทาง");
    await saveTap();
    await screen.findByText("บันทึกเรียบร้อยแล้ว");
    expect(writes).toHaveLength(2);
    expect(writes[1].body.request_id).not.toBe(writes[0].body.request_id);
  });

  it("shows the field error of an unanswered save that is then refused, without a third request", async () => {
    await saveAndLose("request lost");
    fates = [refuse(404, "NOT_FOUND", "account_id", "ไม่พบบัญชี")];
    await saveTap();
    expect(screen.getByText("ไม่พบบัญชี")).toBeTruthy();
    expect(writes).toHaveLength(2);
    expect(rows.size).toBe(0);
  });

  it("does not come back when the answer arrived while the app was hidden", async () => {
    await saveAndLose("held");
    await hide();
    await act(async () => release());
    await show();
    expect(await screen.findByText("ข้าวมันไก่")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(writes).toHaveLength(1);
  });

  it("finishes by itself when the answer arrives late and nothing was changed", async () => {
    await saveAndLose("held");
    await hide();
    await back();
    await act(async () => release());
    await screen.findByText("บันทึกเรียบร้อยแล้ว");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull(), { timeout: 2000 });
    expect(writes).toHaveLength(1);
  });

  it("keeps what was typed since when the answer arrives late, then edits that row", async () => {
    await saveAndLose("held");
    await hide();
    await back();
    type("จำนวนเงิน", "95");
    await act(async () => release());
    expect(field("จำนวนเงิน").value).toBe("95");
    await saveTap();
    await screen.findByText("บันทึกเรียบร้อยแล้ว");
    expect(writes.map(({ method }) => method)).toEqual(["POST", "PATCH"]);
    expect(added()[0].amount_baht).toBe("95.00");
  });

  it("still knows the request_id when a try that was let go is refused late", async () => {
    await saveAndLose("held, then refused");
    await hide();
    await back();
    fates = ["answer lost"];
    await saveTap();
    expect(rows.size).toBe(1);
    await act(async () => release());
    await saveTap();
    await screen.findByText("บันทึกเรียบร้อยแล้ว");
    expect(new Set(writes.map(({ body }) => body.request_id)).size).toBe(1);
    expect(added()).toHaveLength(1);
  });

  it("refreshes the list behind it when it is let go, since the row may exist", async () => {
    await saveAndLose("answer lost");
    expect(screen.queryByText("ข้าวมันไก่")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "ปิด" }));
    fireEvent.click(screen.getByRole("button", { name: "ละทิ้ง" }));
    const list = await screen.findByText("ข้าวมันไก่");
    expect(within(list.closest("li")!).getByText(amountText("−฿80.00"))).toBeTruthy();
  });
});

describe("closing the add sheet", () => {
  const question = () => screen.queryByRole("alertdialog", { name: "ละทิ้งข้อมูลที่กรอกไว้หรือไม่" });
  const close = () => fireEvent.click(screen.getByRole("button", { name: "ปิด" }));
  const confirmation = vi.fn();
  beforeEach(() => vi.stubGlobal("confirm", confirmation));
  afterEach(() => expect(confirmation).not.toHaveBeenCalled());

  it("closes an untouched sheet at once and asks about a changed one", async () => {
    await start();
    await openSheet();
    // Looking around and coming back to the same choices changes nothing.
    fireEvent.click(kind("โอน"));
    type("บัญชีปลายทาง", "2");
    fireEvent.click(kind("รายจ่าย"));
    close();
    expect(screen.queryByRole("dialog")).toBeNull();

    await openSheet();
    type("รายละเอียด", "ข้าวมันไก่");
    close();
    expect(question()).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "กรอกต่อ" }));
    expect(field("รายละเอียด").value).toBe("ข้าวมันไก่");
    fireEvent.keyDown(window, { key: "Escape" });
    fireEvent.click(screen.getByRole("button", { name: "ละทิ้ง" }));
    expect(screen.queryByRole("dialog")).toBeNull();

    // Discarded for good: neither the next sheet nor a return to the app brings it back.
    await hide();
    await show();
    await screen.findByText("หนังสือเรียน");
    expect(screen.queryByRole("dialog")).toBeNull();
    await openSheet();
    expect(field("รายละเอียด").value).toBe("");
    expect(writes).toEqual([]);
  });

  it("compares with the proposal's own values, also after the app was hidden", async () => {
    await start(`/app/transactions?ai=${PROPOSAL}`);
    await screen.findByLabelText("จำนวนเงิน");
    await hide();
    await back();
    type("จำนวนเงิน", "200");
    await hide();
    await back();
    close();
    expect(question()).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "กรอกต่อ" }));
    type("จำนวนเงิน", "150.50");
    close();
    expect(question()).toBeNull();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("does not ask once the save went through", async () => {
    await start();
    await openSheet();
    type("จำนวนเงิน", "80");
    await saveTap();
    await screen.findByText("บันทึกเรียบร้อยแล้ว");
    close();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(question()).toBeNull();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull(), { timeout: 2000 });
  });

  it("drops the question when the awaited answer arrives under it", async () => {
    await start();
    await openSheet();
    type("จำนวนเงิน", "80");
    fates = ["held"];
    await saveTap();
    await hide();
    await back();
    close();
    expect(question()).toBeTruthy();
    await act(async () => release());
    expect(question()).toBeNull();
    expect(screen.getByText("บันทึกเรียบร้อยแล้ว")).toBeTruthy();
  });
});
