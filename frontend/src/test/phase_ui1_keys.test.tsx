import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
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

const radios = (name: string) => within(screen.getByRole("radiogroup", { name })).getAllByRole("radio");
const checked = (items: HTMLElement[]) => items.map((item) => item.getAttribute("aria-checked"));
const stops = (items: HTMLElement[]) => items.map((item) => item.tabIndex);

it("gives a segmented control one tab stop, and arrows move and select, wrapping", async () => {
  start("/transactions");
  await screen.findByRole("radiogroup", { name: "ประเภทรายการ" });
  const items = () => radios("ประเภทรายการ");
  expect(stops(items())).toEqual([0, -1, -1, -1]);

  items()[0].focus();
  fireEvent.keyDown(items()[0], { key: "ArrowRight" });
  expect(checked(items())).toEqual(["false", "true", "false", "false"]);
  expect(document.activeElement).toBe(items()[1]);
  expect(stops(items())).toEqual([-1, 0, -1, -1]);

  fireEvent.keyDown(items()[1], { key: "ArrowUp" });
  fireEvent.keyDown(items()[0], { key: "ArrowLeft" });
  expect(document.activeElement).toBe(items()[3]);
  fireEvent.keyDown(items()[3], { key: "ArrowDown" });
  expect(checked(items())).toEqual(["true", "false", "false", "false"]);

  // Back (Alt+Left) and ordinary keys stay the browser's.
  expect(fireEvent.keyDown(items()[0], { key: "ArrowLeft", altKey: true })).toBe(true);
  expect(fireEvent.keyDown(items()[0], { key: "a" })).toBe(true);
  expect(checked(items())).toEqual(["true", "false", "false", "false"]);
});

it("gives the star rating one tab stop, and arrows move and select", async () => {
  start("/settings");
  await screen.findByRole("radiogroup", { name: "คะแนนความพึงพอใจ" });
  const stars = () => radios("คะแนนความพึงพอใจ");
  // Nothing chosen yet: the first star is the way in.
  expect(stops(stars())).toEqual([0, -1, -1, -1, -1]);
  stars()[0].focus();
  fireEvent.keyDown(stars()[0], { key: "ArrowLeft" });
  expect(checked(stars())).toEqual(["false", "false", "false", "false", "true"]);
  expect(document.activeElement).toBe(stars()[4]);
  fireEvent.keyDown(stars()[4], { key: "ArrowRight" });
  fireEvent.keyDown(stars()[0], { key: "ArrowDown" });
  expect(checked(stars())).toEqual(["false", "true", "false", "false", "false"]);
  expect(stops(stars())).toEqual([-1, 0, -1, -1, -1]);
});
