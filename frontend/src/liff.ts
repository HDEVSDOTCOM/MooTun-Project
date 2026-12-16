import liff from "@line/liff";
import { AI_PROPOSAL_SEARCH } from "./ai_proposal_query";
import { previewTripFund } from "./dev/switches";

let initialization: Promise<void> | null = null;
let initialized = false;
let tripFundLiffId: string | null = null;

// Only openid is required. Scopes are configured in the LINE console, never by the browser.
export function initLiff(): Promise<void> {
  if (!initialization) {
    initialization = (async () => {
      const response = await fetch("/app/config.json", { cache: "no-store", credentials: "omit" });
      if (!response.ok) throw new Error("WEBAPP_UNAVAILABLE");
      const config = (await response.json()) as { liff_id: string; tripfund_liff_id?: string };
      tripFundLiffId = config.tripfund_liff_id ?? null;
      // Leave SDK query parameters intact until initialization completes.
      await liff.init({ liffId: config.liff_id, withLoginOnExternalBrowser: false });
      initialized = true;
    })().catch((error: unknown) => {
      initialization = null;
      throw error;
    });
  }
  return initialization;
}

export function isInitialized(): boolean {
  return initialized;
}

// TripFund, the group trip app on the same LINE bot. Null until config.json has loaded,
// and when the server has no TripFund linked.
export function tripFundUrl(): string | null {
  if (import.meta.env.DEV && previewTripFund) return "https://liff.line.me/preview";
  return tripFundLiffId ? `https://liff.line.me/${encodeURIComponent(tripFundLiffId)}` : null;
}

// Back to the chat after an edit opened from a card. Outside LINE this is a no-op.
export function closeWindow(): void {
  if (initialized) liff.closeWindow();
}

// Posts a text into the chat as the user, so the bot can answer with a fresh card.
// Needs the chat_message.write scope and a LIFF opened from a chat; otherwise it does nothing.
export async function sendToChat(text: string): Promise<void> {
  if (!initialized || !liff.isInClient()) return;
  try {
    await liff.sendMessages([{ type: "text", text }]);
  } catch {
    // Missing scope or not opened from a chat: the edit is already saved, so stay quiet.
  }
}

// True only when the Mini App runs inside LINE and was opened from a chat, which is
// where liff.sendMessages can post as the user. Never inspects or logs chat content.
const CHAT_CONTEXTS = new Set(["utou", "room", "group"]);

export function canSendToChat(): boolean {
  if (!initialized) return false;
  try {
    if (!liff.isInClient()) return false;
    const context = liff.getContext();
    return context !== null && CHAT_CONTEXTS.has(context.type);
  } catch {
    return false;
  }
}

// Like sendToChat, but reports whether LINE accepted the message so the caller can tell
// the user. Returns false outside a chat context or when the SDK refuses (e.g. scope).
export async function sendChatMessage(text: string): Promise<boolean> {
  if (!canSendToChat()) return false;
  try {
    await liff.sendMessages([{ type: "text", text }]);
    return true;
  } catch {
    return false;
  }
}

// Opens a validated HTTPS URL outside the LIFF WebView when in LINE, or navigates in a browser.
export function openExternalUrl(rawUrl: string): boolean {
  let parsed: URL;
  try {
    parsed = new URL(rawUrl);
  } catch {
    return false;
  }
  if (parsed.protocol !== "https:") return false;
  if (initialized && liff.isInClient()) {
    liff.openWindow({ url: parsed.href, external: true });
  } else {
    window.location.assign(parsed.href);
  }
  return true;
}

export function idToken(): string | null {
  return liff.getIDToken();
}

// Login comes back to the same tab, and to an edit opened from a chat card. Anything
// else falls back to the app root; the path is rebuilt from an allowlist, never echoed.
const RETURN_TAB = /^\/app\/(?:summary|analysis|transactions|savings|settings|start)?$/;
const RETURN_EDIT = /^\?edit=[0-9]{1,9}$/;

function returnPath(): string {
  const { pathname, search } = window.location;
  if (!RETURN_TAB.test(pathname)) return "/app/";
  return pathname === "/app/transactions" && (RETURN_EDIT.test(search) || AI_PROPOSAL_SEARCH.test(search))
    ? pathname + search : pathname;
}

// Explicit recovery only, never an automatic login loop. Same-origin return path.
export function login(): void {
  if (liff.isLoggedIn()) liff.logout();
  liff.login({ redirectUri: new URL(returnPath(), window.location.origin).href });
}
