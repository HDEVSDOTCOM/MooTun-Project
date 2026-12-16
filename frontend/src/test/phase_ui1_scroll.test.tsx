import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter, useNavigate, useSearchParams } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { App } from "../App";
import { previewRead, previewSheetState } from "../dev/fixtures";
import { releaseScroll, ScrollKeeper, useScrollTarget } from "../scroll";

vi.mock("../dev/mode", () => ({ previewMode: false, previewSheet: "" }));
vi.mock("../liff", () => ({
  initLiff: vi.fn(async () => {}), idToken: () => "test-token", isInitialized: () => true,
  login: vi.fn(), tripFundUrl: () => null, canSendToChat: () => false,
}));
vi.mock("react-chartjs-2", () => ({ Bar: () => <canvas />, Line: () => <canvas /> }));

// jsdom has no layout: the page's position, height and resize notices are all stand-ins.
const page = { y: 0, height: 2000 };
const resizes = new Set<() => void>();
const scrollTo = vi.fn();
const intoView = vi.fn(function (this: HTMLElement, _options?: ScrollIntoViewOptions) {});

class FakeResizeObserver {
  constructor(private readonly callback: () => void) {}
  observe() { resizes.add(this.callback); }
  disconnect() { resizes.delete(this.callback); }
}

function grow(height: number) {
  page.height = height;
  act(() => { resizes.forEach((notify) => notify()); });
}

const positions = () => scrollTo.mock.calls.map(([, y]) => y);

beforeEach(() => {
  page.y = 0;
  page.height = 2000;
  vi.stubGlobal("ResizeObserver", FakeResizeObserver);
  vi.spyOn(window, "scrollTo").mockImplementation(scrollTo);
  Object.defineProperty(window, "scrollY", { configurable: true, get: () => page.y });
  Object.defineProperty(document.documentElement, "scrollHeight", { configurable: true, get: () => page.height });
  HTMLElement.prototype.scrollIntoView = intoView;
});

afterEach(() => {
  cleanup();
  releaseScroll();
  resizes.clear();
  vi.clearAllMocks();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
});

function start(path: string, sheet = "") {
  window.history.replaceState({}, "", `/app${path}`);
  vi.stubGlobal("fetch", vi.fn(async (resource: string) => Response.json(
    resource === "/api/me/sheet" ? previewSheetState(sheet) : previewRead(resource))));
  render(<App />);
}

const tab = (name: string) => screen.getByRole("link", { name });

it("opens another tab at the top, and the open tab's own button goes back to the top", async () => {
  start("/summary");
  await screen.findByRole("region", { name: "ทางลัด" });
  page.y = 900;
  fireEvent.click(tab("รายการ"));
  expect(positions()).toEqual([0]);

  scrollTo.mockClear();
  page.y = 900;
  fireEvent.click(tab("รายการ"));
  expect(positions()).toEqual([0]);
});

it("returns Back and Forward to each page's own position, again as its content arrives", async () => {
  start("/summary");
  await screen.findByRole("region", { name: "ทางลัด" });
  page.y = 900;
  fireEvent.click(tab("การออม"));
  page.y = 120;

  scrollTo.mockClear();
  act(() => window.history.back());
  await waitFor(() => expect(positions()).toEqual([900]));
  // The page was still short: the same position is asked for again once it has grown.
  grow(3000);
  expect(positions()).toEqual([900, 900]);

  // The reader takes over: nothing moves the page after that.
  fireEvent.touchStart(window);
  page.y = 300;
  grow(3200);
  expect(positions()).toEqual([900, 900]);

  scrollTo.mockClear();
  act(() => window.history.forward());
  await waitFor(() => expect(positions()).toEqual([120]));
});

it("keeps the position when only the query changes", async () => {
  start("/transactions?date=2026-12-09");
  await screen.findByText("หนังสือเรียน");
  await waitFor(() => expect(intoView).toHaveBeenCalled());
  scrollTo.mockClear();
  intoView.mockClear();
  page.y = 600;
  // Picking a month drops ?date= from the address.
  fireEvent.click(screen.getByRole("button", { name: "เดือนก่อนหน้า" }));
  await screen.findByText("รองเท้าไปเรียน");
  expect(window.location.search).toBe("");
  expect(scrollTo).not.toHaveBeenCalled();
  expect(intoView).not.toHaveBeenCalled();
});

