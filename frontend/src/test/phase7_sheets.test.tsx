import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ApiError, type SheetLink, type SheetState } from "../api";
import { SheetsCard } from "../components/SheetsCard";

const state = vi.hoisted(() => ({
  read: vi.fn(), send: vi.fn(), retry: vi.fn(), requireAuth: vi.fn(), open: vi.fn(),
}));
vi.mock("../session", () => ({
  useSession: () => ({ token: "tok", requireAuth: state.requireAuth }),
  useMe: (path: string) => ({ data: state.read(path), retry: state.retry }),
}));
vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  sendMe: (...args: unknown[]) => state.send(...args),
}));
vi.mock("../liff", () => ({ openExternalUrl: (url: string) => state.open(url) }));

const EMAIL = "mootun@example.iam.gserviceaccount.com";
const URL = "https://docs.google.com/spreadsheets/d/abc/edit";
const base: SheetState = { enabled: true, service_account_email: EMAIL, link: null };
const linked: SheetLink = {
  status: "active", sheet_url: URL, nickname: null, linked_at: "2026-12-15T10:00:00+07:00", error: null, queued: 0, challenge: null,
};
const pending: SheetState = {
  ...base,
  link: {
    ...linked, status: "pending", linked_at: null,
    challenge: { tab: "MooTun-verify", code: "BCDFGH", expires_at: "2026-12-15T07:30:00+00:00", tries_left: 6 },
  },
};
const active: SheetState = { ...base, link: linked };
const button = (name: string) => screen.getByRole("button", { name });

beforeEach(() => {
  Object.values(state).forEach((mock) => mock.mockReset());
  state.read.mockReturnValue(base);
  Element.prototype.scrollIntoView = vi.fn();
});
afterEach(() => {
  cleanup();
  window.history.replaceState(null, "", "/");
});

it.each([null, { enabled: false }, { enabled: true, consented: null }])("stays hidden for %o", (data) => {
  state.read.mockReturnValue(data);
  const { container } = render(<SheetsCard />);
  expect(container.textContent).toBe("");
});

it("shows the email, warns who can see the rows, and asks for a code", async () => {
  state.send.mockResolvedValue(pending);
  render(<SheetsCard />);
  fireEvent.click(button("เริ่มเชื่อมชีต"));
  expect(screen.getByText(EMAIL)).toBeTruthy();
  expect(screen.getByText(/ทุกคนที่เปิดชีตนี้ได้จะเห็นรายการทั้งหมด/)).toBeTruthy();
  fireEvent.click(button("สร้างรหัส"));
  expect(screen.getByText("กรุณาวางลิงก์ชีต")).toBeTruthy();
  expect(state.send).not.toHaveBeenCalled();

  fireEvent.change(screen.getByLabelText("ลิงก์ของชีต"), { target: { value: ` ${URL} ` } });
  fireEvent.click(button("สร้างรหัส"));
  await screen.findByText("BCDFGH");
  expect(state.send.mock.calls[0]).toEqual(
    ["POST", "/api/me/sheet/link", "tok", { request_id: expect.stringMatching(/^[0-9a-f]{32}$/), sheet_url: URL }]);
  expect(screen.getByText("ใช้ได้ถึง 14:30 น.")).toBeTruthy();
  fireEvent.click(button("เปิดชีต"));
  expect(state.open).toHaveBeenCalledWith(URL);
});

it("keeps the request id for a retry and shows the server's reason under the field", async () => {
  state.send.mockRejectedValue(new ApiError(422, "INVALID_FIELD", "sheet_url", "กรุณาแชร์ชีต"));
  render(<SheetsCard />);
  fireEvent.click(button("เริ่มเชื่อมชีต"));
  const input = screen.getByLabelText("ลิงก์ของชีต");
  fireEvent.change(input, { target: { value: URL } });
  fireEvent.click(button("สร้างรหัส"));
  await screen.findByText("กรุณาแชร์ชีต");
  fireEvent.click(button("สร้างรหัส"));
  await waitFor(() => expect(state.send).toHaveBeenCalledTimes(2));
  expect(state.send.mock.calls[0][3].request_id).toBe(state.send.mock.calls[1][3].request_id);
  await screen.findByText("กรุณาแชร์ชีต");
  fireEvent.change(input, { target: { value: `${URL}#gid=1` } });
  fireEvent.click(button("สร้างรหัส"));
  await waitFor(() => expect(state.send).toHaveBeenCalledTimes(3));
  expect(state.send.mock.calls[2][3].request_id).not.toBe(state.send.mock.calls[0][3].request_id);
});

