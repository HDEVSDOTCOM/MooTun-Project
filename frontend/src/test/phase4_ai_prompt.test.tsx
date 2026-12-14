import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { AiConsentPrompt } from "../components/AiConsentPrompt";

const state = vi.hoisted(() => ({ read: vi.fn(), send: vi.fn() }));
vi.mock("../session", () => ({
  useSession: () => ({ token: "tok", requireAuth: vi.fn() }),
  useMe: () => ({ data: state.read() }),
}));
vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  sendMe: (...args: unknown[]) => state.send(...args),
}));
const show = (path = "/summary") => render(<MemoryRouter initialEntries={[path]}><AiConsentPrompt /></MemoryRouter>);
const yes = () => screen.queryByRole("button", { name: "ยินยอม" });

beforeEach(() => {
  state.read.mockReset().mockReturnValue({ enabled: true, consented: null, decided_at: null });
  state.send.mockReset().mockResolvedValue({ enabled: true, consented: false });
});
afterEach(cleanup);

it("asks only an undecided user, outside Settings, when AI is on", () => {
  show("/settings");
  expect(yes()).toBeNull();
  cleanup();
  state.read.mockReturnValue({ enabled: false, consented: null, decided_at: null });
  show();
  expect(yes()).toBeNull();
  cleanup();
  state.read.mockReturnValue({ enabled: true, consented: false, decided_at: "2026-01-01" });
  show();
  expect(yes()).toBeNull();
});

it("records the answer once and disappears, sending nothing before a press", async () => {
  show();
  expect(state.send).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "ไม่ใช้งาน" }));
  await waitFor(() => expect(yes()).toBeNull());
  expect(state.send.mock.calls).toEqual([["PUT", "/api/me/ai-consent", "tok", { consented: false }]]);
});