it("lands on a ?date= day that arrives late, and leaves the page there", async () => {
  start("/transactions?date=2026-12-09");
  expect(intoView).not.toHaveBeenCalled();
  await screen.findByText("หนังสือเรียน");
  await waitFor(() => expect(intoView).toHaveBeenCalledOnce());
  expect(intoView.mock.contexts[0]).toBe(document.getElementById("transactions-2026-12-09"));
  // A later block changes the height: the day is brought back, never the top or an old position.
  grow(2600);
  expect(intoView).toHaveBeenCalledTimes(2);
  expect(scrollTo).not.toHaveBeenCalled();
});

it("does not pull a plain tab switch down to a waiting sheet code", async () => {
  start("/summary", "pending");
  await screen.findByRole("region", { name: "ทางลัด" });
  fireEvent.click(tab("ตั้งค่า"));
  await screen.findByLabelText(/^รหัส /);
  expect(intoView).not.toHaveBeenCalled();
});

it("stays at the top when the open ตั้งค่า tab is tapped while a sheet code waits", async () => {
  start("/settings?section=sheets", "pending");
  await screen.findByLabelText(/^รหัส /);
  await waitFor(() => expect(intoView).toHaveBeenCalledOnce());
  intoView.mockClear();
  // First from the linked address to the bare one, then on the bare one itself.
  for (let tap = 0; tap < 2; tap += 1) {
    scrollTo.mockClear();
    page.y = 900;
    fireEvent.click(tab("ตั้งค่า"));
    await waitFor(() => expect(positions()).toEqual([0]));
  }
  expect(intoView).not.toHaveBeenCalled();
});

it("keeps the left entry's position when its own tab is tapped, for Back", async () => {
  start("/transactions?date=2026-12-09");
  await screen.findByText("หนังสือเรียน");
  page.y = 640;
  fireEvent.click(tab("รายการ"));
  expect(window.location.search).toBe("");
  page.y = 0;
  scrollTo.mockClear();
  act(() => window.history.back());
  await waitFor(() => expect(positions()).toEqual([640]));
});

it("still brings a waiting sheet code into view when the page is loaded on it", async () => {
  start("/settings", "pending");
  await screen.findByLabelText(/^รหัส /);
  await waitFor(() => expect(intoView).toHaveBeenCalledOnce());
});

// One page with a late target, to drive every kind of navigation around it.
function Harness() {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const [ready, setReady] = useState(false);
  const moved = (first: boolean) => intoView({ block: "start", inline: first ? "start" : "end" });
  useScrollTarget(params.get("section"), ready, moved);
  return <>
    <button type="button" onClick={() => navigate("/a?section=ai")}>link</button>
    <button type="button" onClick={() => setReady(true)}>arrive</button>
    <button type="button" onClick={() => setParams({}, { replace: true })}>tidy</button>
    <button type="button" onClick={() => navigate("/b")}>away</button>
    <button type="button" onClick={() => navigate(-1)}>back</button>
  </>;
}

const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

it("lands on a linked section of the page already open, and Back then restores instead", async () => {
  render(<MemoryRouter initialEntries={["/a"]}><ScrollKeeper><Harness /></ScrollKeeper></MemoryRouter>);
  page.y = 500;
  press("link");
  // Same page: the keeper stays put and the target waits for its data.
  expect(scrollTo).not.toHaveBeenCalled();
  expect(intoView).not.toHaveBeenCalled();
  press("arrive");
  expect(intoView.mock.calls.map(([options]) => options?.inline)).toEqual(["start"]);
  grow(2400);
  expect(intoView.mock.calls.map(([options]) => options?.inline)).toEqual(["start", "end"]);

  // Tidying the query is not a new visit: nothing is scrolled, by the keeper or the target.
  intoView.mockClear();
  press("tidy");
  expect(intoView).not.toHaveBeenCalled();
  expect(scrollTo).not.toHaveBeenCalled();

  page.y = 700;
  press("away");
  expect(positions()).toEqual([0]);
  scrollTo.mockClear();
  press("back");
  await waitFor(() => expect(positions()).toEqual([700]));
});

it("does not repeat a link's jump when Back returns to it", async () => {
  render(<MemoryRouter initialEntries={["/a?section=ai"]}><ScrollKeeper><Harness /></ScrollKeeper></MemoryRouter>);
  press("arrive");
  expect(intoView).toHaveBeenCalledOnce();
  intoView.mockClear();
  page.y = 50;
  press("away");
  press("back");
  await waitFor(() => expect(positions()).toEqual([0, 50]));
  expect(intoView).not.toHaveBeenCalled();
});
