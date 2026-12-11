import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const sdk = vi.hoisted(() => ({ init: vi.fn(async () => {}) }));
vi.mock("@line/liff", () => ({ default: sdk }));
vi.mock("../session", () => ({ useSession: () => ({}), SessionProvider: () => null }));

const NAME = "🧳 หารค่าทริปกลุ่ม (TripFund)";

// liff.ts keeps the loaded config for the life of the page, so each case imports it afresh.
async function renderHeader(config: Record<string, string>) {
  vi.resetModules();
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(config), { status: 200 })));
  const { initLiff } = await import("../liff");
  const { Header } = await import("../App");
  await initLiff();
  render(<Header />);
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("TripFund link in the header", () => {
  it("opens TripFund's LIFF app when the server names one", async () => {
    await renderHeader({ liff_id: "123-abc", tripfund_liff_id: "456-trip" });
    expect(screen.getByRole("link", { name: NAME }).getAttribute("href")).toBe("https://liff.line.me/456-trip");
  });

  it("is absent when TripFund is not linked", async () => {
    await renderHeader({ liff_id: "123-abc" });
    expect(screen.getByRole("heading", { name: "หมูตุ๋น" })).toBeTruthy();
    expect(screen.queryByRole("link")).toBeNull();
  });
});
