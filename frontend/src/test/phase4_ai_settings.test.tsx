import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ApiError } from "../api";
import { Settings } from "../routes/Settings";

const state = vi.hoisted(() => ({ read: vi.fn(), send: vi.fn(), requireAuth: vi.fn() }));
vi.mock("../session", () => ({
  useSession: () => ({ token: "tok", requireAuth: state.requireAuth }),
  useMe: (path: string) => ({ data: state.read(path) }),
}));
vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  sendMe: (...args: unknown[]) => state.send(...args),
}));
const toggle = () => screen.getByRole("switch", { name: "ให้ AI ช่วยอ่านข้อความ" });

beforeEach(() => {
  state.read.mockReset().mockReturnValue({ enabled: true, consented: null, decided_at: null });
  state.send.mockReset();
  state.requireAuth.mockReset();
});
afterEach(cleanup);

it("hides the consent control when server-side AI is unavailable", () => {
  state.read.mockReturnValue({ enabled: false, consented: true, decided_at: "2026-01-01" });
  render(<Settings />);
  expect(screen.queryByRole("switch", { name: "ให้ AI ช่วยอ่านข้อความ" })).toBeNull();
  expect(state.read).toHaveBeenCalledWith("/api/me/ai-consent");
  expect(state.send).not.toHaveBeenCalled();
});

it("explains data sharing and explicitly opts in then out", async () => {
  state.send.mockResolvedValueOnce({ enabled: true, consented: true }).mockResolvedValueOnce({ enabled: true, consented: false });
  render(<Settings />);
  expect(screen.getByText(/บริการ AI ภายนอก/)).toBeTruthy();
  expect(toggle().getAttribute("aria-checked")).toBe("false");
  expect(state.send).not.toHaveBeenCalled();
  fireEvent.click(toggle());
  await waitFor(() => expect(toggle().getAttribute("aria-checked")).toBe("true"));
  fireEvent.click(toggle());
  await waitFor(() => expect(toggle().getAttribute("aria-checked")).toBe("false"));
  expect(state.send.mock.calls).toEqual([
    ["PUT", "/api/me/ai-consent", "tok", { consented: true }],
    ["PUT", "/api/me/ai-consent", "tok", { consented: false }],
  ]);
});

it("preserves consent on failure and requires login on 401", async () => {
  state.read.mockReturnValue({ enabled: true, consented: true });
  state.send.mockRejectedValueOnce(new Error("offline")).mockRejectedValueOnce(new ApiError(401, "UNAUTHORIZED"));
  render(<Settings />);
  fireEvent.click(toggle());
  await screen.findByText("บันทึกการตั้งค่าไม่สำเร็จ กรุณาลองอีกครั้ง");
  expect(toggle().getAttribute("aria-checked")).toBe("true");
  fireEvent.click(toggle());
  await waitFor(() => expect(state.requireAuth).toHaveBeenCalledOnce());
  expect(toggle().getAttribute("aria-checked")).toBe("true");
});

// The chat consent card's "อ่านรายละเอียด" link opens /settings?section=ai.
it.each([["?section=ai", 1], ["", 0]])("scrolls to the AI section for %s", (search, times) => {
  const scroll = vi.fn();
  Element.prototype.scrollIntoView = scroll;
  window.history.replaceState(null, "", `/app/settings${search}`);
  render(<Settings />);
  expect(scroll).toHaveBeenCalledTimes(times);
  window.history.replaceState(null, "", "/");
});
