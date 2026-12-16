import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { TABS } from "../components/TabBar";
import { previewRead } from "../dev/fixtures";

vi.mock("../dev/mode", () => ({ previewMode: false, previewSheet: "" }));
vi.mock("../liff", () => ({
  initLiff: vi.fn(async () => {}), idToken: () => "test-token", isInitialized: () => true,
  login: vi.fn(), tripFundUrl: () => null, canSendToChat: () => false,
}));
vi.mock("react-chartjs-2", () => ({ Bar: () => <canvas />, Line: () => <canvas /> }));

beforeEach(() => {
  vi.spyOn(window, "scrollTo").mockImplementation(() => {});
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
});

function start(path: string) {
  window.history.replaceState({}, "", `/app${path}`);
  vi.stubGlobal("fetch", vi.fn(async (resource: string) => Response.json(previewRead(resource))));
  render(<App />);
}

it.each(TABS)("names the $path tab in one h1 and the document title", async ({ path, label }) => {
  start(`/${path}`);
  const headings = await screen.findAllByRole("heading", { level: 1 });
  expect(headings.map((heading) => heading.textContent)).toEqual([label]);
  expect(headings[0].classList.contains("sr-only")).toBe(true);
  expect(document.title).toBe(`${label} · MooTun`);
  // The brand name stays on screen, as plain text.
  expect(screen.getByText("หมูตุ๋น").tagName).toBe("P");
});

it("renames the page when the tab changes", async () => {
  start("/summary");
  fireEvent.click(await screen.findByRole("link", { name: "การออม" }));
  expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("การออม");
  expect(document.title).toBe("การออม · MooTun");
});
