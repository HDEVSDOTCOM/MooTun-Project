import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { StrictMode, useState, type ReactElement } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { TransactionItem } from "../api";
import { AccountsSheet } from "../components/AccountsSheet";
import { AddSheet } from "../components/AddSheet";
import { CategoriesSheet } from "../components/CategoriesSheet";
import { EditSheet, rememberedEdit } from "../components/EditSheet";

const ITEM: TransactionItem = {
  id: 7, transaction_type: "expense", amount_baht: "50.00", category: "อาหาร", description: "ข้าว",
  occurred_on: "2026-01-03", occurred_time: null, created_at: "2026-01-03T12:00:00+07:00",
};
const CATEGORIES = { expense: ["อาหาร", "อื่นๆ"], income: ["เงินเดือน", "รายรับอื่นๆ"] };
const state = vi.hoisted(() => ({ session: null as AbortController | null, chat: vi.fn(), closeApp: vi.fn(), send: vi.fn() }));

vi.mock("../session", () => ({
  useSession: () => ({ token: "tok", requireAuth: vi.fn(), signal: state.session!.signal }),
  useMe: (path: string) => ({
    data: path.includes("categories") ? CATEGORIES : path.includes("accounts") ? { items: [] } : ITEM,
    error: null, loading: false, refreshing: false, retry: () => {},
  }),
}));
vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()), sendMe: (...args: unknown[]) => state.send(...args),
}));
vi.mock("../liff", () => ({ closeWindow: () => state.closeApp(), sendToChat: (text: string) => state.chat(text) }));

// jsdom draws nothing and has no getAnimations: with this one the sheet's exit "plays", and it ends
// when a test says so (or at the backstop).
function animate(on: boolean) {
  if (on) Object.defineProperty(Element.prototype, "getAnimations", { configurable: true, value: () => [{}] });
  else delete (Element.prototype as Partial<Element>).getAnimations;
}
const picture = () => document.querySelector<HTMLElement>(".sheet-leaving");
const endOfExit = () => fireEvent.animationEnd(picture()!.children[1]);
const tap = (name: string) => fireEvent.click(screen.getAllByRole("button", { name })[0]);
const pass = (ms: number) => act(async () => { vi.advanceTimersByTime(ms); });

const onClose = vi.fn();
const onSaved = vi.fn();

// A page with a button that opens the sheet, as the real ones do.
function Page({ sheet }: { sheet: (close: () => void) => ReactElement }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>เปิด</button>
      {open && sheet(() => { onClose(); setOpen(false); })}
    </>
  );
}

const SHEETS: Record<string, (close: () => void) => ReactElement> = {
  add: (close) => <AddSheet onClose={close} onSaved={onSaved} />,
  edit: (close) => <EditSheet id={7} fromChat={false} onClose={close} onChanged={onSaved} />,
  accounts: (close) => <AccountsSheet onClose={close} />,
  categories: (close) => <CategoriesSheet onClose={close} />,
};

async function open(sheet: (close: () => void) => ReactElement) {
  render(<StrictMode><Page sheet={sheet} /></StrictMode>);
  const opener = screen.getByRole("button", { name: "เปิด" });
  opener.focus();
  fireEvent.click(opener);
  expect(document.body.style.overflow).toBe("hidden");
  await act(async () => {});
  expect(picture()).toBeNull(); // StrictMode mounts twice; that is no exit.
  return opener;
}

beforeEach(() => {
  vi.useFakeTimers();
  state.session = new AbortController();
  state.chat.mockReset().mockResolvedValue(undefined);
  state.closeApp.mockReset();
  state.send.mockReset().mockResolvedValue(ITEM);
  onClose.mockReset();
  onSaved.mockReset();
  animate(true);
});
afterEach(() => {
  cleanup();
  document.querySelectorAll(".sheet-leaving").forEach((node) => node.remove());
  animate(false);
  rememberedEdit.forget();
  vi.useRealTimers();
});

const WAYS = {
  X: () => tap("ปิด"),
  Escape: () => fireEvent.keyDown(window, { key: "Escape" }),
  backdrop: () => fireEvent.click(screen.getByRole("dialog").parentElement!.parentElement!.firstElementChild!),
};

describe.each(Object.keys(SHEETS))("the exit of the %s sheet", (name) => {
  it.each(Object.keys(WAYS) as (keyof typeof WAYS)[])("is only a picture of a sheet that %s has already closed", async (way) => {
    const opener = await open(SHEETS[name]);
    WAYS[way]();
    await act(async () => {});
    expect(onClose).toHaveBeenCalledOnce();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.body.style.overflow).toBe("");
    expect(document.activeElement).toBe(opener);
    expect(picture()!.getAttribute("aria-hidden")).toBe("true");
    expect(document.querySelector("[aria-modal]")).toBeNull();

    // A second tap and Escape find no sheet to close.
    fireEvent.click(picture()!.querySelector("button")!);
    fireEvent.click(picture()!.children[0]);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalledOnce();
    expect(picture()).not.toBeNull();
    endOfExit();
    expect(picture()).toBeNull();
    expect(document.activeElement).toBe(opener);
  });

  it("closes at once where nothing animates", async () => {
    animate(false);
    const opener = await open(SHEETS[name]);
    tap("ปิด");
    await act(async () => {});
    expect(onClose).toHaveBeenCalledOnce();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(picture()).toBeNull();
    expect(document.activeElement).toBe(opener);
  });
});

