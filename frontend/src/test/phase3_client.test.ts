// @vitest-environment jsdom
import { cleanup, renderHook, waitFor } from "@testing-library/react";
import { createElement, type ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";
import type { DailyAnalytics, Insights } from "../api";

vi.mock("../liff", () => ({
  initLiff: vi.fn(async () => {}), idToken: () => "test-token",
  isInitialized: () => true, login: vi.fn(),
}));

const dailyUrl = "/api/me/analytics/daily";
const insightsUrl = "/api/me/insights";
const signal = new AbortController().signal;

async function loadApi(query = "") {
  window.history.replaceState({}, "", `/app/analysis${query}`);
  vi.resetModules(); // preview flags are intentionally latched at page load
  return import("../api");
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState({}, "", "/");
});

it("GETs daily analytics with an optional month and keeps parsed decimals and satang distinct", async () => {
  const { fetchDaily } = await loadApi("?scenario=empty");
  const body: DailyAnalytics = {
    currency: "THB", timezone: "Asia/Bangkok", month: "2026-12", previous_month: "2026-11",
    today: "2026-12-13", as_of: "2026-12-13T09:00:00Z",
    days: [{ date: "2026-12-01", income_baht: "0.00", expense_baht: "65.50", income_satang: 0, expense_satang: 6550 }],
    previous_days: [],
    comparison: { as_of_day: 13, current_expense_baht: "65.50", previous_expense_baht: "0.00", difference_baht: "65.50", direction: "more" },
  };
  const fetchMock = vi.fn(async () => Response.json(body));
  vi.stubGlobal("fetch", fetchMock);
  await expect(fetchDaily("line-token", signal, "2026-12")).resolves.toEqual(body);
  await expect(fetchDaily("line-token", signal)).resolves.toEqual(body);
  const options = { headers: { Authorization: "Bearer line-token" }, credentials: "omit", cache: "no-store", signal };
  expect(fetchMock.mock.calls).toEqual([[`${dailyUrl}?month=2026-12`, options], [dailyUrl, options]]);
});

it("encodes the month as one query value and preserves the backend's Thai 422 details", async () => {
  const { ApiError, fetchDaily } = await loadApi();
  const message = "กรุณาระบุเดือนในรูปแบบ YYYY-MM ให้ถูกต้อง";
  const fetchMock = vi.fn(async () => Response.json({ code: "INVALID_FIELD", field: "month", message }, { status: 422 }));
  vi.stubGlobal("fetch", fetchMock);
  const result = fetchDaily("token", signal, "2026-13&type=income");
  await expect(result).rejects.toBeInstanceOf(ApiError);
  await expect(result).rejects.toMatchObject({ status: 422, code: "INVALID_FIELD", field: "month", detail: message });
  expect(fetchMock).toHaveBeenCalledWith(`${dailyUrl}?month=2026-13%26type%3Dincome`, expect.any(Object));
});

it("GETs insights with no query and parses the nested checklist and nullable streak date", async () => {
  const { fetchInsights } = await loadApi();
  const body: Insights = {
    greeting: "สวัสดีตอนบ่ายครับ", advice: [], streak: { days: 0, last_recorded_on: null },
    checklist: { items: [{ key: "first_transaction", done: false }, { key: "savings_goal", done: false },
      { key: "three_day_streak", done: false }], done_count: 0, total: 3, complete: false },
    as_of: "2026-12-13T09:00:00Z",
  };
  const fetchMock = vi.fn(async () => Response.json(body));
  vi.stubGlobal("fetch", fetchMock);
  await expect(fetchInsights("token", signal)).resolves.toEqual(body);
  expect(fetchMock).toHaveBeenCalledWith(insightsUrl, {
    headers: { Authorization: "Bearer token" }, credentials: "omit", cache: "no-store", signal,
  });
});