it("copies the email, or selects it when the WebView refuses", async () => {
  const writeText = vi.fn().mockResolvedValueOnce(undefined).mockRejectedValueOnce(new Error("no"));
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
  render(<SheetsCard />);
  fireEvent.click(button("เริ่มเชื่อมชีต"));
  fireEvent.click(button("คัดลอก"));
  await screen.findByText("คัดลอกแล้ว");
  expect(writeText).toHaveBeenCalledWith(EMAIL);
  fireEvent.click(button("คัดลอก"));
  await screen.findByText("กรุณากดค้างที่ข้อความเพื่อคัดลอก");
  expect(window.getSelection()?.toString()).toBe(EMAIL);
});

it("comes back to the code after LINE reloads the page", () => {
  state.read.mockReturnValue(pending);
  render(<SheetsCard />);
  expect(Element.prototype.scrollIntoView).toHaveBeenCalledOnce();
  expect(screen.getByLabelText("รหัส BCDFGH")).toBeTruthy();
});

it.each([["?section=sheets", 1], ["", 0]])("scrolls here from chat for %s", (search, times) => {
  window.history.replaceState(null, "", `/app/settings${search}`);
  render(<SheetsCard />);
  expect(Element.prototype.scrollIntoView).toHaveBeenCalledTimes(times);
});

it("explains a wrong code, reloads the tries, then links", async () => {
  state.read.mockReturnValue(pending);
  state.send.mockRejectedValueOnce(new ApiError(422, "INVALID_FIELD", "code", "รหัสในเซลล์ A1 ไม่ตรง ตรวจสอบได้อีก 5 ครั้ง"))
    .mockResolvedValueOnce(active);
  render(<SheetsCard />);
  fireEvent.click(button("ตรวจสอบรหัส"));
  await screen.findByText(/ตรวจสอบได้อีก 5 ครั้ง/);
  expect(state.retry).toHaveBeenCalledOnce();
  fireEvent.click(button("ตรวจสอบรหัส"));
  await screen.findByText("เชื่อมชีตเรียบร้อยแล้ว");
  expect(screen.queryByText("BCDFGH")).toBeNull();
  const ids = state.send.mock.calls.map((call) => call[3].request_id);
  expect(ids[0]).not.toBe(ids[1]);
});

it("saves and clears the nickname, off by default", async () => {
  state.read.mockReturnValue(active);
  state.send.mockResolvedValueOnce({ ...base, link: { ...linked, nickname: "หมู" } }).mockResolvedValueOnce(active);
  render(<SheetsCard />);
  expect(screen.queryByRole("button", { name: "ไม่แสดงชื่อเล่น" })).toBeNull();
  fireEvent.change(screen.getByLabelText("ชื่อเล่นในชีต"), { target: { value: " หมู " } });
  fireEvent.click(button("บันทึก"));
  await screen.findByText("บันทึกชื่อเล่นเรียบร้อยแล้ว");
  fireEvent.click(button("ไม่แสดงชื่อเล่น"));
  await screen.findByText("ปิดการแสดงชื่อเล่นแล้ว");
  expect(state.send.mock.calls.map((call) => [call[0], call[3]])).toEqual([
    ["PATCH", { nickname: "หมู" }], ["PATCH", { nickname: null }],
  ]);
});

it("asks before unlinking and says the rows stay", async () => {
  state.read.mockReturnValue(active);
  state.send.mockResolvedValue(null);
  render(<SheetsCard />);
  fireEvent.click(button("ยกเลิกการเชื่อม"));
  expect(state.send).not.toHaveBeenCalled();
  fireEvent.click(button("ยืนยัน"));
  await screen.findByText("ยกเลิกการเชื่อมแล้ว แถวเดิมในชีตยังอยู่ครบ");
  expect(state.send.mock.calls).toEqual([["DELETE", "/api/me/sheet", "tok", { confirm: true }]]);
  expect(button("เริ่มเชื่อมชีต")).toBeTruthy();
});

