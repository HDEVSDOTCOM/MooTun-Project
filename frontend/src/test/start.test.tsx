import { readFileSync } from "node:fs";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import type { Categories } from "../api";
import { visibleCategories } from "../category_lookup";
import { categoryOptions } from "../components/EditSheet";
import { previewRead } from "../dev/fixtures";
import { forgetStart, SOURCES, START_RECEIPT } from "../routes/Start";

const chat = vi.hoisted(() => ({ can: true, send: vi.fn(async (_text: string) => true), close: vi.fn() }));
vi.mock("../dev/mode", () => ({ previewMode: false, previewSheet: "" }));
vi.mock("../liff", () => ({
  initLiff: vi.fn(async () => {}), idToken: () => "test-token", isInitialized: () => true, login: vi.fn(),
  tripFundUrl: () => null, canSendToChat: () => chat.can, sendChatMessage: chat.send, closeWindow: chat.close,
}));
vi.mock("react-chartjs-2", () => ({ Bar: () => <canvas />, Line: () => <canvas /> }));

const TITLES = {
  categories: "หมวดหมู่ที่ใช้บ่อย", money: "ขณะนี้มีเงินเท่าใด", goal: "เป้าหมายการออมแรก",
  ai: "ต้องการให้ AI ช่วยอ่านข้อความหรือไม่", source: "รู้จักหมูตุ๋นจากช่องทางใด", done: "พร้อมใช้งานแล้ว",
};
const COMPLETE = "/api/me/onboarding/complete";

type Write = { method: string; path: string; body: Record<string, unknown> };
let writes: Write[];
let reads: string[];
let ai: boolean;
let refuse: string | null;
let hidden: string[];
let scenario: "empty" | "full";

async function server(path: string, init?: RequestInit): Promise<Response> {
  if (init?.method) {
    if (refuse === path) return Response.json({ code: "DATA_UNAVAILABLE", message: "x" }, { status: 503 });
    const body = JSON.parse(String(init.body));
    writes.push({ method: init.method, path, body });
    if (path === "/api/me/category-visibility") hidden = [...body.expense_hidden, ...body.income_hidden];
    return Response.json({});
  }
  reads.push(path);
  const data = previewRead(path, scenario);
  if (path === "/api/me/onboarding") return Response.json({ ...(data as object), ai_available: ai });
  if (path === "/api/me/categories") {
    const categories = data as Categories;
    return Response.json({ ...categories, items: categories.items?.map((item) => ({ ...item, hidden: hidden.includes(item.name) })) });
  }
  return Response.json(data);
}

const open = (path = "/app/start") => {
  window.history.replaceState({}, "", path);
  return render(<App />);
};
const at = (step: keyof typeof TITLES) => screen.findByRole("heading", { name: TITLES[step] });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const next = async () => {
  const button = screen.getByRole<HTMLButtonElement>("button", { name: "ถัดไป" });
  await waitFor(() => expect(button.disabled).toBe(false));
  fireEvent.click(button);
};
async function skipTo(step: keyof typeof TITLES) {
  for (const name of (Object.keys(TITLES) as (keyof typeof TITLES)[]).filter((key) => ai || key !== "ai")) {
    await at(name);
    if (name === step) return;
    press("ข้าม");
  }
}

beforeEach(() => {
  writes = [];
  reads = [];
  ai = true;
  refuse = null;
  hidden = [];
  scenario = "empty";
  chat.can = true;
  chat.send.mockReset().mockResolvedValue(true);
  chat.close.mockReset();
  window.localStorage.clear();
  forgetStart();
  vi.stubGlobal("fetch", vi.fn(server));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
});

