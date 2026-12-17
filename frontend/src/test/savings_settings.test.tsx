import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api";

const state = vi.hoisted(() => ({
  resource: { data: null as unknown, error: null as unknown, loading: false, retry: vi.fn() },
  send: vi.fn(),
  reload: vi.fn(),
  requireAuth: vi.fn(),
  openExternalUrl: vi.fn((_rawUrl: string) => true),
}));

vi.mock("../session", () => ({
  useSession: () => ({
    summary: null,
    summaryError: null,
    reload: state.reload,
    refreshSummary: vi.fn(),
    token: "tok",
    requireAuth: state.requireAuth,
  }),
  useMe: () => state.resource,
}));

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  sendMe: (...args: unknown[]) => state.send(...args),
}));

vi.mock("../liff", () => ({
  openExternalUrl: (rawUrl: string) => state.openExternalUrl(rawUrl),
  canSendToChat: () => false,
  sendChatMessage: async () => false,
}));

const { Savings } = await import("../routes/Savings");
const { Settings } = await import("../routes/Settings");

afterEach(() => {
  cleanup();
  state.resource = { data: null, error: null, loading: false, retry: vi.fn() };
  state.send.mockReset();
  state.reload.mockReset();
  state.requireAuth.mockReset();
  state.openExternalUrl.mockReset();
  state.openExternalUrl.mockReturnValue(true);
});