it("shows why sending stopped and resumes", async () => {
  state.read.mockReturnValue({ ...base, link: { ...linked, status: "error", error: "ระบบไม่มีสิทธิ์แก้ไขชีตนี้แล้ว" } });
  state.send.mockResolvedValue(active);
  render(<SheetsCard />);
  expect(screen.getByText("ระบบไม่มีสิทธิ์แก้ไขชีตนี้แล้ว")).toBeTruthy();
  expect(screen.getByText(/การบันทึกรายการยังใช้งานได้ตามปกติ/)).toBeTruthy();
  fireEvent.click(button("ตรวจสอบอีกครั้ง"));
  await screen.findByText("ชีตกลับมาใช้งานได้แล้ว");
  expect(state.send.mock.calls[0].slice(0, 2)).toEqual(["POST", "/api/me/sheet/resume"]);
});

it("asks to sign in again on 401 and never double-sends", async () => {
  state.read.mockReturnValue(pending);
  let reject: (reason: unknown) => void = () => {};
  state.send.mockReturnValue(new Promise((_, fail) => { reject = fail; }));
  render(<SheetsCard />);
  fireEvent.click(button("ตรวจสอบรหัส"));
  fireEvent.click(screen.getByRole("button", { name: "กำลังตรวจสอบ…" }));
  expect(state.send).toHaveBeenCalledOnce();
  reject(new ApiError(401, "UNAUTHORIZED"));
  await waitFor(() => expect(state.requireAuth).toHaveBeenCalledOnce());
});

it("exports every transaction to a new tab and says which", async () => {
  state.read.mockReturnValue(active);
  state.send.mockResolvedValue({ tab: "MooTun export 2026-12-15", rows: 1250 });
  render(<SheetsCard />);
  fireEvent.click(button("ส่งออกไปที่ชีต"));
  await screen.findByText("ส่งออก 1,250 รายการไปที่แท็บ “MooTun export 2026-12-15” เรียบร้อยแล้ว");
  expect(state.send.mock.calls[0]).toEqual(
    ["POST", "/api/me/sheet/export", "tok", { request_id: expect.stringMatching(/^[0-9a-f]{32}$/) }]);
  expect(button("ยกเลิกการเชื่อม"), "still linked").toBeTruthy();
});

it("repeats an export with the same id only while its answer is unknown", async () => {
  state.read.mockReturnValue(active);
  state.send.mockRejectedValueOnce(new TypeError("network"))
    .mockRejectedValueOnce(new ApiError(404, "NOT_FOUND", undefined, "ยังไม่มีรายการสำหรับส่งออก"))
    .mockResolvedValueOnce({ tab: "t", rows: 1 });
  render(<SheetsCard />);
  fireEvent.click(button("ส่งออกไปที่ชีต"));
  await screen.findByText("ดำเนินการไม่สำเร็จ กรุณาลองอีกครั้ง");
  fireEvent.click(button("ส่งออกไปที่ชีต"));
  await screen.findByText("ยังไม่มีรายการสำหรับส่งออก");
  fireEvent.click(button("ส่งออกไปที่ชีต"));
  await screen.findByText(/เรียบร้อยแล้ว/);
  const ids = state.send.mock.calls.map((call) => call[3].request_id);
  expect(ids[1]).toBe(ids[0]);
  expect(ids[2]).not.toBe(ids[0]);
});

it("shows how many changes wait, and no export while the sheet is broken", () => {
  state.read.mockReturnValue({ ...base, link: { ...linked, status: "error", error: "หยุด", queued: 3 } });
  render(<SheetsCard />);
  expect(screen.getByText("รอส่ง 3 รายการ")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "ส่งออกไปที่ชีต" })).toBeNull();
  cleanup();
  state.read.mockReturnValue(active);
  render(<SheetsCard />);
  expect(screen.queryByText(/รอส่ง/)).toBeNull();
});