describe("walking through the start page", () => {
  it("can skip every step and still finish, saving nothing but the completion", async () => {
    open();
    await at("categories");
    expect(screen.queryByRole("navigation")).toBeNull();
    expect(screen.queryByRole("button", { name: "เพิ่มรายการ" })).toBeNull();
    expect(screen.getByRole("progressbar").getAttribute("aria-valuetext")).toBe("ขั้นที่ 1 จาก 5");
    await skipTo("done");
    expect(writes).toEqual([]);

    press("บันทึกในแชต");
    await waitFor(() => expect(chat.close).toHaveBeenCalledOnce());
    expect(writes).toEqual([{ method: "POST", path: COMPLETE, body: { request_id: expect.stringMatching(/^[0-9a-f]{32}$/), source: null } }]);
    expect(chat.send.mock.calls).toEqual([[START_RECEIPT]]);
    expect(window.localStorage.getItem("mootun:start-step")).toBeNull();
  });

  it("has no AI step, and asks nothing about it, when AI is off", async () => {
    ai = false;
    open();
    await at("categories");
    expect(screen.getByRole("progressbar").getAttribute("aria-valuetext")).toBe("ขั้นที่ 1 จาก 4");
    press("ข้าม");
    press("ข้าม");
    await at("goal");
    press("ข้าม");
    await at("source");
    expect(reads).not.toContain("/api/me/ai-consent");
  });

  it("saves each answer as soon as ถัดไป is pressed and replays the same completion at the end", async () => {
    open();
    await at("categories");
    fireEvent.click(await screen.findByRole("button", { name: "ที่พัก" }));
    await next();

    await at("money");
    fireEvent.change(await screen.findByLabelText("ยอดเงิน (บาท)"), { target: { value: "๒,๕๐๐.50" } });
    await next();

    await at("goal");
    fireEvent.change(await screen.findByLabelText("ชื่อเป้าหมาย"), { target: { value: " ทริปปลายปี " } });
    fireEvent.change(screen.getByLabelText("ยอดเป้าหมาย (บาท)"), { target: { value: "12,000" } });
    await next();

    await at("ai");
    fireEvent.click(await screen.findByRole("radio", { name: "ยินยอม" }));
    await next();

    await at("source");
    fireEvent.click(screen.getByRole("radio", { name: "TikTok" }));
    await next();
    await at("done");

    expect(writes.map(({ method, path, body }) => [method, path, body])).toEqual([
      ["PUT", "/api/me/category-visibility", { expense_hidden: ["ที่พัก"], income_hidden: [] }],
      ["PATCH", "/api/me/accounts/main", { name: "บัญชีหลัก", kind: "cash", icon: "other", hue: "violet", opening_balance_baht: "2500.50" }],
      ["PUT", "/api/me/savings", { title: "ทริปปลายปี", target_baht: "12000", deadline: null }],
      ["PUT", "/api/me/ai-consent", { consented: true }],
      ["POST", COMPLETE, { request_id: expect.any(String), source: "tiktok" }],
    ]);
    press("บันทึกในแชต");
    await waitFor(() => expect(chat.close).toHaveBeenCalledOnce());
    expect(writes).toHaveLength(6);
    expect(writes[5]).toEqual(writes[4]);
  });

  it("shows the earlier answers when opened again and writes only what changed", async () => {
    scenario = "full";
    hidden = ["บันเทิง"];
    open();
    await at("categories");
    expect((await screen.findByRole("button", { name: "บันเทิง" })).getAttribute("aria-pressed")).toBe("false");
    await next();
    await at("money");
    expect((await screen.findByLabelText<HTMLInputElement>("ยอดเงินก่อนรายการแรก (บาท)")).value).toBe("0");
    await next();
    await at("goal");
    const target = await screen.findByLabelText<HTMLInputElement>("ยอดเป้าหมาย (บาท)");
    expect([screen.getByLabelText<HTMLInputElement>("ชื่อเป้าหมาย").value, target.value]).toEqual(["เงินเก็บไปเที่ยวเชียงใหม่", "12000"]);
    expect(writes).toEqual([]);
    fireEvent.change(target, { target: { value: "15000" } });
    await next();
    await at("ai");
    expect((await screen.findByRole<HTMLInputElement>("radio", { name: "ยินยอม" })).checked).toBe(true);
    await next();
    await at("source");
    expect(screen.getByRole<HTMLInputElement>("radio", { name: "เพื่อนแนะนำ" }).checked).toBe(true);
    await next();
    await at("done");
    // The goal's deadline is not asked here, so it must survive.
    expect(writes).toEqual([{ method: "PUT", path: "/api/me/savings",
      body: { title: "เงินเก็บไปเที่ยวเชียงใหม่", target_baht: "15000", deadline: "2027-05-15" } }]);
    press("บันทึกในแชต");
    await waitFor(() => expect(writes[1]?.body.source).toBe("friend"));
  });
});

