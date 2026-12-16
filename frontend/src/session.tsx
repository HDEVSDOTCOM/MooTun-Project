import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { ApiError, dailyPath, getMe, INSIGHTS_PATH, type DailyAnalytics, type Insights, type Summary } from "./api";
import { useDataVersion } from "./data_version";
import { previewMode } from "./dev/mode";
import { previewScreen } from "./dev/switches";
import { idToken, initLiff, isInitialized, login as liffLogin } from "./liff";

export type Phase = "connecting" | "ready" | "auth" | "error" | "hidden";

export interface SessionState {
  phase: Phase;
  message: string;
  // Short failure code shown under the message, so a failure inside LINE can be reported.
  detail: string;
  canLogin: boolean;
  token: string | null;
  summary: Summary | null;
  summaryError: ApiError | null;
  // The summary on screen is being read again.
  summaryRefreshing: boolean;
  // Aborted whenever the page hides, reloads, or authentication is lost.
  signal: AbortSignal | null;
}

interface Session extends SessionState {
  reload: () => void;
  refreshSummary: () => void;
  login: () => void;
  requireAuth: () => void;
}

const MESSAGES = {
  connecting: "กำลังเชื่อมต่อ LINE…",
  auth: "ต้องยืนยันตัวตน LINE อีกครั้ง หากยกเลิกการอนุญาต สามารถเข้าสู่ระบบใหม่ได้",
  authUnavailable: "การยืนยัน LINE ไม่พร้อมใช้งานชั่วคราว กรุณาลองอีกครั้ง",
  webUnavailable: "หน้าเว็บไม่พร้อมใช้งานชั่วคราว ยังสามารถใช้งานผ่านแชตได้",
  connectFailed: "เชื่อมต่อ LINE ไม่สำเร็จ หากยกเลิกการอนุญาต สามารถลองอีกครั้งได้",
  hidden: "กลับมาที่หน้านี้เพื่อโหลดข้อมูลใหม่",
  loginFailed: "เข้าสู่ระบบ LINE ไม่สำเร็จ กรุณาลองอีกครั้ง",
};

// Origins the page's CSP refused, kept for the failure code. Never full URLs.
const blockedOrigins = new Set<string>();
if (typeof document !== "undefined") {
  document.addEventListener("securitypolicyviolation", (event) => {
    try {
      blockedOrigins.add(new URL(event.blockedURI).origin);
    } catch {
      blockedOrigins.add(event.blockedURI.slice(0, 40));
    }
  });
}

