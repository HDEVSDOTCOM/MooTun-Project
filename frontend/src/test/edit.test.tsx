import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, type TransactionItem } from "../api";

const ITEM: TransactionItem = {
  id: 7, transaction_type: "expense", amount_baht: "50.00", category: "อาหารเก่า", description: "ข้าว",
  occurred_on: "2026-01-03", occurred_time: null, created_at: "2026-01-03T12:00:00+07:00",
};
const CATEGORIES = { expense: ["อาหาร", "เดินทาง", "อื่นๆ"], income: ["เงินเดือน", "รายรับอื่นๆ"] };

const state = vi.hoisted(() => ({
  item: null as unknown,
  itemError: null as unknown,
  send: vi.fn(),
  close: vi.fn(),
  chat: vi.fn(),
  requireAuth: vi.fn(),
}));

vi.mock("../session", () => ({
  useSession: () => ({ token: "tok", requireAuth: state.requireAuth }),
  useMe: (path: string) => (path === "/api/me/categories"
    ? { data: CATEGORIES, error: null, loading: false, retry: () => {} }
    : { data: state.item, error: state.itemError, loading: false, retry: () => {} }),
}));

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  sendMe: (...args: unknown[]) => state.send(...args),
}));

vi.mock("../liff", () => ({
  closeWindow: () => state.close(),
  sendToChat: (text: string) => state.chat(text),
}));

const { EditSheet, bangkokToday, deleteReceipt, rememberedEdit } = await import("../components/EditSheet");
const { AddSheet } = await import("../components/AddSheet");

function hidden(value: boolean) {
  Object.defineProperty(document, "hidden", { configurable: true, get: () => value });
}

function renderSheet(fromChat = false) {
  const onClose = vi.fn();
  const onChanged = vi.fn();
  render(<EditSheet id={7} fromChat={fromChat} onClose={onClose} onChanged={onChanged} />);
  return { onClose, onChanged };
}

function renderAddSheet() {
  const onClose = vi.fn();
  const onSaved = vi.fn();
  render(<AddSheet onClose={onClose} onSaved={onSaved} />);
  return { onClose, onSaved };
}

function options(): string[] {
  return Array.from((screen.getByLabelText("หมวด") as HTMLSelectElement).options).map((option) => option.value);
}

beforeEach(() => {
  state.item = ITEM;
  state.itemError = null;
  state.send = vi.fn(async () => ITEM);
  state.close = vi.fn();
  state.chat = vi.fn(async () => {});
  state.requireAuth = vi.fn();
});

afterEach(() => {
  cleanup();
  // Close any sheet a test left open so the next one starts clean.
  rememberedEdit.forget();
  vi.useRealTimers();
});

