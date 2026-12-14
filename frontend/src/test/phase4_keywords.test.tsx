import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({
  api: vi.fn(),
  requireAuth: vi.fn(),
}));

vi.mock("../session", () => ({
  useSession: () => ({
    summary: null,
    summaryError: null,
    reload: vi.fn(),
    refreshSummary: vi.fn(),
    token: "tok",
    requireAuth: state.requireAuth,
  }),
  useMe: () => ({ data: null, error: null, loading: false, retry: vi.fn() }),
}));

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  sendMe: (...args: unknown[]) => state.api(...args),
}));

vi.mock("../liff", () => ({
  openExternalUrl: () => true,
  canSendToChat: () => true,
  sendChatMessage: async () => true,
}));

const { Settings } = await import("../routes/Settings");
const { ApiError } = await import("../api");

afterEach(() => {
  cleanup();
  state.api.mockReset();
  state.requireAuth.mockReset();
});

function openConfirm() {
  render(<Settings />);
  fireEvent.click(screen.getByRole("button", { name: "ล้างคำที่จำไว้" }));
}

describe("Settings: ล้างคำที่จำไว้", () => {
  it("shows the button and sends nothing until the user confirms", () => {
    render(<Settings />);
    expect(screen.getByRole("button", { name: "ล้างคำที่จำไว้" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "ล้างคำที่จำไว้" }));
    expect(screen.getByRole("button", { name: "ยืนยันล้างคำ" })).toBeTruthy();
    expect(state.api).not.toHaveBeenCalled();
  });

  it("cancel closes the confirm step without a request", () => {
    openConfirm();
    fireEvent.click(screen.getByRole("button", { name: "ยกเลิก" }));
    expect(screen.queryByRole("button", { name: "ยืนยันล้างคำ" })).toBeNull();
    expect(screen.getByRole("button", { name: "ล้างคำที่จำไว้" })).toBeTruthy();
    expect(state.api).not.toHaveBeenCalled();
  });

  it("posts an empty object to /api/me/keywords/clear and reports how many words were cleared", async () => {
    state.api.mockResolvedValue({ cleared: 3 });
    openConfirm();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ยืนยันล้างคำ" }));
    });
    expect(state.api).toHaveBeenCalledOnce();
    expect(state.api).toHaveBeenCalledWith("POST", "/api/me/keywords/clear", "tok", {});
    expect(screen.getByRole("status").textContent).toContain("ล้างคำที่จำไว้ 3 คำเรียบร้อยแล้ว");
    expect(screen.queryByRole("button", { name: "ยืนยันล้างคำ" })).toBeNull();
  });

  it("says so when there was nothing to clear", async () => {
    state.api.mockResolvedValue({ cleared: 0 });
    openConfirm();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ยืนยันล้างคำ" }));
    });
    expect(screen.getByRole("status").textContent).toContain("ยังไม่มีคำที่จำไว้ให้ล้าง");
  });

  it("shows a Thai failure message and keeps the confirm step so the user can retry", async () => {
    state.api.mockRejectedValue(new ApiError(503, "DATA_UNAVAILABLE"));
    openConfirm();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ยืนยันล้างคำ" }));
    });
    expect(screen.getByText("ล้างคำที่จำไว้ไม่สำเร็จ กรุณาลองอีกครั้ง")).toBeTruthy();
    expect(screen.getByRole("button", { name: "ยืนยันล้างคำ" })).toBeTruthy();
  });

  it("asks for sign-in again on 401 instead of showing a failure", async () => {
    state.api.mockRejectedValue(new ApiError(401, "UNAUTHORIZED"));
    openConfirm();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ยืนยันล้างคำ" }));
    });
    expect(state.requireAuth).toHaveBeenCalledOnce();
  });

  it("ignores a second click while the first request is still running", async () => {
    let resolve!: (value: { cleared: number }) => void;
    state.api.mockReturnValue(new Promise((r) => { resolve = r; }));
    openConfirm();
    const confirm = screen.getByRole("button", { name: "ยืนยันล้างคำ" });
    await act(async () => {
      fireEvent.click(confirm);
    });
    fireEvent.click(screen.getByRole("button", { name: "กำลังล้าง…" }));
    expect(state.api).toHaveBeenCalledOnce();
    await act(async () => {
      resolve({ cleared: 1 });
    });
  });
});
