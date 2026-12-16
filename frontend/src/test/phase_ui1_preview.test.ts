import { afterEach, expect, it, vi } from "vitest";
import type { Accounts, MonthTransactions, Savings, Summary, TransactionItem } from "../api";

const signal = new AbortController().signal;
const network = vi.fn();

// The switches are read once when the module loads, so each test loads it again under its URL.
async function preview(query: string) {
  window.history.replaceState({}, "", `/app/summary?preview=1${query}`);
  vi.resetModules();
  vi.stubGlobal("fetch", network);
  const api = await import("../api");
  const read = <T,>(path: string) => api.getMe<T>(path, "fixture", signal);
  return { ...api, read };
}

const add = {
  request_id: "a".repeat(32), transaction_type: "expense" as const, amount_baht: "50.5", category: "อาหาร",
  description: "ชาเย็น", occurred_on: "2026-12-13", occurred_time: null,
};

afterEach(() => {
  // Nothing may reach the network in preview, whatever the switches.
  expect(network).not.toHaveBeenCalled();
  network.mockClear();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
});

it("still refuses every write without &write=ok", async () => {
  const { sendMe, read } = await preview("");
  const writes = [
    sendMe("POST", "/api/me/transactions", "t", add),
    sendMe("PATCH", "/api/me/transactions/1", "t", add),
    sendMe("DELETE", "/api/me/transactions/1", "t"),
    sendMe("POST", "/api/me/savings/progress", "t", { request_id: "b".repeat(32), amount_baht: "100" }),
  ];
  for (const write of writes) {
    await expect(write).rejects.toMatchObject({ code: "CONFLICT", detail: "โหมดตัวอย่างไม่บันทึกข้อมูล" });
  }
  await expect(read<Summary>("/api/me/summary")).resolves.toMatchObject({ transaction_count: 19 });
});

it("adds, edits and deletes in memory with &write=ok, once per request_id", async () => {
  const { sendMe, read } = await preview("&write=ok");
  const before = await read<Summary>("/api/me/summary");
  const created = await sendMe<TransactionItem>("POST", "/api/me/transactions", "t", add);
  expect(created).toMatchObject({ amount_baht: "50.50", description: "ชาเย็น" });
  await expect(sendMe("POST", "/api/me/transactions", "t", add)).resolves.toEqual(created);
  const month = () => read<MonthTransactions>("/api/me/transactions?month=2026-12").then((data) => data.items);
  expect((await month())[0]).toEqual(created);
  expect((await month()).filter((row) => row.description === "ชาเย็น")).toHaveLength(1);
  const after = await read<Summary>("/api/me/summary");
  expect(after.transaction_count).toBe(before.transaction_count + 1);
  expect(after.expense_baht).not.toBe(before.expense_baht);

  const path = `/api/me/transactions/${created!.id}`;
  await sendMe("PATCH", path, "t", { ...add, amount_baht: "75" });
  await expect(read<TransactionItem>(path)).resolves.toMatchObject({ amount_baht: "75.00" });
  await expect(sendMe("DELETE", path, "t")).resolves.toBeNull();
  await expect(read(path)).rejects.toMatchObject({ status: 404 });
  await expect(sendMe("DELETE", path, "t")).rejects.toMatchObject({ status: 404 });
  await expect(read<Summary>("/api/me/summary")).resolves.toEqual(before);
});

it("moves account balances with the rows, and lands a later date on the fixtures' today", async () => {
  const { sendMe, read } = await preview("&write=ok");
  const balance = async (id: number) => (await read<Accounts>("/api/me/accounts")).items.find((item) => item.id === id)!.balance_baht;
  expect(await balance(2)).toBe("3250.50");
  expect(await balance(3)).toBe("-840.00");
  const created = await sendMe<TransactionItem>("POST", "/api/me/transactions", "t",
    { ...add, request_id: "c".repeat(32), account_id: 2, occurred_on: "2027-01-05" });
  expect(created!.occurred_on).toBe("2026-12-13");
  expect(await balance(2)).toBe("3200.00");
});

it("saves savings progress in memory, once per request_id", async () => {
  const { sendMe, read } = await preview("&write=ok");
  const body = { request_id: "d".repeat(32), amount_baht: "100" };
  await sendMe("POST", "/api/me/savings/progress", "t", body);
  await sendMe("POST", "/api/me/savings/progress", "t", body);
  await expect(read<Savings>("/api/me/savings")).resolves.toMatchObject({
    goal: { saved_baht: "4750.50", remaining_baht: "7249.50", progress_percent: "39.58" },
  });
});

it("refuses writes that &write=ok does not cover", async () => {
  const { sendMe } = await preview("&write=ok");
  await expect(sendMe("PUT", "/api/me/savings", "t", { title: "x", target_baht: "1", deadline: null }))
    .rejects.toMatchObject({ code: "CONFLICT" });
  await expect(sendMe("POST", "/api/me/delete-all", "t", {})).rejects.toMatchObject({ code: "CONFLICT" });
});

it("waits &delay before reads and enabled writes, and not before refusals", async () => {
  const { sendMe, read } = await preview("&write=ok&delay=800");
  vi.useFakeTimers();
  for (const [request, waits] of [
    [() => read("/api/me/summary"), true],
    [() => sendMe("POST", "/api/me/transactions", "t", add), true],
    [() => sendMe("POST", "/api/me/feedback", "t", { request_id: "e".repeat(32), rating: 5, comment: null }), false],
  ] as const) {
    let settled = false;
    const pending = request().then(() => { settled = true; }, () => { settled = true; });
    // Let the lazy fixtures import finish; its timer is the only thing left to wait for.
    await vi.dynamicImportSettled();
    await vi.advanceTimersByTimeAsync(799);
    expect(settled).toBe(!waits);
    await vi.advanceTimersByTimeAsync(1);
    await pending;
    expect(settled).toBe(true);
  }
});

it("caps &delay at 5000 and ignores what is not a number", async () => {
  for (const [query, expected] of [["&delay=99999", 5000], ["&delay=-5", 0], ["&delay=abc", 0], ["&delay=1200", 1200]] as const) {
    await preview(query);
    expect((await import("../dev/switches")).previewDelay).toBe(expected);
  }
});

it("ends a delayed read when its page is left", async () => {
  const { getMe } = await preview("&delay=5000");
  const controller = new AbortController();
  const pending = getMe("/api/me/summary", "fixture", controller.signal);
  const rejected = expect(pending).rejects.toMatchObject({ name: "AbortError" });
  await vi.dynamicImportSettled();
  controller.abort();
  await rejected;
});

it("fails every read with &fail=read", async () => {
  const { read } = await preview("&fail=read");
  for (const path of ["/api/me/summary", "/api/me/insights", "/api/me/savings"]) {
    await expect(read(path)).rejects.toMatchObject({ status: 503, code: "DATA_UNAVAILABLE" });
  }
});

it("leaves every switch off outside preview", async () => {
  window.history.replaceState({}, "", "/app/summary?write=ok&fail=read&delay=900");
  vi.resetModules();
  const switches = await import("../dev/switches");
  expect([switches.previewDelay, switches.previewWriteOk, switches.previewFailRead]).toEqual([0, false, false]);
});