describe("EditSheet", () => {
  it("fills every field from the transaction", () => {
    renderSheet();
    expect((screen.getByLabelText("จำนวนเงิน") as HTMLInputElement).value).toBe("50.00");
    expect((screen.getByLabelText("หมวด") as HTMLSelectElement).value).toBe("อาหารเก่า");
    expect((screen.getByLabelText("รายละเอียด") as HTMLInputElement).value).toBe("ข้าว");
    expect((screen.getByLabelText("วันที่") as HTMLInputElement).value).toBe("2026-01-03");
    expect(screen.getByRole("radio", { name: "รายจ่าย" }).getAttribute("aria-checked")).toBe("true");
  });

  it("swaps categories with the type and restores a legacy category on the way back", () => {
    renderSheet();
    expect(options()).toEqual(["อาหารเก่า", "อาหาร", "เดินทาง", "อื่นๆ"]);
    fireEvent.click(screen.getByRole("radio", { name: "รายรับ" }));
    expect(options()).toEqual(["เงินเดือน", "รายรับอื่นๆ"]);
    expect((screen.getByLabelText("หมวด") as HTMLSelectElement).value).toBe("รายรับอื่นๆ");
    fireEvent.click(screen.getByRole("radio", { name: "รายจ่าย" }));
    expect((screen.getByLabelText("หมวด") as HTMLSelectElement).value).toBe("อาหารเก่า");
  });

  it("normalizes grouped and Thai-digit amounts before sending and returns to chat", async () => {
    vi.useFakeTimers();
    const { onClose, onChanged } = renderSheet(true);
    fireEvent.change(screen.getByLabelText("จำนวนเงิน"), { target: { value: " ๑,๒๐๐.๕๐ " } });
    fireEvent.change(screen.getByLabelText("รายละเอียด"), { target: { value: "  " } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    });
    expect(state.send).toHaveBeenCalledWith("PATCH", "/api/me/transactions/7", "tok", {
      transaction_type: "expense", amount_baht: "1200.50", category: "อาหารเก่า", description: null,
      occurred_on: "2026-01-03", occurred_time: null,
    });
    expect(screen.getByRole("status").textContent).toContain("บันทึกเรียบร้อยแล้ว");
    await act(async () => vi.advanceTimersByTime(800));
    expect(state.chat).toHaveBeenCalledWith("แก้รายการ #7 แล้ว");
    expect(state.chat.mock.invocationCallOrder[0]).toBeLessThan(state.close.mock.invocationCallOrder[0]);
    expect(state.close).toHaveBeenCalledOnce();
    expect(onChanged).toHaveBeenCalledOnce();
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("blocks invalid amounts on the client with a specific Thai message without calling the API", async () => {
    renderSheet();
    fireEvent.change(screen.getByLabelText("จำนวนเงิน"), { target: { value: "12,34" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    });
    expect(state.send).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toBe("คั่นหลักพันด้วยลูกน้ำไม่ถูกต้อง เช่น 1,200.50");
    expect(screen.getByLabelText("จำนวนเงิน").getAttribute("aria-invalid")).toBe("true");
    expect((screen.getByLabelText("จำนวนเงิน") as HTMLInputElement).value).toBe("12,34");
  });

  it("still returns to the chat when the chat message cannot be sent", async () => {
    vi.useFakeTimers();
    state.chat = vi.fn(async () => { throw new Error("no scope"); });
    renderSheet(true);
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    });
    await act(async () => vi.advanceTimersByTime(800));
    expect(state.close).toHaveBeenCalledOnce();
  });

  it("sends the delete receipt to chat before closing when opened from a card", async () => {
    vi.useFakeTimers();
    const { onClose, onChanged } = renderSheet(true);
    fireEvent.click(screen.getByRole("button", { name: "ลบรายการนี้" }));
    act(() => vi.advanceTimersByTime(500));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "แตะอีกครั้งเพื่อลบ" }));
    });
    expect(screen.getByRole("status").textContent).toContain("ลบเรียบร้อยแล้ว");
    expect(screen.getByRole("status").textContent).not.toContain("เลิกทำ");
    await act(async () => vi.advanceTimersByTime(800));
    expect(state.chat).toHaveBeenCalledWith(deleteReceipt(7));
    expect(state.chat).toHaveBeenCalledWith("ลบรายการ #7 แล้ว");
    expect(state.chat.mock.invocationCallOrder[0]).toBeLessThan(state.close.mock.invocationCallOrder[0]);
    expect(state.close).toHaveBeenCalledOnce();
    expect(onChanged).toHaveBeenCalledOnce();
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("shows a short undo-via-chat notice when deleting from the Mini App list", async () => {
    vi.useFakeTimers();
    const { onClose, onChanged } = renderSheet(false);
    fireEvent.click(screen.getByRole("button", { name: "ลบรายการนี้" }));
    act(() => vi.advanceTimersByTime(500));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "แตะอีกครั้งเพื่อลบ" }));
    });
    expect(screen.getByRole("status").textContent).toContain("ลบเรียบร้อยแล้ว");
    expect(screen.getByRole("status").textContent).toContain("เลิกทำ");
    expect(screen.getByRole("status").textContent).toContain("10 นาที");
    await act(async () => vi.advanceTimersByTime(1600));
    expect(state.chat).not.toHaveBeenCalled();
    expect(state.close).not.toHaveBeenCalled();
    expect(onChanged).toHaveBeenCalledOnce();
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("shows the date in Thai while keeping the native picker", () => {
    renderSheet();
    expect(screen.getByText("3 ม.ค. 2569")).toBeTruthy();
    expect((screen.getByLabelText("วันที่") as HTMLInputElement).type).toBe("date");
  });

  it("does not close LINE when opened from the list", async () => {
    vi.useFakeTimers();
    const { onClose } = renderSheet(false);
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    });
    await act(async () => vi.advanceTimersByTime(800));
    expect(state.close).not.toHaveBeenCalled();
    expect(state.chat).not.toHaveBeenCalled();
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("needs a second tap within 6 seconds to delete", async () => {
    vi.useFakeTimers();
    renderSheet();
    fireEvent.click(screen.getByRole("button", { name: "ลบรายการนี้" }));
    act(() => vi.advanceTimersByTime(5900));
    expect(screen.getByRole("button", { name: "แตะอีกครั้งเพื่อลบ" })).toBeTruthy();
    act(() => vi.advanceTimersByTime(100));
    expect(screen.getByRole("button", { name: "ลบรายการนี้" })).toBeTruthy();
    expect(state.send).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "ลบรายการนี้" }));
    act(() => vi.advanceTimersByTime(500));
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "แตะอีกครั้งเพื่อลบ" }));
    });
    expect(state.send).toHaveBeenCalledWith("DELETE", "/api/me/transactions/7", "tok", undefined);
    expect(screen.getByRole("status").textContent).toContain("ลบเรียบร้อยแล้ว");
  });

  it("ignores an accidental double tap on delete", () => {
    vi.useFakeTimers();
    renderSheet();
    fireEvent.click(screen.getByRole("button", { name: "ลบรายการนี้" }));
    act(() => vi.advanceTimersByTime(100));
    fireEvent.click(screen.getByRole("button", { name: "แตะอีกครั้งเพื่อลบ" }));
    expect(state.send).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "แตะอีกครั้งเพื่อลบ" })).toBeTruthy();
  });

  it("explains a transaction that no longer exists", () => {
    state.item = null;
    state.itemError = new ApiError(404, "NOT_FOUND");
    const { onClose } = renderSheet();
    expect(screen.getByText("รายการนี้ถูกลบไปแล้ว")).toBeTruthy();
    fireEvent.click(screen.getAllByRole("button", { name: "ปิด" }).at(-1) as HTMLElement);
    expect(onClose).toHaveBeenCalled();
  });

  it("switches to the gone state when a save finds the row deleted", async () => {
    state.send = vi.fn(async () => { throw new ApiError(404, "NOT_FOUND"); });
    renderSheet();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    });
    expect(screen.getByText("รายการนี้ถูกลบไปแล้ว")).toBeTruthy();
  });

  it("shows the server message under the rejected field and keeps the input", async () => {
    state.send = vi.fn(async () => {
      throw new ApiError(422, "INVALID_FIELD", "occurred_on", "ไม่สามารถเลือกวันที่ในอนาคตได้");
    });
    renderSheet();
    fireEvent.change(screen.getByLabelText("วันที่"), { target: { value: "2026-01-04" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    });
    expect(screen.getByRole("alert").textContent).toBe("ไม่สามารถเลือกวันที่ในอนาคตได้");
    expect(screen.getByLabelText("วันที่").getAttribute("aria-invalid")).toBe("true");
    expect((screen.getByLabelText("วันที่") as HTMLInputElement).value).toBe("2026-01-04");
  });

  it("shows a retry message on 409 CONFLICT", async () => {
    state.send = vi.fn(async () => {
      throw new ApiError(409, "CONFLICT", undefined, "มีคำสั่งอื่นทำงานพร้อมกัน กรุณาลองอีกครั้ง");
    });
    renderSheet();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    });
    expect(screen.getByRole("alert").textContent).toContain("มีคำสั่งอื่นทำงานพร้อมกัน กรุณาลองอีกครั้ง");
  });

  it("refreshes the list on close only when a save ended without an answer", async () => {
    for (const [error, times] of [[new ApiError(409, "CONFLICT"), 0], [new TypeError("Failed to fetch"), 1]] as const) {
      state.send = vi.fn(async () => { throw error; });
      const { onClose, onChanged } = renderSheet();
      await act(async () => { fireEvent.click(screen.getByRole("button", { name: "บันทึก" })); });
      fireEvent.click(screen.getByRole("button", { name: "ปิด" }));
      expect(onClose).toHaveBeenCalledOnce();
      expect(onChanged).toHaveBeenCalledTimes(times);
      cleanup();
    }
  });

  it("sends a 401 to the login flow", async () => {
    state.send = vi.fn(async () => { throw new ApiError(401, "UNAUTHORIZED"); });
    renderSheet();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    });
    expect(state.requireAuth).toHaveBeenCalledOnce();
  });

  it("uses the Bangkok calendar day for the latest allowed date", () => {
    expect(bangkokToday(new Date("2026-01-03T18:30:00Z"))).toBe("2026-01-04");
  });
});