it.each([
  ["empty", 0, 0, "0.00"], ["new", 1, 1, "65.50"], ["full", 3, 3, "11116.50"],
] as const)("uses the %s preview scenario for both routes without fetch", async (scenario, done, streak, expense) => {
  const { fetchDaily, fetchInsights } = await loadApi(`?preview=1&scenario=${scenario}`);
  const fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  window.history.pushState({}, "", "/app/summary"); // preserve scenario after in-app navigation
  const insights = await fetchInsights("fixture", signal);
  expect(insights.checklist).toMatchObject({ done_count: done, total: 3, complete: done === 3 });
  expect(insights.checklist.items).toEqual([
    { key: "first_transaction", done: done >= 1 },
    { key: "savings_goal", done: done === 3 },
    { key: "three_day_streak", done: done === 3 },
  ]);
  expect(insights.streak).toEqual({ days: streak, last_recorded_on: streak ? "2026-12-13" : null });
  if (scenario === "empty") expect(insights.advice).toEqual([]);
  if (scenario === "full") expect(insights.advice).toHaveLength(2);

  const daily = await fetchDaily("fixture", signal);
  expect(daily).toMatchObject({ month: "2026-12", previous_month: "2026-11", today: "2026-12-13",
    comparison: { as_of_day: 13, current_expense_baht: expense } });
  expect(daily.days).toHaveLength(31);
  expect(daily.days[0].date).toBe("2026-12-01"); // Tuesday
  expect(daily.previous_days).toHaveLength(30);
  const past = await fetchDaily("fixture", signal, "2026-11");
  expect(past.days).toEqual(daily.previous_days);
  expect(past.comparison.as_of_day).toBe(30);
  if (scenario === "empty") expect([...daily.days, ...daily.previous_days].every((day) => day.expense_baht === "0.00" && day.income_baht === "0.00")).toBe(true);
  if (scenario === "full") {
    expect(daily.days[12]).toMatchObject({ date: "2026-12-13", expense_baht: "113.50", expense_satang: 11350 });
    expect(daily.comparison).toMatchObject({ direction: "more", previous_expense_baht: "8424.25", difference_baht: "2692.25" });
  }
  expect(fetchMock).not.toHaveBeenCalled();
});

it("reloads both mounted resources after a save version change and changes only the daily request on month selection", async () => {
  await loadApi();
  const { SessionProvider, useDaily, useInsights } = await import("../session");
  const { DataVersionContext } = await import("../data_version");
  const { previewRead } = await import("../dev/fixtures");
  const requests = vi.fn(async (path: string) => Response.json(previewRead(path)));
  vi.stubGlobal("fetch", requests);
  let version = 0;
  const wrapper = ({ children }: { children: ReactNode }) => createElement(SessionProvider, null,
    createElement(DataVersionContext.Provider, { value: version }, children));
  const { result, rerender } = renderHook(({ month }) => ({ daily: useDaily(month), insights: useInsights() }), {
    initialProps: { month: "2026-12" }, wrapper,
  });
  await waitFor(() => {
    expect(result.current.daily.data?.month).toBe("2026-12");
    expect(result.current.insights.data?.checklist.complete).toBe(true);
  });
  expect(requests.mock.calls.map(([path]) => path)).toEqual(["/api/me/summary", `${dailyUrl}?month=2026-12`, insightsUrl]);
  requests.mockClear();

  version++;
  rerender({ month: "2026-12" });
  await waitFor(() => expect(result.current.daily.loading || result.current.insights.loading).toBe(false));
  expect(requests.mock.calls.map(([path]) => path)).toEqual([`${dailyUrl}?month=2026-12`, insightsUrl]);
  requests.mockClear();

  rerender({ month: "2026-11" });
  await waitFor(() => expect(result.current.daily.data?.month).toBe("2026-11"));
  expect(requests.mock.calls.map(([path]) => path)).toEqual([`${dailyUrl}?month=2026-11`]);
});

it("defaults preview to full, handles leap February and keeps invalid or aborted queries off the network", async () => {
  const { fetchDaily, fetchInsights, getMe } = await loadApi("?preview=1");
  const fetchMock = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  await expect(fetchInsights("fixture", signal)).resolves.toMatchObject({ checklist: { complete: true } });
  const leap = await fetchDaily("fixture", signal, "2024-02");
  expect(leap.days.at(-1)?.date).toBe("2024-02-29");
  await expect(fetchDaily("fixture", signal, "")).rejects.toMatchObject({ status: 422, field: "month" });
  await expect(fetchDaily("fixture", signal, "2026-12\n")).rejects.toMatchObject({ status: 422, field: "month" });
  await expect(getMe(`${dailyUrl}?month=2026-12&month=2026-11`, "fixture", signal)).rejects.toMatchObject({ status: 400 });
  await expect(getMe(`${insightsUrl}?month=2026-12`, "fixture", signal)).rejects.toMatchObject({ status: 400 });
  const controller = new AbortController();
  controller.abort();
  await expect(fetchDaily("fixture", controller.signal)).rejects.toMatchObject({ name: "AbortError" });
  expect(fetchMock).not.toHaveBeenCalled();
});
