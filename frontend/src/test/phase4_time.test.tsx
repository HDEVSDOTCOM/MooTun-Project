import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { AddTransactionBody, TransactionItem } from "../api";
import { AddSheet } from "../components/AddSheet";
import { EditSheet, rememberedEdit } from "../components/EditSheet";
import { TransactionRow } from "../components/TransactionRow";

const state = vi.hoisted(() => ({ send: vi.fn() }));
const item: TransactionItem = {
  id: 7, transaction_type: "expense", amount_baht: "50.00", category: "อาหาร", description: "ข้าว",
  occurred_on: "2026-01-03", occurred_time: "14:30", created_at: "2026-01-03T20:55:00+07:00",
};

vi.mock("../session", () => ({
  useSession: () => ({ token: "tok", requireAuth: vi.fn() }),
  useMe: (path: string) => ({
    data: path === "/api/me/categories" ? { expense: ["อาหาร"], income: ["เงินเดือน"] } : item,
    error: null, loading: false, retry: () => {},
  }),
}));
vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  sendMe: (...args: unknown[]) => state.send(...args),
}));

beforeEach(() => {
  state.send.mockReset().mockResolvedValue(item);
});
afterEach(() => {
  cleanup();
  rememberedEdit.forget();
});

const timeInput = () => screen.getByLabelText("เวลา (ไม่บังคับ)") as HTMLInputElement;
const saveButton = () => screen.getByRole("button", { name: "บันทึก" }) as HTMLButtonElement;

function add() {
  render(<AddSheet onClose={vi.fn()} onSaved={vi.fn()} />);
  fireEvent.change(screen.getByLabelText("จำนวนเงิน"), { target: { value: "50" } });
}

it("POSTs explicit null for a blank time", async () => {
  add();
  expect(timeInput().value).toBe("");
  fireEvent.click(saveButton());
  await screen.findByText("บันทึกเรียบร้อยแล้ว");
  expect(state.send).toHaveBeenCalledWith("POST", "/api/me/transactions", "tok", expect.objectContaining({ occurred_time: null }));
});

it("POSTs a valid time and keeps asking for an unanswered save, also after the time changes", async () => {
  state.send.mockRejectedValue(new Error("network"));
  add();
  const submit = async () => {
    fireEvent.click(saveButton());
    await waitFor(() => expect(saveButton().disabled).toBe(false));
  };
  fireEvent.change(timeInput(), { target: { value: "00:00" } });
  await submit();
  await submit();
  fireEvent.change(timeInput(), { target: { value: "14:30" } });
  await submit();
  expect(state.send).toHaveBeenCalledTimes(3);
  const [first, retry, afterChange] = state.send.mock.calls.map((call) => call[3] as AddTransactionBody);
  expect(first.occurred_time).toBe("00:00");
  expect(first.request_id).toMatch(/^[0-9a-f]{32}$/);
  expect(retry).toEqual(first);
  // The first save may have gone through, so nothing else is sent before it is settled.
  expect(afterChange).toEqual(first);

  state.send.mockResolvedValue(item);
  fireEvent.click(saveButton());
  await screen.findByText("บันทึกเรียบร้อยแล้ว");
  expect(state.send).toHaveBeenLastCalledWith("PATCH", "/api/me/transactions/7", "tok", expect.objectContaining({ occurred_time: "14:30" }));
});

it("prefills the stored time in EditSheet and PATCHes null when cleared", async () => {
  render(<EditSheet id={item.id} fromChat={false} onClose={vi.fn()} onChanged={vi.fn()} />);
  expect(timeInput().value).toBe("14:30");
  fireEvent.change(timeInput(), { target: { value: "" } });
  fireEvent.click(saveButton());
  await screen.findByText("บันทึกเรียบร้อยแล้ว");
  expect(state.send).toHaveBeenCalledWith("PATCH", "/api/me/transactions/7", "tok", expect.objectContaining({ occurred_time: null }));
});

it("rejects a clock with seconds in EditSheet without writing", () => {
  render(<EditSheet id={item.id} fromChat={false} onClose={vi.fn()} onChanged={vi.fn()} />);
  fireEvent.change(timeInput(), { target: { value: "14:30:09" } });
  expect(timeInput().value).toBe("14:30:09");
  fireEvent.click(saveButton());
  expect(screen.getByRole("alert").textContent).toContain("เวลาไม่ถูกต้อง");
  expect(state.send).not.toHaveBeenCalled();
});

it("does not treat an invalid partial native time as an intentionally blank time", () => {
  add();
  const input = timeInput();
  expect(input.value).toBe("");
  Object.defineProperty(input, "validity", { get: () => ({ badInput: true }) });
  fireEvent.click(saveButton());
  expect(screen.getByRole("alert").textContent).toContain("เวลาไม่ถูกต้อง");
  expect(input.getAttribute("aria-invalid")).toBe("true");
  expect(state.send).not.toHaveBeenCalled();
});

it("shows only the recorded time in the grouped list, never the creation time", () => {
  const { container, rerender } = render(<ul><TransactionRow item={item} showDate={false} /></ul>);
  expect(screen.getByText("14:30").getAttribute("datetime")).toBe("14:30");
  expect(screen.queryByText("20:55")).toBeNull();
  rerender(<ul><TransactionRow item={{ ...item, occurred_time: null }} showDate={false} /></ul>);
  expect(container.querySelector("time")).toBeNull();
});
