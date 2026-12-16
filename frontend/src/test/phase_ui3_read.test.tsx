import { act, cleanup, render } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { SessionProvider, useMe, useSession } from "../session";

vi.mock("../dev/mode", () => ({ previewMode: false, previewSheet: "" }));
const liff = vi.hoisted(() => ({ token: "token-a" }));
vi.mock("../liff", () => ({
  initLiff: vi.fn(async () => {}), idToken: () => liff.token, isInitialized: () => true, login: vi.fn(),
}));

interface Request { path: string; token: string | null; answer: (body: unknown, status?: number) => Promise<void> }
interface Seen { path: string; value: string | null; error: boolean; loading: boolean; refreshing: boolean }

const NOVEMBER = "/api/me/transactions?month=2026-11";
const DECEMBER = "/api/me/transactions?month=2026-12";
const SUMMARY = "/api/me/summary";
let requests: Request[];
let seen: Seen[];
let retry: () => void;
let session: ReturnType<typeof useSession>;

function Reader({ path, version }: { path: string; version: number }) {
  const read = useMe<{ value: string }>(path, version);
  retry = read.retry;
  seen.push({
    path, value: read.data?.value ?? null, error: read.error !== null, loading: read.loading, refreshing: read.refreshing,
  });
  return null;
}

// Stays mounted while the app is hidden or signed out, like the add sheet above the pages.
function Page(props: { path: string; version: number }) {
  session = useSession();
  return <Reader {...props} />;
}

const page = (path: string, version = 0) => <SessionProvider><Page path={path} version={version} /></SessionProvider>;
const waiting = (path: string) => requests.filter((request) => request.path === path);
const last = () => seen.at(-1)!;

async function start(path = DECEMBER) {
  const view = render(page(path));
  await act(async () => {});
  await waiting(SUMMARY)[0].answer({ month: 12 });
  return view;
}

async function hide(hidden: boolean) {
  Object.defineProperty(document, "hidden", { configurable: true, get: () => hidden });
  await act(async () => { document.dispatchEvent(new Event("visibilitychange")); });
}

beforeEach(() => {
  requests = [];
  seen = [];
  liff.token = "token-a";
  // Answers even after the request was aborted, so only the app itself can ignore a late one.
  vi.stubGlobal("fetch", vi.fn((path: string, init?: RequestInit) => new Promise((resolve) => {
    requests.push({
      path, token: new Headers(init?.headers).get("Authorization"),
      answer: async (body, status = 200) => { await act(async () => resolve(Response.json(body, { status }))); },
    });
  })));
});

afterEach(() => {
  cleanup();
  Object.defineProperty(document, "hidden", { configurable: true, get: () => false });
  vi.unstubAllGlobals();
});

it("keeps the data of the same path while it is read again", async () => {
  const view = await start();
  expect(last()).toEqual({ path: DECEMBER, value: null, error: false, loading: true, refreshing: false });
  await waiting(DECEMBER)[0].answer({ value: "old" });
  expect(last()).toEqual({ path: DECEMBER, value: "old", error: false, loading: false, refreshing: false });

  seen = [];
  view.rerender(page(DECEMBER, 1));
  expect(seen.length).toBeGreaterThan(0);
  for (const each of seen) expect(each).toEqual({ path: DECEMBER, value: "old", error: false, loading: false, refreshing: true });
  await waiting(DECEMBER)[1].answer({ value: "new" });
  expect(last()).toEqual({ path: DECEMBER, value: "new", error: false, loading: false, refreshing: false });

  seen = [];
  act(() => retry());
  for (const each of seen) expect(each).toMatchObject({ value: "new", loading: false, refreshing: true });
  expect(waiting(DECEMBER)).toHaveLength(3);
});

it("shows nothing from the first render of another path, also on the way back", async () => {
  const view = await start();
  await waiting(DECEMBER)[0].answer({ value: "december" });

  seen = [];
  view.rerender(page(NOVEMBER));
  expect(seen[0]).toEqual({ path: NOVEMBER, value: null, error: false, loading: true, refreshing: false });
  expect(seen.every((each) => each.value === null)).toBe(true);

  // December has to be read again: the answer from before is not passed off as a fresh one.
  seen = [];
  view.rerender(page(DECEMBER));
  expect(seen[0]).toEqual({ path: DECEMBER, value: null, error: false, loading: true, refreshing: false });
  await waiting(DECEMBER)[1].answer({ value: "december again" });
  expect(last()).toMatchObject({ value: "december again", loading: false });
});