describe("EditSheet review follow-ups", () => {
  it("names a rejected type with the server message", async () => {
    state.send = vi.fn(async () => {
      throw new ApiError(422, "INVALID_FIELD", "transaction_type", "กรุณาเลือกประเภทรายการเป็นรายจ่ายหรือรายรับ");
    });
    renderSheet();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    });
    expect(screen.getByRole("alert").textContent).toBe("กรุณาเลือกประเภทรายการเป็นรายจ่ายหรือรายรับ");
  });

  it("keeps focus inside the sheet and gives it back on close", () => {
    const opener = document.createElement("button");
    document.body.append(opener);
    opener.focus();
    const view = render(<EditSheet id={7} fromChat={false} onClose={() => {}} onChanged={() => {}} />);
    const dialog = screen.getByRole("dialog");
    const focusable = Array.from(dialog.querySelectorAll<HTMLElement>("button, input, select"))
      .filter((node) => !node.hasAttribute("disabled"));
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    last.focus();
    fireEvent.keyDown(window, { key: "Tab" });
    expect(document.activeElement).toBe(first);
    fireEvent.keyDown(window, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(last);
    view.unmount();
    expect(document.activeElement).toBe(opener);
    opener.remove();
  });

  it("keeps what was typed when the app is hidden and shown again", () => {
    renderSheet();
    fireEvent.change(screen.getByLabelText("จำนวนเงิน"), { target: { value: "70" } });
    hidden(true);
    cleanup(); // hiding the app unmounts every screen
    hidden(false);
    expect(rememberedEdit()).toEqual({ id: 7, fromChat: false });
    renderSheet();
    expect((screen.getByLabelText("จำนวนเงิน") as HTMLInputElement).value).toBe("70");
  });

  it("forgets the sheet when it unmounts for any other reason", () => {
    renderSheet();
    cleanup(); // e.g. Back to another tab while the page stays visible
    expect(rememberedEdit()).toBeNull();
  });

  it("forgets the sheet as soon as a save succeeds", async () => {
    vi.useFakeTimers();
    renderSheet(true);
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    });
    expect(rememberedEdit()).toBeNull();
  });

  it("does not close twice when Escape is pressed while the chat message is sending", async () => {
    vi.useFakeTimers();
    let release = () => {};
    state.chat = vi.fn(() => new Promise<void>((resolve) => { release = resolve; }));
    const { onClose } = renderSheet(true);
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    });
    await act(async () => vi.advanceTimersByTime(800));
    fireEvent.keyDown(window, { key: "Escape" });
    await act(async () => release());
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("wraps Shift+Tab from the heading to the last control", () => {
    renderSheet();
    const dialog = screen.getByRole("dialog");
    expect(document.activeElement?.tagName).toBe("H2");
    fireEvent.keyDown(window, { key: "Tab", shiftKey: true });
    const nodes = dialog.querySelectorAll<HTMLElement>("button:not([disabled]), input, select");
    expect(document.activeElement).toBe(nodes[nodes.length - 1]);
  });

  it("forgets the draft once the sheet is closed", () => {
    renderSheet();
    fireEvent.change(screen.getByLabelText("จำนวนเงิน"), { target: { value: "70" } });
    fireEvent.click(screen.getAllByRole("button", { name: "ปิด" })[0]);
    fireEvent.click(screen.getByRole("button", { name: "ละทิ้ง" }));
    expect(rememberedEdit()).toBeNull();
    cleanup();
    renderSheet();
    expect((screen.getByLabelText("จำนวนเงิน") as HTMLInputElement).value).toBe("50.00");
  });

  it.each(["", "   "])("offers a real category for a row saved without one (%j)", (blank) => {
    state.item = { ...ITEM, category: blank };
    renderSheet();
    expect(options()).toEqual(["อาหาร", "เดินทาง", "อื่นๆ"]);
    expect((screen.getByLabelText("หมวด") as HTMLSelectElement).value).toBe("อื่นๆ");
  });
});

