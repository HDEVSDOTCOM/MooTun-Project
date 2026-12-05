import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({
  available: true,
  send: vi.fn(async (_text: string) => true),
  api: vi.fn(),
}));

vi.mock("../session", () => ({
  useSession: () => ({
    summary: null,
    summaryError: null,
    reload: vi.fn(),
    refreshSummary: vi.fn(),
    token: "tok",
    requireAuth: vi.fn(),
  }),
  useMe: () => ({ data: null, error: null, loading: false, retry: vi.fn() }),
}));

vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  sendMe: (...args: unknown[]) => state.api(...args),
}));

vi.mock("../liff", () => ({
  openExternalUrl: () => true,
  canSendToChat: () => state.available,
  sendChatMessage: (text: string) => state.send(text),
}));

const { Settings } = await import("../routes/Settings");

afterEach(() => {
  cleanup();
  state.available = true;
  state.send.mockReset();
  state.send.mockResolvedValue(true);
  state.api.mockReset();
});

function openSheet() {
  render(<Settings />);
  fireEvent.click(screen.getByRole("button", { name: "แจ้งปัญหา" }));
  return screen.getByLabelText("รายละเอียดปัญหา") as HTMLTextAreaElement;
}

describe("Settings: แจ้งปัญหา", () => {
  it("lists the chat command among the commands", () => {
    render(<Settings />);
    expect(screen.getByText("แจ้งปัญหา กดบันทึกไม่ได้")).toBeTruthy();
  });

  it("opens a textarea limited to 1000 characters with a live counter", () => {
    const textarea = openSheet();
    expect(textarea.maxLength).toBe(1000);
    expect(screen.getByText("0/1000")).toBeTruthy();
    fireEvent.change(textarea, { target: { value: "แอปค้าง" } });
    expect(screen.getByText("7/1000")).toBeTruthy();
  });

  it("sends 'แจ้งปัญหา <text>' to the chat with the trimmed body and shows the PR- hint", async () => {
    const textarea = openSheet();
    fireEvent.change(textarea, { target: { value: "  กดบันทึกแล้วค้าง\nบรรทัดสอง  " } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ส่งแจ้งปัญหา" }));
    });

    expect(state.send).toHaveBeenCalledOnce();
    expect(state.send).toHaveBeenCalledWith("แจ้งปัญหา กดบันทึกแล้วค้าง\nบรรทัดสอง");
    // Never goes through the /api/me write routes.
    expect(state.api).not.toHaveBeenCalled();
    expect(screen.getByRole("status").textContent).toContain("PR-");
    expect(screen.queryByLabelText("รายละเอียดปัญหา")).toBeNull();
  });

  it("refuses an empty or whitespace-only report without sending", async () => {
    const textarea = openSheet();
    const submit = screen.getByRole("button", { name: "ส่งแจ้งปัญหา" }) as HTMLButtonElement;
    expect(submit.disabled).toBe(true);

    fireEvent.change(textarea, { target: { value: "   \n  " } });
    expect(submit.disabled).toBe(true);
    await act(async () => {
      fireEvent.submit(textarea.closest("form")!);
    });
    expect(state.send).not.toHaveBeenCalled();
    expect(screen.getByText("กรุณาพิมพ์รายละเอียดปัญหา")).toBeTruthy();
    expect(textarea.getAttribute("aria-invalid")).toBe("true");
  });

  it("rejects (never truncates) a body over 1000 characters", async () => {
    const textarea = openSheet();
    // maxLength stops typing, but a programmatic value can still exceed it.
    fireEvent.change(textarea, { target: { value: "ก".repeat(1001) } });
    await act(async () => {
      fireEvent.submit(textarea.closest("form")!);
    });
    expect(state.send).not.toHaveBeenCalled();
    expect(screen.getByText("รายละเอียดปัญหาต้องไม่เกิน 1000 ตัวอักษร")).toBeTruthy();
  });

  it("accepts exactly 1000 characters", async () => {
    const textarea = openSheet();
    const body = "ข".repeat(1000);
    fireEvent.change(textarea, { target: { value: body } });
    expect(screen.getByText("1000/1000")).toBeTruthy();
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ส่งแจ้งปัญหา" }));
    });
    expect(state.send).toHaveBeenCalledWith(`แจ้งปัญหา ${body}`);
  });

  it("keeps the text and shows a Thai fallback when LINE refuses the message", async () => {
    state.send.mockResolvedValue(false);
    const textarea = openSheet();
    fireEvent.change(textarea, { target: { value: "แอปค้าง" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ส่งแจ้งปัญหา" }));
    });
    expect(screen.getByRole("alert").textContent).toContain("แจ้งปัญหา <ข้อความ>");
    expect((screen.getByLabelText("รายละเอียดปัญหา") as HTMLTextAreaElement).value).toBe("แอปค้าง");
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("outside a LINE chat shows a Thai hint and cannot open or send", () => {
    state.available = false;
    render(<Settings />);
    expect(screen.getByRole("note").textContent).toContain("แจ้งปัญหา <ข้อความ>");
    const entry = screen.getByRole("button", { name: "แจ้งปัญหา" }) as HTMLButtonElement;
    expect(entry.disabled).toBe(true);
    fireEvent.click(entry);
    expect(screen.queryByLabelText("รายละเอียดปัญหา")).toBeNull();
    expect(state.send).not.toHaveBeenCalled();
  });

  it("cancel closes the sheet without sending", () => {
    const textarea = openSheet();
    fireEvent.change(textarea, { target: { value: "แอปค้าง" } });
    fireEvent.click(screen.getByRole("button", { name: "ยกเลิก" }));
    expect(screen.queryByLabelText("รายละเอียดปัญหา")).toBeNull();
    expect(state.send).not.toHaveBeenCalled();
  });

  it("does not log the report text", async () => {
    const spies = (["log", "info", "warn", "error", "debug"] as const).map((level) =>
      vi.spyOn(console, level).mockImplementation(() => {}),
    );
    const textarea = openSheet();
    fireEvent.change(textarea, { target: { value: "ข้อมูลลับมาก" } });
    await act(async () => {
      fireEvent.click(screen.getByRole("button", { name: "ส่งแจ้งปัญหา" }));
    });
    for (const spy of spies) {
      for (const call of spy.mock.calls) expect(JSON.stringify(call)).not.toContain("ข้อมูลลับมาก");
      spy.mockRestore();
    }
  });
});