describe("Savings forms", () => {
  it("disables progress form without a goal and creates a goal with normalized Thai/grouped amount", async () => {
    const retry = vi.fn();
    state.resource = { data: { goal: null, as_of: "2026-01-03T12:00:00+07:00" }, error: null, loading: false, retry };
    state.send.mockResolvedValueOnce({
      goal: {
        title: "ซื้อหนังสือ",
        target_baht: "1500.50",
        saved_baht: "0.00",
        remaining_baht: "1500.50",
        progress_percent: "0.00",
        deadline: null,
      },
      as_of: "2026-01-03T12:00:00+07:00",
    });

    render(<Savings />);

    const progressInput = screen.getByLabelText("จำนวนเงินที่ต้องการออม (บาท)") as HTMLInputElement;
    const progressButton = screen.getByText("เพิ่มเงินออม", { selector: "button" }) as HTMLButtonElement;
    expect(screen.queryByRole("button", { name: "เพิ่มเงินออม" })).toBeNull();
    expect(progressInput.disabled).toBe(true);
    expect(progressButton.disabled).toBe(true);

    fireEvent.change(screen.getByLabelText("ชื่อเป้าหมาย"), { target: { value: "  ซื้อหนังสือ  " } });
    fireEvent.change(screen.getByLabelText("ยอดเป้าหมาย (บาท)"), { target: { value: "๑,๕๐๐.๕๐" } });

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ตั้งเป้าหมาย" }));
    });

    expect(state.send).toHaveBeenCalledWith("PUT", "/api/me/savings", "tok", {
      title: "ซื้อหนังสือ",
      target_baht: "1500.50",
      deadline: null,
    });
    expect(retry).toHaveBeenCalledOnce();
    expect(screen.getByRole("status").textContent).toContain("ตั้งเป้าหมายการออมเรียบร้อยแล้ว");
  });

  it("blocks invalid target amount locally and shows server 422 field error on goal edit", async () => {
    state.resource = {
      data: {
        goal: {
          title: "หนังสือ",
          target_baht: "1500.00",
          saved_baht: "500.00",
          remaining_baht: "1000.00",
          progress_percent: "33.33",
          deadline: "2026-12-31",
        },
        as_of: "2026-01-03T12:00:00+07:00",
      },
      error: null,
      loading: false,
      retry: vi.fn(),
    };
    render(<Savings />);

    fireEvent.click(screen.getByRole("button", { name: "แก้ไขเป้าหมาย" }));
    expect((screen.getByLabelText("ชื่อเป้าหมาย") as HTMLInputElement).value).toBe("หนังสือ");
    expect((screen.getByLabelText("ยอดเป้าหมาย (บาท)") as HTMLInputElement).value).toBe("1500.00");
    expect((screen.getByLabelText("วันครบกำหนด (ไม่บังคับ)") as HTMLInputElement).value).toBe("2026-12-31");

    fireEvent.change(screen.getByLabelText("ยอดเป้าหมาย (บาท)"), { target: { value: "1,20.5" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "บันทึกเป้าหมาย" }));
    });
    expect(state.send).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toContain("คั่นหลักพันด้วยลูกน้ำไม่ถูกต้อง");

    fireEvent.change(screen.getByLabelText("ยอดเป้าหมาย (บาท)"), { target: { value: "2,000" } });
    fireEvent.click(screen.getByRole("button", { name: "ล้างวันครบกำหนด" }));
    state.send.mockRejectedValueOnce(new ApiError(422, "INVALID_FIELD", "deadline", "รูปแบบวันครบกำหนดไม่ถูกต้อง"));

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "บันทึกเป้าหมาย" }));
    });

    expect(state.send).toHaveBeenCalledWith("PUT", "/api/me/savings", "tok", {
      title: "หนังสือ",
      target_baht: "2000",
      deadline: null,
    });
    expect(screen.getByRole("alert").textContent).toBe("รูปแบบวันครบกำหนดไม่ถูกต้อง");
  });

  it.each([
    ["ตั้งเป้าหมาย", false], ["บันทึกเป้าหมาย", true], ["เพิ่มเงินออม", true],
  ])("says กำลังบันทึก… on %s until the answer comes", async (label, hasGoal) => {
    const goal = { title: "หนังสือ", target_baht: "1500.00", saved_baht: "500.00", remaining_baht: "1000.00",
      progress_percent: "33.33", deadline: null };
    const data = { goal: hasGoal ? goal : null, as_of: "2026-01-03T12:00:00+07:00" };
    state.resource = { data, error: null, loading: false, retry: vi.fn() };
    let answer = (_: unknown) => {};
    state.send.mockReturnValueOnce(new Promise((resolve) => { answer = resolve; }));
    render(<Savings />);
    if (label === "บันทึกเป้าหมาย") fireEvent.click(screen.getByRole("button", { name: "แก้ไขเป้าหมาย" }));
    if (!hasGoal) {
      fireEvent.change(screen.getByLabelText("ชื่อเป้าหมาย"), { target: { value: "หนังสือ" } });
      fireEvent.change(screen.getByLabelText("ยอดเป้าหมาย (บาท)"), { target: { value: "1500" } });
    }
    if (label === "เพิ่มเงินออม") {
      fireEvent.change(screen.getByLabelText("จำนวนเงินที่ต้องการออม (บาท)"), { target: { value: "100" } });
    }
    const button = screen.getByRole("button", { name: label }) as HTMLButtonElement;
    fireEvent.click(button);
    expect(button.textContent).toBe("กำลังบันทึก…");
    expect(button.disabled).toBe(true);
    await act(async () => answer(data));
    expect(screen.queryByText("กำลังบันทึก…")).toBeNull();
  });

  it("reuses request_id on identical progress retry, mints a new one on change, and refreshes on success", async () => {
    const retry = vi.fn();
    state.resource = {
      data: {
        goal: {
          title: "หนังสือ",
          target_baht: "1500.00",
          saved_baht: "500.00",
          remaining_baht: "1000.00",
          progress_percent: "33.33",
          deadline: null,
        },
        as_of: "2026-01-03T12:00:00+07:00",
      },
      error: null,
      loading: false,
      retry,
    };
    state.send
      .mockRejectedValueOnce(new ApiError(503, "DATA_UNAVAILABLE"))
      .mockRejectedValueOnce(new ApiError(409, "CONFLICT", undefined, "มีคำสั่งอื่นค้างอยู่"))
      .mockResolvedValueOnce({
        goal: {
          title: "หนังสือ",
          target_baht: "1500.00",
          saved_baht: "1700.50",
          remaining_baht: "0.00",
          progress_percent: "100.00",
          deadline: null,
        },
        as_of: "2026-01-03T12:00:00+07:00",
      });

    render(<Savings />);

    const amountInput = screen.getByLabelText("จำนวนเงินที่ต้องการออม (บาท)");
    fireEvent.change(amountInput, { target: { value: "1,000" } });

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "เพิ่มเงินออม" }));
    });
    const firstBody = state.send.mock.calls[0][3] as { request_id: string; amount_baht: string };
    expect(firstBody.request_id).toMatch(/^[0-9a-f]{32}$/);
    expect(firstBody.amount_baht).toBe("1000");

    // Retry same amount -> exact same request_id
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "เพิ่มเงินออม" }));
    });
    const secondBody = state.send.mock.calls[1][3] as { request_id: string; amount_baht: string };
    expect(secondBody.request_id).toBe(firstBody.request_id);
    expect(screen.getByRole("alert").textContent).toContain("มีคำสั่งอื่นค้างอยู่");

    // Change amount -> fresh request_id
    fireEvent.change(amountInput, { target: { value: "1,200.50" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "เพิ่มเงินออม" }));
    });
    const thirdBody = state.send.mock.calls[2][3] as { request_id: string; amount_baht: string };
    expect(thirdBody.request_id).toMatch(/^[0-9a-f]{32}$/);
    expect(thirdBody.request_id).not.toBe(firstBody.request_id);
    expect(thirdBody.amount_baht).toBe("1200.50");
    // The first amount may have counted: this one replaces it.
    expect(firstBody).not.toHaveProperty("replaces");
    expect(thirdBody).toHaveProperty("replaces", [firstBody.request_id]);
    expect(retry).toHaveBeenCalledOnce();
    expect((amountInput as HTMLInputElement).value).toBe("");

    // Settled: the next entry stands on its own.
    fireEvent.change(amountInput, { target: { value: "1,200.50" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "เพิ่มเงินออม" }));
    });
    const fourthBody = state.send.mock.calls[3][3] as { request_id: string };
    expect(fourthBody).not.toHaveProperty("replaces");
    expect(fourthBody.request_id).not.toBe(thirdBody.request_id);
  });

  it("replaces every unsettled try, newest first, when the amount changes more than once", async () => {
    const goal = { title: "หนังสือ", target_baht: "1500.00", saved_baht: "500.00", remaining_baht: "1000.00", progress_percent: "33.33", deadline: null };
    state.resource = { data: { goal, as_of: "2026-01-03T12:00:00+07:00" }, error: null, loading: false, retry: vi.fn() };
    state.send.mockRejectedValue(new TypeError("Failed to fetch"));
    render(<Savings />);
    for (const value of ["100", "150", "100"]) {
      fireEvent.change(screen.getByLabelText("จำนวนเงินที่ต้องการออม (บาท)"), { target: { value } });
      await act(async () => { fireEvent.click(screen.getByRole("button", { name: "เพิ่มเงินออม" })); });
    }
    const [first, second, third] = state.send.mock.calls.map((call) => call[3] as { request_id: string; replaces?: string[] });
    expect(second.replaces).toEqual([first.request_id]);
    expect(third.replaces).toEqual([second.request_id, first.request_id]);
  });
});