describe("EditSheet while a write is on its way", () => {
  let answer: (failed: boolean) => void;
  beforeEach(() => {
    state.send = vi.fn(() => new Promise((resolve, reject) => {
      answer = (failed) => (failed ? reject(new ApiError(503, "DATA_UNAVAILABLE")) : resolve(ITEM));
    }));
  });

  it("says that it is saving, keeps the fields still, and returns to บันทึก when it fails", async () => {
    renderSheet();
    fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    expect((screen.getByRole("button", { name: "กำลังบันทึก…" }) as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByRole("button", { name: "ลบรายการนี้" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByLabelText("จำนวนเงิน").closest("[inert]")).not.toBeNull();
    await act(async () => answer(true));
    expect((screen.getByRole("button", { name: "บันทึก" }) as HTMLButtonElement).disabled).toBe(false);
    expect(screen.getByLabelText("จำนวนเงิน").closest("[inert]")).toBeNull();
  });

  it("says that it is deleting until the answer comes, longer than the second tap has", async () => {
    vi.useFakeTimers();
    renderSheet();
    fireEvent.click(screen.getByRole("button", { name: "ลบรายการนี้" }));
    act(() => vi.advanceTimersByTime(500));
    fireEvent.click(screen.getByRole("button", { name: "แตะอีกครั้งเพื่อลบ" }));
    act(() => vi.advanceTimersByTime(7000));
    const button = screen.getByRole("button", { name: "กำลังลบ…" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(button.classList.contains("bg-expense-ink")).toBe(true);
    expect(screen.getByRole("button", { name: "บันทึก" })).toBeTruthy();
    await act(async () => answer(false));
    expect(screen.getByRole("status").textContent).toContain("ลบเรียบร้อยแล้ว");
  });
});

describe("EditSheet closed by accident", () => {
  const question = () => screen.queryByRole("alertdialog", { name: "ละทิ้งข้อมูลที่กรอกไว้หรือไม่" });
  const amount = () => screen.getByLabelText("จำนวนเงิน") as HTMLInputElement;
  const backdrop = () => screen.getByRole("dialog").parentElement!.parentElement!.firstElementChild!;
  const ways = {
    X: () => fireEvent.click(screen.getAllByRole("button", { name: "ปิด" })[0]),
    Escape: () => fireEvent.keyDown(window, { key: "Escape" }),
    backdrop: () => fireEvent.click(backdrop()),
  };
  // Hiding the app takes the page and its sheet away; the page opens it again afterwards.
  const hideAndShow = () => {
    hidden(true);
    cleanup();
    hidden(false);
    return renderSheet();
  };

  it.each(["X", "Escape", "backdrop"] as const)("asks on %s only when something was changed", (way) => {
    const untouched = renderSheet();
    ways[way]();
    expect(question()).toBeNull();
    expect(untouched.onClose).toHaveBeenCalledOnce();
    cleanup();

    const { onClose } = renderSheet();
    fireEvent.change(amount(), { target: { value: "70" } });
    ways[way]();
    expect(question()).toBeTruthy();
    expect(onClose).not.toHaveBeenCalled();
    expect(amount().value).toBe("70");
    fireEvent.click(screen.getByRole("button", { name: "ละทิ้ง" }));
    expect(onClose).toHaveBeenCalledOnce();
    expect(rememberedEdit()).toBeNull();
  });

  it("goes back to the field and the values with กรอกต่อ, and does not count a value typed back", () => {
    const { onClose } = renderSheet();
    amount().focus();
    fireEvent.change(amount(), { target: { value: "70" } });
    ways.Escape();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "กรอกต่อ" }));
    expect(screen.getByRole("dialog").hasAttribute("inert")).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "กรอกต่อ" }));
    expect(question()).toBeNull();
    expect(screen.getByRole("dialog").hasAttribute("inert")).toBe(false);
    expect(document.activeElement).toBe(amount());
    expect(amount().value).toBe("70");

    fireEvent.change(amount(), { target: { value: "50.00" } });
    ways.X();
    expect(question()).toBeNull();
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("keeps Tab on the two answers, takes Escape as กรอกต่อ and ignores taps beside them", () => {
    const { onClose } = renderSheet();
    fireEvent.change(amount(), { target: { value: "70" } });
    ways.backdrop();
    ways.backdrop(); // the second half of a double tap
    expect(question()).toBeTruthy();
    const keep = screen.getByRole("button", { name: "กรอกต่อ" });
    const discard = screen.getByRole("button", { name: "ละทิ้ง" });
    fireEvent.keyDown(window, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(discard);
    fireEvent.keyDown(window, { key: "Tab" });
    expect(document.activeElement).toBe(keep);
    ways.Escape();
    expect(question()).toBeNull();
    expect(onClose).not.toHaveBeenCalled();
  });

  it("still knows after hiding what was typed, and what the sheet opened with", () => {
    renderSheet();
    fireEvent.change(amount(), { target: { value: "70" } });
    const { onClose } = hideAndShow();
    expect(amount().value).toBe("70");
    ways.X();
    expect(question()).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "กรอกต่อ" }));
    fireEvent.change(amount(), { target: { value: "50.00" } });
    ways.X();
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("asks while the row is still loading again, and takes the new row into an untouched sheet", () => {
    renderSheet();
    fireEvent.change(amount(), { target: { value: "70" } });
    state.item = null;
    hideAndShow();
    ways.X();
    expect(question()).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "ละทิ้ง" }));
    cleanup();

    state.item = ITEM;
    renderSheet();
    state.item = { ...ITEM, amount_baht: "60.00" }; // edited in the chat meanwhile
    const { onClose } = hideAndShow();
    expect(amount().value).toBe("60.00");
    ways.X();
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("never asks while saving, after a save or about a row that is gone", async () => {
    let answer = (_: TransactionItem) => {};
    state.send = vi.fn(() => new Promise<TransactionItem>((resolve) => { answer = resolve; }));
    const { onClose } = renderSheet();
    fireEvent.change(amount(), { target: { value: "70" } });
    await act(async () => { fireEvent.submit(amount().closest("form")!); });
    ways.X();
    expect(question()).toBeNull();
    await act(async () => answer(ITEM));
    expect(screen.getByRole("status").textContent).toContain("บันทึกเรียบร้อยแล้ว");
    ways.Escape();
    expect(question()).toBeNull();
    expect(onClose).not.toHaveBeenCalled(); // it closes by itself after the confirmation
    cleanup();

    state.send = vi.fn(async () => { throw new ApiError(404, "NOT_FOUND"); });
    const gone = renderSheet();
    fireEvent.change(amount(), { target: { value: "70" } });
    await act(async () => { fireEvent.submit(amount().closest("form")!); });
    ways.X();
    expect(question()).toBeNull();
    expect(gone.onClose).toHaveBeenCalledOnce();
  });
});

