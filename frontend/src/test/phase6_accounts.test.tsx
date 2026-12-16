import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { AccountItem, Accounts, TransactionItem } from "../api";
import { transactionAccountRoute } from "../accounts";
import { AddSheet } from "../components/AddSheet";
import { EditSheet, rememberedEdit } from "../components/EditSheet";
import { AccountsSheet } from "../components/AccountsSheet";
import { amountText } from "./amount_text";

const send = vi.hoisted(() => vi.fn());
vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  sendMe: (...args: unknown[]) => send(...args),
}));

const main: AccountItem = {
  id: 1, name: "บัญชีหลัก", kind: "cash", icon: "other", hue: "violet",
  opening_balance_baht: "0.00", balance_baht: "800.00", is_main: true, archived: false, sort: 0,
};
const wallet: AccountItem = {
  ...main, id: 2, name: "เงินเก็บ", kind: "savings", balance_baht: "200.00", is_main: false, sort: 1,
};
const debt: AccountItem = {
  ...main, id: 3, name: "บัตรเครดิต", kind: "debt", opening_balance_baht: "-700.00",
  balance_baht: "-725.00", is_main: false, archived: true, sort: 2,
};
const accounts: Accounts = { items: [main, wallet, debt] };
const transfer: TransactionItem = {
  id: 10, transaction_type: "transfer", amount_baht: "200.00", category: "โอน", description: null,
  occurred_on: "2026-10-08", occurred_time: null, created_at: "2026-10-08T10:00:00+07:00",
  account_id: 3, to_account_id: 1,
};

vi.mock("../session", () => ({
  useSession: () => ({ token: "tok", requireAuth: () => {} }),
  useMe: (path: string) => ({
    data: path === "/api/me/accounts" ? accounts : path === "/api/me/categories"
      ? { expense: ["อาหาร"], income: ["เงินเดือน"] } : transfer,
    error: null, loading: false, retry: () => {},
  }),
}));

afterEach(() => { cleanup(); rememberedEdit.forget(); send.mockReset(); });

it("requires two distinct accounts for a transfer and submits a single transaction", async () => {
  send.mockResolvedValue(transfer);
  render(<AddSheet onClose={() => {}} onSaved={() => {}} />);
  fireEvent.click(screen.getByRole("radio", { name: "โอน" }));
  expect(screen.queryByLabelText("หมวด")).toBeNull();
  fireEvent.change(screen.getByLabelText("จำนวนเงิน"), { target: { value: "200" } });
  fireEvent.change(screen.getByLabelText("บัญชีปลายทาง"), { target: { value: "main" } });
  fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
  expect(screen.getByRole("alert").textContent).toContain("คนละบัญชี");
  expect(send).not.toHaveBeenCalled();
  expect(screen.queryByRole("option", { name: "บัตรเครดิต (เก็บถาวร)" })).toBeNull();
  fireEvent.change(screen.getByLabelText("บัญชีปลายทาง"), { target: { value: "2" } });
  fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
  expect(await screen.findByRole("status")).toBeTruthy();
  expect(send).toHaveBeenCalledExactlyOnceWith("POST", "/api/me/transactions", "tok", expect.objectContaining({
    transaction_type: "transfer", amount_baht: "200", to_account_id: 2, request_id: expect.stringMatching(/^[a-f0-9]{32}$/),
  }));
});

it("allows an edit to retain its archived source and change the destination", async () => {
  send.mockResolvedValue(transfer);
  render(<EditSheet id={transfer.id} fromChat={false} onClose={() => {}} onChanged={() => {}} />);
  const source = screen.getByLabelText("บัญชีต้นทาง") as HTMLSelectElement;
  expect(source.selectedOptions[0].textContent).toBe("บัตรเครดิต (เก็บถาวร)");
  const destination = screen.getByLabelText("บัญชีปลายทาง") as HTMLSelectElement;
  expect(destination.value).toBe("main");
  fireEvent.change(destination, { target: { value: "2" } });
  fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
  expect(await screen.findByRole("status")).toBeTruthy();
  expect(send).toHaveBeenCalledExactlyOnceWith("PATCH", "/api/me/transactions/10", "tok", expect.objectContaining({
    transaction_type: "transfer", to_account_id: 2,
  }));
  expect(transactionAccountRoute(transfer, accounts)).toBe("บัตรเครดิต → บัญชีหลัก");
});

it("shows debt in red with its label and creates a signed opening balance from the account sheet", async () => {
  send.mockResolvedValue(debt);
  render(<AccountsSheet onClose={() => {}} />);
  const row = screen.getByRole("button", { name: /บัตรเครดิต/ });
  expect(within(row).getByText("หนี้ · เก็บถาวร").classList.contains("text-expense-ink")).toBe(true);
  expect(within(row).getByText(amountText("−฿725.00"))).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "เพิ่มบัญชี" }));
  fireEvent.change(screen.getByLabelText("ชื่อบัญชี"), { target: { value: "บัตรใหม่" } });
  fireEvent.change(screen.getByLabelText("ประเภทบัญชี"), { target: { value: "debt" } });
  fireEvent.change(screen.getByLabelText("ยอดเริ่มต้น (บาท)"), { target: { value: "−๕๐๐.๒๕" } });
  fireEvent.change(screen.getByLabelText("ไอคอน"), { target: { value: "bills" } });
  fireEvent.change(screen.getByLabelText("สี"), { target: { value: "slate" } });
  fireEvent.click(screen.getByRole("button", { name: "บันทึกบัญชี" }));
  await waitFor(() => expect(screen.getByRole("status").textContent).toBe("บันทึกบัญชีเรียบร้อยแล้ว"));
  expect(send).toHaveBeenCalledExactlyOnceWith("POST", "/api/me/accounts", "tok", expect.objectContaining({
    name: "บัตรใหม่", kind: "debt", icon: "bills", hue: "slate", opening_balance_baht: "-500.25",
  }));
});
