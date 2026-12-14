import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AddSheetProvider } from "../add_sheet";
import { AiProposalLink } from "../ai_proposal_link";
import { ApiError } from "../api";
import { bangkokToday } from "../components/TransactionSheetFields";

const state = vi.hoisted(() => ({ get: vi.fn(), send: vi.fn(), requireAuth: vi.fn(), signal: new AbortController().signal }));
vi.mock("../session", () => ({
  useSession: () => ({ phase: "ready", token: "tok", signal: state.signal, requireAuth: state.requireAuth }),
  useMe: () => ({ data: { expense: ["อาหาร"], income: ["เงินเดือน", "รายได้อื่นๆ"] }, error: null, loading: false }),
}));
vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  getMe: (...args: unknown[]) => state.get(...args),
  sendMe: (...args: unknown[]) => state.send(...args),
}));

const id = "a1".repeat(16);
const proposal = { transaction_type: "income", amount_baht: "150.50", category: "เงินเดือน",
  description: "รายได้จากงาน", occurred_on: "2025-12-09", occurred_time: "14:30" };
function CurrentSearch() {
  return <output data-testid="search">{useLocation().search}</output>;
}
function mount(query = `?ai=${id}`) {
  render(<MemoryRouter initialEntries={[`/transactions${query}`]}>
    <AddSheetProvider><AiProposalLink /><CurrentSearch /></AddSheetProvider>
  </MemoryRouter>);
}
function value(label: string) {
  return (screen.getByLabelText(label) as HTMLInputElement).value;
}

beforeEach(() => {
  state.get.mockReset().mockResolvedValue(proposal);
  state.send.mockReset().mockResolvedValue({ ...proposal, id: 77 });
  state.requireAuth.mockReset();
});
afterEach(cleanup);

it("loads with the token, consumes the URL and does not write until the user saves", async () => {
  mount();
  await screen.findByRole("dialog");
  expect(state.get).toHaveBeenCalledExactlyOnceWith(`/api/me/ai-proposals/${id}`, "tok", expect.any(AbortSignal));
  await waitFor(() => expect(screen.getByTestId("search").textContent).toBe(""));
  expect(value("จำนวนเงิน")).toBe("150.50");
  expect(value("หมวด")).toBe("เงินเดือน");
  expect(value("รายละเอียด")).toBe("รายได้จากงาน");
  expect(value("วันที่")).toBe("2025-12-09");
  expect(value("เวลา (ไม่บังคับ)")).toBe("14:30");
  expect(state.send).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText("รายละเอียด"), { target: { value: "แก้จากข้อเสนอ" } });
  fireEvent.click(screen.getByRole("button", { name: "บันทึก" }));
  await screen.findByText("บันทึกเรียบร้อยแล้ว");
  expect(state.send).toHaveBeenCalledExactlyOnceWith("POST", "/api/me/transactions", "tok", {
    ...proposal, description: "แก้จากข้อเสนอ", request_id: expect.stringMatching(/^[a-f0-9]{32}$/),
  });
});

it("ignores invalid proposed values and falls back to ordinary sheet defaults", async () => {
  state.get.mockResolvedValue({ transaction_type: "refund", category: "เงินเดือน", amount_baht: 25,
    description: "bad\u0000text", occurred_on: "2025-02-30", occurred_time: "24:01" });
  mount();
  await screen.findByRole("dialog");
  expect(value("จำนวนเงิน")).toBe("");
  expect(value("หมวด")).toBe("อาหาร");
  expect(value("รายละเอียด")).toBe("");
  expect(value("วันที่")).toBe(bangkokToday());
  expect(value("เวลา (ไม่บังคับ)")).toBe("");
  expect(state.send).not.toHaveBeenCalled();
});

it.each(["?ai=invalid", `?ai=${id}&amount_baht=100`])("ignores invalid or extra link parameters: %s", (query) => {
  mount(query);
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(state.get).not.toHaveBeenCalled();
});

it("explains when the proposal cannot be loaded, without opening a sheet", async () => {
  state.get.mockRejectedValue(new ApiError(404, "NOT_FOUND"));
  mount();
  await screen.findByText(/ลิงก์อาจหมดอายุแล้ว/);
  await waitFor(() => expect(screen.getByTestId("search").textContent).toBe(""));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(state.send).not.toHaveBeenCalled();
});

it("requests LIFF sign-in on 401 without dropping the proposal link", async () => {
  state.get.mockRejectedValue(new ApiError(401, "UNAUTHORIZED"));
  mount();
  await waitFor(() => expect(state.requireAuth).toHaveBeenCalledOnce());
  expect(screen.getByTestId("search").textContent).toBe(`?ai=${id}`);
  expect(screen.queryByRole("dialog")).toBeNull();
});