describe("categories", () => {
  it("hides and shows again, for both types, but never the fallback or the user's own", async () => {
    open();
    await at("categories");
    const tile = await screen.findByRole("button", { name: /^อาหาร/ });
    expect(screen.queryByRole("button", { name: /^อื่นๆ/ })).toBeNull();
    expect(screen.getByText("แสดงเสมอ")).toBeTruthy();
    expect(screen.queryByText("กาแฟ")).toBeNull();
    fireEvent.click(tile);
    expect(tile.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(screen.getByRole("radio", { name: "รายรับ" }));
    fireEvent.click(screen.getByRole("button", { name: "ขายของ" }));
    await next();
    await at("money");
    press("ย้อนกลับ");
    await at("categories");
    const again = await screen.findByRole("button", { name: /^อาหาร/ });
    expect(again.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(again);
    await next();
    await at("money");
    expect(writes.map(({ body }) => body)).toEqual([
      { expense_hidden: ["อาหาร"], income_hidden: ["ขายของ"] },
      { expense_hidden: [], income_hidden: ["ขายของ"] },
    ]);
  });

  it("leaves hidden categories out of the add picker", async () => {
    hidden = ["อาหาร", "เดินทาง"];
    open("/app/summary");
    fireEvent.click(await screen.findByRole("button", { name: "เพิ่มรายการ" }));
    const picker = await within(screen.getByRole("dialog")).findByLabelText<HTMLSelectElement>("หมวด");
    const names = Array.from(picker.options, (option) => option.value);
    expect(names).not.toContain("อาหาร");
    expect(names).toEqual(expect.arrayContaining(["อื่นๆ", "กาแฟ"]));
    expect(picker.value).toBe("ที่พัก");
  });

  it("keeps a row's own category in the edit picker even when it is hidden", () => {
    const data = previewRead("/api/me/categories") as Categories;
    const categories = { ...data, items: data.items?.map((item) => ({ ...item, hidden: item.name === "อาหาร" })) };
    expect(visibleCategories(categories, "expense")).not.toContain("อาหาร");
    const row = { id: 1, transaction_type: "expense" as const, amount_baht: "50.00", category: "อาหาร", description: null,
      occurred_on: "2026-12-13", occurred_time: null, created_at: "2026-12-13T00:00:00Z" };
    expect(categoryOptions(categories, "expense", row)[0]).toBe("อาหาร");
    expect(categoryOptions(categories, "expense", { ...row, category: "ที่พัก" })).not.toContain("อาหาร");
    expect(categoryOptions(categories, "income", row)).toEqual(categories.income);
  });
});

describe("finishing without a chat", () => {
  it("goes to the summary, with no error, when LINE refuses the message", async () => {
    chat.send.mockResolvedValue(false);
    open();
    await skipTo("done");
    press("บันทึกในแชต");
    await waitFor(() => expect(window.location.pathname).toBe("/app/summary"));
    expect(await screen.findByRole("navigation", { name: "เมนูหลัก" })).toBeTruthy();
    expect(chat.close).not.toHaveBeenCalled();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("names the summary on the button when there is no chat to send to", async () => {
    chat.can = false;
    chat.send.mockResolvedValue(false);
    open();
    await skipTo("done");
    expect(screen.queryByRole("button", { name: "บันทึกในแชต" })).toBeNull();
    press("ไปหน้าสรุป");
    await waitFor(() => expect(window.location.pathname).toBe("/app/summary"));
    expect(writes.map(({ path }) => path)).toEqual([COMPLETE]);
  });
});

describe("interruptions", () => {
  it("continues on the same step with what was typed after the app was hidden", async () => {
    open();
    await skipTo("money");
    fireEvent.change(await screen.findByLabelText("ยอดเงิน (บาท)"), { target: { value: "750" } });
    cleanup(); // what hiding the app does to the page
    open();
    await at("money");
    expect((await screen.findByLabelText<HTMLInputElement>("ยอดเงิน (บาท)")).value).toBe("750");
    // Only the step's name is stored on the device, never an answer.
    expect(Object.keys(window.localStorage).filter((key) => key.startsWith("mootun:start")).map((key) => window.localStorage.getItem(key)))
      .toEqual(["money"]);
  });

  it("keeps a newer answer when an earlier save lands late", async () => {
    let land = () => {};
    vi.stubGlobal("fetch", vi.fn(async (path: string, init?: RequestInit) => {
      if (init?.method === "PATCH") await new Promise<void>((resolve) => { land = resolve; });
      return server(path, init);
    }));
    open();
    await skipTo("money");
    fireEvent.change(await screen.findByLabelText("ยอดเงิน (บาท)"), { target: { value: "750" } });
    await next();
    cleanup();
    open();
    fireEvent.change(await screen.findByLabelText("ยอดเงิน (บาท)"), { target: { value: "900" } });
    land();
    await waitFor(() => expect(writes).toHaveLength(1));
    cleanup();
    open();
    expect((await screen.findByLabelText<HTMLInputElement>("ยอดเงิน (บาท)")).value).toBe("900");
  });

  it("moves past an AI step that is gone since the last visit", async () => {
    window.localStorage.setItem("mootun:start-step", "ai");
    ai = false;
    open();
    await at("source");
  });

  it("stays on the step when saving fails, and skipping drops the unsaved answer", async () => {
    refuse = "/api/me/accounts/main";
    open();
    await skipTo("money");
    fireEvent.change(await screen.findByLabelText("ยอดเงิน (บาท)"), { target: { value: "750" } });
    await next();
    expect((await screen.findByRole("alert")).textContent).toContain("บันทึกไม่สำเร็จ");
    expect(screen.getByRole("heading", { name: TITLES.money })).toBeTruthy();
    press("ข้าม");
    await at("goal");
    expect(screen.queryByRole("alert")).toBeNull();
    press("ย้อนกลับ");
    expect((await screen.findByLabelText<HTMLInputElement>("ยอดเงิน (บาท)")).value).toBe("");
  });

  it.each([["", "กรุณากรอกจำนวนเงิน"], ["-5", "ยอดเงินต้องไม่น้อยกว่า 0 บาท"], ["1.234", "กรุณาระบุทศนิยมไม่เกิน 2 ตำแหน่ง"]])(
    "refuses %j as the balance without calling the server", async (value, message) => {
      open();
      await skipTo("money");
      fireEvent.change(await screen.findByLabelText("ยอดเงิน (บาท)"), { target: { value: "1" } });
      fireEvent.change(screen.getByLabelText("ยอดเงิน (บาท)"), { target: { value } });
      await next();
      expect(await screen.findByText(message)).toBeTruthy();
      expect(writes).toEqual([]);
    });
});

describe("AI consent", () => {
  it("is not asked on the tabs any more", async () => {
    open("/app/summary");
    await screen.findByRole("navigation", { name: "เมนูหลัก" });
    await waitFor(() => expect(reads).toContain("/api/me/transactions/recent"));
    expect(screen.queryByRole("button", { name: "ยินยอม" })).toBeNull();
    expect(reads).not.toContain("/api/me/ai-consent");
  });

  it("shows the full text and the notice, and needs a choice before it saves", async () => {
    open();
    await skipTo("ai");
    expect(await screen.findByText(/โดยไม่ส่ง LINE user ID และไม่บันทึกจนกว่าคุณจะกดบันทึก/)).toBeTruthy();
    expect(screen.getByText(/ผู้ให้บริการอาจนำสิ่งที่ส่งไป/)).toBeTruthy();
    for (const name of ["ยินยอม", "ไม่ใช้งาน"]) {
      expect(screen.getByRole<HTMLInputElement>("radio", { name }).checked).toBe(false);
    }
    await next();
    expect(await screen.findByText("กรุณาเลือก 1 ข้อ หรือกดข้าม")).toBeTruthy();
    expect(writes).toEqual([]);
    fireEvent.click(screen.getByRole("radio", { name: "ไม่ใช้งาน" }));
    await next();
    await at("source");
    expect(writes.map(({ body }) => body)).toEqual([{ consented: false }]);
  });
});

it("matches the server's source list and the bot's closing command", () => {
  const list = readFileSync("../webapp_edit.py", "utf8").match(/ONBOARDING_SOURCES = \(([\s\S]*?)\n\)/)?.[1] ?? "";
  expect(SOURCES.map(({ value }) => value)).toEqual([...list.matchAll(/"([a-z_]+)"/g)].map((match) => match[1]));
  expect(readFileSync("../app.py", "utf8")).toContain(`START_RECEIPT = "${START_RECEIPT}"`);
});