describe("Settings actions", () => {
  it("downloads CSV via POST /api/me/export and handles 404 / 503 errors", async () => {
    state.send
      .mockResolvedValueOnce({ url: "https://mootoon.example/export/abc" })
      .mockRejectedValueOnce(new ApiError(404, "NOT_FOUND"))
      .mockRejectedValueOnce(new ApiError(503, "DATA_UNAVAILABLE"));

    render(<Settings />);

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ดาวน์โหลด CSV" }));
    });
    expect(state.send).toHaveBeenCalledWith("POST", "/api/me/export", "tok", {});
    expect(state.openExternalUrl).toHaveBeenCalledWith("https://mootoon.example/export/abc");
    expect(screen.getByRole("status").textContent).toContain("กำลังเปิดลิงก์ดาวน์โหลด CSV");

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ดาวน์โหลด CSV" }));
    });
    expect(screen.getByRole("alert").textContent).toContain("ยังไม่มีรายการสำหรับส่งออก");

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ดาวน์โหลด CSV" }));
    });
    expect(screen.getByRole("alert").textContent).toContain("ไม่สามารถสร้างลิงก์ดาวน์โหลดได้ชั่วคราว");
  });

  it("shows error when export returns a rejected non-https URL", async () => {
    state.send.mockResolvedValueOnce({ url: "http://insecure.example/export/abc" });
    state.openExternalUrl.mockReturnValueOnce(false);
    render(<Settings />);

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ดาวน์โหลด CSV" }));
    });
    expect(screen.getByRole("alert").textContent).toContain("ไม่สามารถเปิดลิงก์ดาวน์โหลดได้");
  });

  it("validates feedback rating, submits with request_id reuse on retry, and clears form on success", async () => {
    state.send
      .mockRejectedValueOnce(new ApiError(503, "DATA_UNAVAILABLE"))
      .mockResolvedValueOnce(null);

    render(<Settings />);

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ส่งข้อเสนอแนะ" }));
    });
    expect(state.send).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toContain("กรุณาเลือกคะแนนระหว่าง 1 ถึง 5 ดาว");

    fireEvent.click(screen.getByRole("radio", { name: "5 ดาว" }));
    fireEvent.change(screen.getByLabelText("ข้อเสนอแนะเพิ่มเติม (ไม่บังคับ)"), {
      target: { value: "  ใช้งานสะดวกขึ้นมาก  " },
    });

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ส่งข้อเสนอแนะ" }));
    });
    const firstBody = state.send.mock.calls[0][3] as { request_id: string; rating: number; comment: string | null };
    expect(firstBody.request_id).toMatch(/^[0-9a-f]{32}$/);
    expect(firstBody.rating).toBe(5);
    expect(firstBody.comment).toBe("ใช้งานสะดวกขึ้นมาก");

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ส่งข้อเสนอแนะ" }));
    });
    const secondBody = state.send.mock.calls[1][3] as { request_id: string };
    expect(secondBody.request_id).toBe(firstBody.request_id);
    expect(screen.getByRole("status").textContent).toContain("ขอบคุณสำหรับคะแนนและข้อเสนอแนะ");
    expect((screen.getByLabelText("ข้อเสนอแนะเพิ่มเติม (ไม่บังคับ)") as HTMLTextAreaElement).value).toBe("");
  });

  it("executes two-step delete-all confirm flow and reloads session on success", async () => {
    const actionId = "a".repeat(32);
    state.send
      .mockResolvedValueOnce({
        action_id: actionId,
        version: 1,
        transaction_count: 14,
        expires_at: "2026-01-03T12:02:00+00:00",
      })
      .mockResolvedValueOnce(null);

    render(<Settings />);
    expect(screen.getByText(/ข้อเสนอแนะ และรายงานปัญหาทั้งหมดอย่างถาวร/)).toBeTruthy();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ลบข้อมูลทั้งหมด" }));
    });
    expect(state.send).toHaveBeenCalledWith("POST", "/api/me/delete-all", "tok", {});
    expect(screen.getByRole("alert").textContent).toContain("14 รายการ");
    expect(screen.getByRole("alert").textContent).toContain("รายงานปัญหา");

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ยืนยันลบข้อมูลทั้งหมด" }));
    });
    expect(state.send).toHaveBeenCalledWith("POST", "/api/me/delete-all/confirm", "tok", {
      action_id: actionId,
      version: 1,
    });
    expect(state.reload).toHaveBeenCalledOnce();
    expect(screen.getByRole("status").textContent).toContain("ลบข้อมูลทั้งหมดเรียบร้อยแล้ว");
  });

  it("handles delete-all cancel, 409 conflict reset, and unmount cancel", async () => {
    const actionId = "b".repeat(32);
    state.send
      .mockResolvedValueOnce({
        action_id: actionId,
        version: 2,
        transaction_count: 3,
        expires_at: "2026-01-03T12:02:00+00:00",
      })
      .mockRejectedValueOnce(new ApiError(409, "CONFLICT"))
      .mockResolvedValueOnce({
        action_id: "c".repeat(32),
        version: 3,
        transaction_count: 3,
        expires_at: "2026-01-03T12:04:00+00:00",
      })
      .mockResolvedValueOnce(null);

    const view = render(<Settings />);

    // Step 1 -> 409 on confirm -> resets to step 1 with retry prompt
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ลบข้อมูลทั้งหมด" }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ยืนยันลบข้อมูลทั้งหมด" }));
    });
    expect(screen.getByRole("alert").textContent).toContain("กรุณาเริ่มใหม่อีกครั้ง");
    expect(screen.getByRole("button", { name: "ลบข้อมูลทั้งหมด" })).toBeTruthy();

    // Start again and unmount without confirming -> calls cancel
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ลบข้อมูลทั้งหมด" }));
    });
    view.unmount();

    expect(state.send).toHaveBeenLastCalledWith("POST", "/api/me/delete-all/cancel", "tok", {
      action_id: "c".repeat(32),
      version: 3,
    });
  });

  it("calls cancel button explicitly and surfaces 404 when no data exists", async () => {
    const actionId = "d".repeat(32);
    state.send
      .mockResolvedValueOnce({
        action_id: actionId,
        version: 1,
        transaction_count: 1,
        expires_at: "2026-01-03T12:02:00+00:00",
      })
      .mockResolvedValueOnce(null)
      .mockRejectedValueOnce(new ApiError(404, "NOT_FOUND"));

    render(<Settings />);

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ลบข้อมูลทั้งหมด" }));
    });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ยกเลิก" }));
    });
    expect(state.send).toHaveBeenCalledWith("POST", "/api/me/delete-all/cancel", "tok", {
      action_id: actionId,
      version: 1,
    });
    expect(screen.getByRole("button", { name: "ลบข้อมูลทั้งหมด" })).toBeTruthy();

    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ลบข้อมูลทั้งหมด" }));
    });
    expect(screen.getByRole("alert").textContent).toContain("ไม่มีข้อมูลให้ลบ");
  });

  it("shows updated command list including partial edit and multi-line batch", () => {
    render(<Settings />);
    expect(screen.getByText(/แก้ 60 \/ แก้ เมื่อวาน/)).toBeTruthy();
    expect(screen.getByText(/กะเพรา 50 ↵ ชาไทย 45/)).toBeTruthy();
  });
});