// "INIT_FAILED: …" from a LiffError (code + start of its message), plus any CSP-blocked
// origins and whether the page runs in LINE. Holds no token or user data.
export function failureDetail(error: unknown, blocked: Iterable<string> = blockedOrigins, userAgent = navigator.userAgent): string {
  const parts: string[] = [];
  if (error && typeof error === "object") {
    const { code, message } = error as { code?: unknown; message?: unknown };
    const text = typeof message === "string" ? message.replace(/\s+/g, " ").slice(0, 80) : "";
    const head = typeof code === "string" && code ? code : error instanceof Error ? error.name : "";
    if (head || text) parts.push([head, text].filter(Boolean).join(": "));
  } else if (typeof error === "string") {
    parts.push(error.slice(0, 80));
  }
  const origins = [...blocked];
  if (origins.length) parts.push(`CSP ${origins.join(" ")}`);
  parts.push(/\bLine\//.test(userAgent) ? "in LINE" : "browser");
  return parts.join(" · ");
}

const EMPTY = { token: null, summary: null, summaryError: null, summaryRefreshing: false, signal: null } as const;

const SessionContext = createContext<Session | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<SessionState>({
    ...EMPTY, phase: "connecting", message: MESSAGES.connecting, canLogin: false, detail: "",
  });
  const controller = useRef<AbortController | null>(null);
  // Counts the summary refreshes, so an answer that a newer one has overtaken is ignored.
  const summaryTurn = useRef(0);

  // Drop every rendered financial value and cancel in-flight reads.
  const invalidate = useCallback((phase: Phase, message: string, canLogin = false, detail = "") => {
    controller.current?.abort();
    controller.current = null;
    setState({ ...EMPTY, phase, message, canLogin, detail });
  }, []);

  const requireAuth = useCallback(() => invalidate("auth", MESSAGES.auth, true), [invalidate]);

  const load = useCallback(async () => {
    invalidate("connecting", MESSAGES.connecting);
    const active = new AbortController();
    controller.current = active;
    const isCurrent = () => controller.current === active && !active.signal.aborted;
    try {
      const preview = import.meta.env.DEV && previewMode;
      if (import.meta.env.DEV && previewScreen) {
        // Development only: hold a screen that otherwise needs LINE to fail.
        if (previewScreen === "auth") requireAuth();
        else if (previewScreen === "hidden") invalidate("hidden", MESSAGES.hidden);
        else if (previewScreen === "down") invalidate("error", MESSAGES.webUnavailable, false, "Error: WEBAPP_UNAVAILABLE · in LINE");
        else if (previewScreen === "error") {
          invalidate("error", MESSAGES.connectFailed, true,
            "INIT_FAILED: Failed to init LIFF, the channel of this LIFF ID was not found or is · CSP https://liffsdk.line-scdn.net · in LINE");
        }
        return;
      }
      if (!preview) await initLiff();
      if (!isCurrent()) return;
      const token = preview ? "mootun-local-fixture" : idToken();
      if (!token) {
        requireAuth();
        return;
      }
      // Summary is the identity bootstrap. No other financial read precedes it.
      let summary: Summary | null = null;
      let summaryError: ApiError | null = null;
      try {
        summary = await getMe<Summary>("/api/me/summary", token, active.signal);
      } catch (error) {
        if (!isCurrent()) return;
        if (!(error instanceof ApiError)) throw error;
        if (error.status === 401) {
          requireAuth();
          return;
        }
        if (error.code !== "DATA_UNAVAILABLE") {
          invalidate("error", MESSAGES.authUnavailable);
          return;
        }
        summaryError = error;
      }
      if (!isCurrent()) return;
      setState({ ...EMPTY, phase: "ready", message: "", canLogin: false, detail: "", token, summary, summaryError, signal: active.signal });
    } catch (error) {
      if (!isCurrent()) return;
      const message = error instanceof Error && error.message === "WEBAPP_UNAVAILABLE"
        ? MESSAGES.webUnavailable
        : MESSAGES.connectFailed;
      invalidate("error", message, isInitialized(), failureDetail(error));
    }
  }, [invalidate, requireAuth]);

  const refreshSummary = useCallback(() => {
    const active = controller.current;
    if (!active || active.signal.aborted) return;
    const token = state.token;
    if (!token) return;
    const turn = (summaryTurn.current += 1);
    const isCurrent = () => controller.current === active && !active.signal.aborted && summaryTurn.current === turn;
    const update = (change: Partial<SessionState>) =>
      setState((current) => (current.phase === "ready" ? { ...current, ...change } : current));
    update({ summaryRefreshing: true });
    getMe<Summary>("/api/me/summary", token, active.signal).then(
      (summary) => {
        if (isCurrent()) update({ summary, summaryError: null, summaryRefreshing: false });
      },
      (error: unknown) => {
        if (!isCurrent()) return;
        if (error instanceof ApiError && error.status === 401) {
          requireAuth();
          return;
        }
        const summaryError = error instanceof ApiError ? error : new ApiError(0, "DATA_UNAVAILABLE");
        update({ summaryError, summaryRefreshing: false });
      },
    );
  }, [state.token, requireAuth]);

  const login = useCallback(() => {
    invalidate("auth", MESSAGES.auth, true);
    try {
      liffLogin();
    } catch {
      setState((current) => ({ ...current, message: MESSAGES.loginFailed }));
    }
  }, [invalidate]);

  useEffect(() => {
    void load();
    const hide = () => invalidate("hidden", MESSAGES.hidden);
    const show = () => {
      if (!document.hidden) void load();
    };
    const visibility = () => (document.hidden ? hide() : void load());
    window.addEventListener("pagehide", hide);
    window.addEventListener("pageshow", show);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      window.removeEventListener("pagehide", hide);
      window.removeEventListener("pageshow", show);
      document.removeEventListener("visibilitychange", visibility);
      controller.current?.abort();
    };
  }, [load, invalidate]);

  return (
    <SessionContext.Provider value={{ ...state, reload: () => void load(), refreshSummary, login, requireAuth }}>
      {children}
    </SessionContext.Provider>
  );
}