describe("the picture of a leaving sheet", () => {
  it("goes by itself when the browser never reports the end", async () => {
    await open(SHEETS.add);
    tap("ปิด");
    await act(async () => {});
    await pass(359);
    expect(picture()).not.toBeNull();
    await pass(1);
    expect(picture()).toBeNull();
  });

  it("goes at once when the app is hidden or the sign-in lost, and is not made after that", async () => {
    await open(SHEETS.edit);
    tap("ปิด");
    await act(async () => {});
    expect(picture()!.querySelector("input")!.value).toBe("50.00");
    state.session!.abort();
    expect(picture()).toBeNull();
    cleanup();

    state.session = new AbortController();
    await open(SHEETS.edit);
    state.session.abort();
    cleanup();
    await act(async () => {});
    expect(picture()).toBeNull();
  });

  it("makes way for a sheet opened while it leaves, which is not closed by it", async () => {
    await open(SHEETS.add);
    tap("ปิด");
    await act(async () => {});
    tap("เปิด");
    expect(picture()).toBeNull();
    await pass(1000);
    expect(screen.getByRole("dialog", { name: "เพิ่มรายการ" })).toBeTruthy();
    expect(onClose).toHaveBeenCalledOnce();
  });

  it("lets taps through to the page, except the rest of the double tap that closed the sheet", async () => {
    await open(SHEETS.add);
    tap("ปิด");
    await act(async () => {});
    expect(picture()!.style.pointerEvents).toBe("");
    endOfExit();

    tap("เปิด");
    await pass(1000);
    WAYS.Escape();
    await act(async () => {});
    expect(picture()!.style.pointerEvents).toBe("none");
  });

  it("shows the question it was discarded from, without asking anything", async () => {
    await open(SHEETS.edit);
    fireEvent.change(screen.getByLabelText("จำนวนเงิน"), { target: { value: "70" } });
    tap("ปิด");
    tap("ละทิ้ง");
    await act(async () => {});
    expect(onClose).toHaveBeenCalledOnce();
    expect(rememberedEdit()).toBeNull();
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(document.querySelector("[aria-modal]")).toBeNull();
    expect(picture()!.textContent).toContain("ละทิ้งข้อมูลที่กรอกไว้หรือไม่");
  });
});

describe("after a save", () => {
  const save = async () => { await act(async () => { tap("บันทึก"); }); };

  it("holds the add sheet for 500 ms, reports the row once, then leaves", async () => {
    await open(SHEETS.add);
    fireEvent.change(screen.getByLabelText("จำนวนเงิน"), { target: { value: "80" } });
    await save();
    tap("ปิด");
    WAYS.Escape();
    await pass(499);
    expect(screen.getByText("บันทึกเรียบร้อยแล้ว")).toBeTruthy();
    expect(onClose).not.toHaveBeenCalled();
    await pass(1);
    expect(onClose).toHaveBeenCalledOnce();
    expect(onSaved).toHaveBeenCalledOnce();
    expect(picture()!.textContent).toContain("บันทึกเรียบร้อยแล้ว");
    await pass(2000);
    expect(picture()).toBeNull();
    expect(onClose).toHaveBeenCalledOnce();
    expect(onSaved).toHaveBeenCalledOnce();
  });

  it("holds the edit sheet for 500 ms, and a delete with its undo note for 1600 ms", async () => {
    await open(SHEETS.edit);
    await save();
    await pass(499);
    expect(onClose).not.toHaveBeenCalled();
    await pass(1);
    expect(onClose).toHaveBeenCalledOnce();
    expect(picture()).not.toBeNull();
    endOfExit();

    tap("เปิด");
    tap("ลบรายการนี้");
    await pass(500);
    await act(async () => { tap("แตะอีกครั้งเพื่อลบ"); });
    await pass(1599);
    expect(screen.getByText(/สามารถกู้คืนได้/)).toBeTruthy();
    expect(onClose).toHaveBeenCalledOnce();
    await pass(1);
    expect(onClose).toHaveBeenCalledTimes(2);
    expect(picture()).not.toBeNull();
  });

  it.each([["save", "แก้รายการ #7 แล้ว"], ["delete", "ลบรายการ #7 แล้ว"]])(
    "goes back to the chat without an exit (%s)", async (what, receipt) => {
      await open((close) => <EditSheet id={7} fromChat onClose={close} onChanged={onSaved} />);
      if (what === "save") await save();
      else {
        tap("ลบรายการนี้");
        await pass(500);
        await act(async () => { tap("แตะอีกครั้งเพื่อลบ"); });
      }
      await pass(499);
      expect(state.chat).not.toHaveBeenCalled();
      await pass(1);
      expect(state.chat).toHaveBeenCalledExactlyOnceWith(receipt);
      expect(state.closeApp).toHaveBeenCalledOnce();
      expect(onClose).toHaveBeenCalledOnce();
      expect(picture()).toBeNull();
    });

  it("still leaves with an exit when a sheet from the chat is closed without saving", async () => {
    await open((close) => <EditSheet id={7} fromChat onClose={close} onChanged={onSaved} />);
    tap("ปิด");
    await act(async () => {});
    expect(picture()).not.toBeNull();
    expect(state.chat).not.toHaveBeenCalled();
  });
});
