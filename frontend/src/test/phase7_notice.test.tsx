import { cleanup, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { SheetStoppedNotice } from "../components/SheetStoppedNotice";

const state = vi.hoisted(() => ({ summary: null as { sheet_stopped?: boolean } | null, send: vi.fn(), refresh: vi.fn() }));
vi.mock("../session", () => ({
  useSession: () => ({ token: "tok", summary: state.summary, refreshSummary: state.refresh }),
}));
vi.mock("../api", async (original) => ({
  ...(await original<typeof import("../api")>()),
  sendMe: (...args: unknown[]) => state.send(...args),
}));
const page = () => <MemoryRouter><SheetStoppedNotice /></MemoryRouter>;

beforeEach(() => {
  state.send.mockReset().mockResolvedValue(null);
  state.refresh.mockReset();
});
afterEach(cleanup);

it.each([null, {}])("says nothing while the sheet works (%o)", (summary) => {
  state.summary = summary;
  render(page());
  expect(screen.queryByRole("alert")).toBeNull();
  expect(state.send).not.toHaveBeenCalled();
});

it("shows the notice once, reports it, and stays until the page is left", async () => {
  state.summary = { sheet_stopped: true };
  const { rerender, unmount } = render(page());
  expect(screen.getByRole("link", { name: "ตรวจสอบชีต" }).getAttribute("href")).toBe("/settings?section=sheets");
  await waitFor(() => expect(state.refresh).toHaveBeenCalledOnce());
  expect(state.send.mock.calls).toEqual([["POST", "/api/me/sheet/notice-seen", "tok", {}]]);
  state.summary = {};
  rerender(page());
  expect(screen.getByRole("alert")).toBeTruthy();
  unmount();
  render(page());
  expect(screen.queryByRole("alert")).toBeNull();
});

it("keeps the notice when reporting it fails", async () => {
  state.summary = { sheet_stopped: true };
  state.send.mockRejectedValue(new Error("offline"));
  render(page());
  await waitFor(() => expect(state.send).toHaveBeenCalledOnce());
  expect(screen.getByRole("alert")).toBeTruthy();
  expect(state.refresh).not.toHaveBeenCalled();
});