export function useSession(): Session {
  const session = useContext(SessionContext);
  if (!session) throw new Error("useSession outside SessionProvider");
  return session;
}

export interface Resource<T> {
  data: T | null;
  error: ApiError | null;
  // Being read with nothing to show yet. Never true beside data.
  loading: boolean;
  // The data on screen is being read again, after a write or a retry.
  refreshing: boolean;
  retry: () => void;
}

interface Answer<T> {
  // What was read, and in whose session.
  path: string;
  token: string;
  signal: AbortSignal;
  // Which read of it this answers.
  version: number;
  attempt: number;
  data: T | null;
  error: ApiError | null;
}

/**
 * One financial read, cancelled on unmount and whenever the session invalidates. Pass a version
 * for reads that should run again after a write.
 *
 * Reading the same path again keeps the last data and sets `refreshing`. Another path, session or
 * token shows nothing from its very first render, so a value is never seen under a label it was
 * not read for. A failed read leaves only the error.
 */
export function useMe<T>(path: string | null, version = 0): Resource<T> {
  const { phase, token, signal, requireAuth } = useSession();
  const [attempt, setAttempt] = useState(0);
  const [answer, setAnswer] = useState<Answer<T> | null>(null);
  const retry = useCallback(() => setAttempt((value) => value + 1), []);

  // Worked out while rendering on purpose: an effect would leave one frame with the old value.
  const own = answer?.path === path && answer.token === token && answer.signal === signal ? answer : null;
  const settled = own !== null && own.version === version && own.attempt === attempt;
  const data = own?.data ?? null;

  useEffect(() => {
    // Forget an answer that no longer applies, so going back to it reads it as new.
    setAnswer((last) => (last?.path === path && last.token === token && last.signal === signal ? last : null));
    if (phase !== "ready" || !token || !signal || !path) return;
    const local = new AbortController();
    const abort = () => local.abort();
    const settle = (result: Pick<Answer<T>, "data" | "error">) =>
      setAnswer({ path, token, signal, version, attempt, ...result });
    signal.addEventListener("abort", abort);
    getMe<T>(path, token, local.signal).then(
      (data) => {
        if (!local.signal.aborted) settle({ data, error: null });
      },
      (error: unknown) => {
        if (local.signal.aborted) return;
        if (error instanceof ApiError && error.status === 401) {
          requireAuth();
          return;
        }
        settle({ data: null, error: error instanceof ApiError ? error : new ApiError(0, "DATA_UNAVAILABLE") });
      },
    );
    return () => {
      signal.removeEventListener("abort", abort);
      local.abort();
    };
  }, [phase, token, signal, path, requireAuth, attempt, version]);

  return {
    data,
    error: settled ? own.error : null,
    loading: path !== null && !settled && data === null,
    refreshing: !settled && data !== null,
    retry,
  };
}

// Omit month to use the server's current Bangkok month; null reads nothing.
export function useDaily(month?: string | null): Resource<DailyAnalytics> {
  return useMe<DailyAnalytics>(month === null ? null : dailyPath(month), useDataVersion());
}

export function useInsights(): Resource<Insights> {
  return useMe<Insights>(INSIGHTS_PATH, useDataVersion());
}