it("ignores the answers of months that were left", async () => {
  const view = await start();
  view.rerender(page(NOVEMBER));
  seen = [];
  await waiting(DECEMBER)[0].answer({ value: "december" });
  expect(seen.every((each) => each.value === null)).toBe(true);
  await waiting(NOVEMBER)[0].answer({ value: "november" });
  expect(last()).toMatchObject({ path: NOVEMBER, value: "november" });
});

it("ignores an older read of the same path that answers last", async () => {
  const view = await start();
  await waiting(DECEMBER)[0].answer({ value: "first" });
  view.rerender(page(DECEMBER, 1));
  view.rerender(page(DECEMBER, 2));
  await waiting(DECEMBER)[2].answer({ value: "third" });
  await waiting(DECEMBER)[1].answer({ value: "second" });
  expect(last()).toMatchObject({ value: "third", refreshing: false });
});

it("leaves only the error when a read fails, and starts over on retry", async () => {
  const view = await start();
  await waiting(DECEMBER)[0].answer({ value: "old" });
  view.rerender(page(DECEMBER, 1));
  await waiting(DECEMBER)[1].answer({ code: "DATA_UNAVAILABLE" }, 503);
  expect(last()).toEqual({ path: DECEMBER, value: null, error: true, loading: false, refreshing: false });

  seen = [];
  act(() => retry());
  for (const each of seen) expect(each).toEqual({ path: DECEMBER, value: null, error: false, loading: true, refreshing: false });
  await waiting(DECEMBER)[2].answer({ value: "back" });
  expect(last()).toEqual({ path: DECEMBER, value: "back", error: false, loading: false, refreshing: false });
});

it("drops everything when the app hides, and an answer from before never shows", async () => {
  const view = await start();
  await waiting(DECEMBER)[0].answer({ value: "old" });
  view.rerender(page(DECEMBER, 1));
  seen = [];
  await hide(true);
  await waiting(DECEMBER)[1].answer({ value: "late" });
  await hide(false);
  await waiting(SUMMARY)[1].answer({ month: 12 });
  expect(seen.every((each) => each.value === null && !each.refreshing)).toBe(true);
  expect(last()).toMatchObject({ value: null, loading: true });
  await waiting(DECEMBER)[2].answer({ value: "fresh" });
  expect(last()).toMatchObject({ value: "fresh", loading: false });
});

it("drops everything when the sign-in is lost, and shows the next person only their own data", async () => {
  const view = await start();
  await waiting(DECEMBER)[0].answer({ value: "first person" });
  view.rerender(page(DECEMBER, 1));
  seen = [];
  act(() => session.requireAuth());
  expect(session.phase).toBe("auth");
  await waiting(DECEMBER)[1].answer({ value: "first person, late" });
  liff.token = "token-b";
  await act(async () => session.reload());
  await waiting(SUMMARY)[1].answer({ month: 12 });
  expect(seen.every((each) => each.value === null)).toBe(true);
  expect(waiting(DECEMBER)[2].token).toBe("Bearer token-b");
  await waiting(DECEMBER)[2].answer({ value: "second person" });
  expect(last()).toMatchObject({ value: "second person" });
});

it("keeps the summary while it is read again and ignores an overtaken answer", async () => {
  await start();
  expect(session).toMatchObject({ summary: { month: 12 }, summaryRefreshing: false });
  act(() => session.refreshSummary());
  act(() => session.refreshSummary());
  expect(session).toMatchObject({ summary: { month: 12 }, summaryRefreshing: true });
  await waiting(SUMMARY)[2].answer({ month: 12, transaction_count: 2 });
  expect(session).toMatchObject({ summary: { transaction_count: 2 }, summaryRefreshing: false });
  await waiting(SUMMARY)[1].answer({ month: 12, transaction_count: 1 });
  expect(session.summary).toMatchObject({ transaction_count: 2 });

  // As before this phase: a failed refresh keeps the totals and notes the error.
  act(() => session.refreshSummary());
  await waiting(SUMMARY)[3].answer({ code: "DATA_UNAVAILABLE" }, 503);
  expect(session).toMatchObject({ summary: { transaction_count: 2 }, summaryError: { status: 503 }, summaryRefreshing: false });

  act(() => session.refreshSummary());
  await hide(true);
  await waiting(SUMMARY)[4].answer({ month: 12, transaction_count: 9 });
  expect(session).toMatchObject({ phase: "hidden", summary: null, summaryRefreshing: false });
});
