import { afterEach, describe, expect, it, vi } from "vitest";

const sdk = vi.hoisted(() => ({
  login: vi.fn(),
  isLoggedIn: () => false,
  isInClient: vi.fn(() => false),
  openWindow: vi.fn(),
  init: vi.fn(async () => {}),
  getContext: vi.fn((): { type: string } | null => ({ type: "utou" })),
  sendMessages: vi.fn(async (_messages: unknown[]) => {}),
}));
vi.mock("@line/liff", () => ({ default: sdk }));

const { canSendToChat, initLiff, login, openExternalUrl, sendChatMessage } = await import("../liff");

function at(path: string) {
  window.history.replaceState(null, "", path);
  login();
  return sdk.login.mock.lastCall?.[0].redirectUri as string;
}

afterEach(() => {
  sdk.login.mockClear();
  sdk.openWindow.mockClear();
  sdk.isInClient.mockReset();
  sdk.isInClient.mockReturnValue(false);
  vi.restoreAllMocks();
});

describe("login return path", () => {
  it("comes back to the tab and the edit that needed it", () => {
    expect(at("/app/transactions?edit=42")).toBe(`${window.location.origin}/app/transactions?edit=42`);
    expect(at("/app/savings")).toBe(`${window.location.origin}/app/savings`);
    expect(at("/app/start")).toBe(`${window.location.origin}/app/start`);
  });

  it("falls back to the app root for anything else", () => {
    expect(at("/app/transactions?edit=42&next=https://evil.example")).toBe(`${window.location.origin}/app/transactions`);
    expect(at("/app/unknown")).toBe(`${window.location.origin}/app/`);
    expect(at("/elsewhere")).toBe(`${window.location.origin}/app/`);
  });
});

describe("openExternalUrl", () => {
  it("rejects non-https and invalid URLs", () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    expect(openExternalUrl("http://example.com/export/tok")).toBe(false);
    expect(openExternalUrl("javascript:alert(1)")).toBe(false);
    expect(openExternalUrl("not a url")).toBe(false);
    expect(sdk.openWindow).not.toHaveBeenCalled();
    expect(assign).not.toHaveBeenCalled();
    vi.unstubAllGlobals();
  });

  it("uses liff.openWindow external:true when initialized inside LINE client", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ liff_id: "123-abc" }), { status: 200 })));
    await initLiff();
    sdk.isInClient.mockReturnValue(true);

    expect(openExternalUrl("https://mootoon.example/export/tok123")).toBe(true);
    expect(sdk.openWindow).toHaveBeenCalledWith({
      url: "https://mootoon.example/export/tok123",
      external: true,
    });
    vi.unstubAllGlobals();
  });

  it("falls back to window.location.assign outside LINE client", () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    sdk.isInClient.mockReturnValue(false);

    expect(openExternalUrl("https://mootoon.example/export/tok456")).toBe(true);
    expect(sdk.openWindow).not.toHaveBeenCalled();
    expect(assign).toHaveBeenCalledWith("https://mootoon.example/export/tok456");
    vi.unstubAllGlobals();
  });
});

describe("sendChatMessage", () => {
  afterEach(() => {
    sdk.getContext.mockReset();
    sdk.getContext.mockReturnValue({ type: "utou" });
    sdk.sendMessages.mockReset();
    sdk.sendMessages.mockResolvedValue(undefined);
  });

  it("refuses outside the LINE client without calling the SDK", async () => {
    sdk.isInClient.mockReturnValue(false);
    expect(canSendToChat()).toBe(false);
    expect(await sendChatMessage("แจ้งปัญหา x")).toBe(false);
    expect(sdk.sendMessages).not.toHaveBeenCalled();
  });

  it("refuses when not opened from a chat", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ liff_id: "123-abc" }), { status: 200 })));
    await initLiff();
    vi.unstubAllGlobals();
    sdk.isInClient.mockReturnValue(true);
    for (const context of [null, { type: "external" }, { type: "none" }]) {
      sdk.getContext.mockReturnValue(context);
      expect(canSendToChat()).toBe(false);
    }
    expect(await sendChatMessage("แจ้งปัญหา x")).toBe(false);
    expect(sdk.sendMessages).not.toHaveBeenCalled();
  });

  it("sends one text message from a chat and reports SDK failures", async () => {
    sdk.isInClient.mockReturnValue(true);
    sdk.getContext.mockReturnValue({ type: "utou" });
    expect(canSendToChat()).toBe(true);
    expect(await sendChatMessage("แจ้งปัญหา แอปค้าง")).toBe(true);
    expect(sdk.sendMessages).toHaveBeenCalledWith([{ type: "text", text: "แจ้งปัญหา แอปค้าง" }]);

    sdk.sendMessages.mockRejectedValueOnce(new Error("scope"));
    expect(await sendChatMessage("แจ้งปัญหา แอปค้าง")).toBe(false);
  });
});