describe("AddSheet", () => {
  it("defaults to expense, first category, and Bangkok today, and submits normalized values", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-01-03T18:30:00Z")); // 2026-01-04 in Asia/Bangkok
    const created: TransactionItem = {
      id: 99, transaction_type: "expense", amount_baht: "1200.50", category: "อาหาร",
      description: "ข้าว", occurred_on: "2026-01-04", occurred_time: null, created_at: "2026-01-04T01:30:00+07:00",
    };
    state.send = vi.fn(async () => created);
    const { onClose, onSaved } = renderAddSheet();

    expect(screen.getByRole("dialog", { name: "เพิ่มรายการ" })).toBeTruthy();
    expect(screen.getByRole("radio", { name: "รายจ่าย" }).getAttribute("aria-checked")).toBe("true");
    expect((screen.getByLabelText("หมวด") as HTMLSelectElement).value).toBe("อาหาร");
    expect((screen.getByLabelText("วันที่") as HTMLInputElement).value).toBe("2026-01-04");

    fireEvent.change(screen.getByLabelText("จำนวนเงิน"), { target: { value: "1,200.50" } });
    fireEvent.change(screen.getByLabelText("รายละเอียด"), { target: { value: " ข้าว " } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    });

    expect(state.send).toHaveBeenCalledOnce();
    const [method, path, token, body] = state.send.mock.calls[0];
    expect(method).toBe("POST");
    expect(path).toBe("/api/me/transactions");
    expect(token).toBe("tok");
    expect(body).toMatchObject({
      transaction_type: "expense",
      amount_baht: "1200.50",
      category: "อาหาร",
      description: "ข้าว",
      occurred_on: "2026-01-04", occurred_time: null,
    });
    expect((body as { request_id: string }).request_id).toMatch(/^[0-9a-f]{32}$/);

    expect(screen.getByRole("status").textContent).toContain("บันทึกเรียบร้อยแล้ว");
    await act(async () => vi.advanceTimersByTime(800));
    expect(onSaved).toHaveBeenCalledWith(created);
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("settles an unanswered save with its own request_id before it sends edited values", async () => {
    state.send = vi.fn()
      .mockRejectedValueOnce(new ApiError(503, "DATA_UNAVAILABLE"))
      .mockRejectedValueOnce(new ApiError(409, "CONFLICT"))
      .mockResolvedValue(ITEM);
    renderAddSheet();

    fireEvent.change(screen.getByLabelText("จำนวนเงิน"), { target: { value: "50" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    });
    const first = state.send.mock.calls[0][3] as { request_id: string };
    expect(first.request_id).toMatch(/^[0-9a-f]{32}$/);

    // Retry with identical values -> same request_id
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    });
    expect(state.send.mock.calls[1][3]).toEqual(first);
    expect(screen.getByRole("alert").textContent).toContain("มีคำสั่งอื่นทำงานพร้อมกัน");

    // Change a value -> the first save is settled, then its row is edited instead of adding another
    fireEvent.change(screen.getByLabelText("จำนวนเงิน"), { target: { value: "60" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    });
    expect(state.send.mock.calls[2]).toEqual(["POST", "/api/me/transactions", "tok", first]);
    expect(state.send.mock.calls[3]).toEqual(["PATCH", "/api/me/transactions/7", "tok", expect.objectContaining({ amount_baht: "60" })]);
    expect(state.send).toHaveBeenCalledTimes(4);
  });

  it("prevents double submit while a POST is in flight", async () => {
    let release!: (value: TransactionItem) => void;
    state.send = vi.fn(() => new Promise<TransactionItem>((resolve) => { release = resolve; }));
    renderAddSheet();

    fireEvent.change(screen.getByLabelText("จำนวนเงิน"), { target: { value: "50" } });
    const form = screen.getByRole("button", { name: "บันทึก" }).closest("form")!;
    fireEvent.submit(form);
    fireEvent.submit(form);
    expect(state.send).toHaveBeenCalledOnce();
    expect((screen.getByRole("button", { name: "กำลังบันทึก…" }) as HTMLButtonElement).disabled).toBe(true);
    // What is being saved cannot be changed under it.
    expect(screen.getByLabelText("จำนวนเงิน").closest("[inert]")).not.toBeNull();

    await act(async () => {
      release(ITEM);
    });
  });

  it("blocks invalid amount on client and supports switching to income categories", async () => {
    renderAddSheet();
    fireEvent.click(screen.getByRole("radio", { name: "รายรับ" }));
    expect(options()).toEqual(["เงินเดือน", "รายรับอื่นๆ"]);
    expect((screen.getByLabelText("หมวด") as HTMLSelectElement).value).toBe("เงินเดือน");

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
    });
    expect(state.send).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toBe("กรุณากรอกจำนวนเงิน");
  });

  it("keeps focus trapped inside the dialog and returns focus on close", () => {
    const opener = document.createElement("button");
    document.body.append(opener);
    opener.focus();
    const view = render(<AddSheet onClose={() => {}} onSaved={() => {}} />);
    const dialog = screen.getByRole("dialog");
    // The add form opens on the amount so the keyboard can come up at once.
    expect(document.activeElement).toBe(screen.getByLabelText("จำนวนเงิน"));
    const focusable = Array.from(dialog.querySelectorAll<HTMLElement>("button:not([disabled]), input, select"));
    focusable[0].focus();
    fireEvent.keyDown(window, { key: "Tab", shiftKey: true });
    expect(document.activeElement).toBe(focusable[focusable.length - 1]);
    view.unmount();
    expect(document.activeElement).toBe(opener);
    opener.remove();
  });
});
