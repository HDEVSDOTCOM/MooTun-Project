import { previewMode, previewScenario } from "./dev/mode";
import { previewFailRead, previewWait, previewWriteLost, previewWriteOk } from "./dev/switches";

export type ErrorCode =
  | "UNAUTHORIZED"
  | "AUTH_UNAVAILABLE"
  | "DATA_UNAVAILABLE"
  | "WEBAPP_UNAVAILABLE"
  | "INVALID_REQUEST"
  | "NOT_FOUND"
  | "INVALID_FIELD"
  | "CONFLICT";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: ErrorCode,
    readonly field?: string,
    readonly detail?: string,
  ) {
    super(code);
  }
}

export interface Summary {
  year_ce: number;
  year_be: number;
  month: number;
  income_baht: string;
  expense_baht: string;
  balance_baht: string;
  transaction_count: number;
  as_of: string;
  // Present until the user has been told once that their linked Google Sheet stopped.
  sheet_stopped?: boolean;
}

export type TransactionType = "income" | "expense" | "transfer";

export interface TransactionItem {
  id: number;
  transaction_type: TransactionType;
  amount_baht: string;
  category: string;
  description: string | null;
  occurred_on: string;
  occurred_time: string | null;
  created_at: string;
  account_id?: number | null;
  to_account_id?: number | null;
}

export interface RecentTransactions {
  items: TransactionItem[];
  as_of: string;
}

export interface MonthTransactions {
  year_ce: number;
  year_be: number;
  month: number;
  type: TransactionType | null;
  limit: number;
  truncated: boolean;
  items: TransactionItem[];
  as_of: string;
}

export interface SavingsGoal {
  title: string;
  target_baht: string;
  saved_baht: string;
  remaining_baht: string;
  progress_percent: string;
  deadline: string | null;
}

export interface Savings {
  goal: SavingsGoal | null;
  as_of: string;
}

export interface MonthlySeries {
  months: number;
  items: {
    year_ce: number;
    year_be: number;
    month: number;
    income_baht: string;
    expense_baht: string;
    income_satang: number;
    expense_satang: number;
  }[];
  as_of: string;
}

export interface DailyTotal {
  date: string;
  income_baht: string;
  expense_baht: string;
  // For charts and calendar shading only; display the decimal strings above.
  income_satang: number;
  expense_satang: number;
}

export interface DailyAnalytics {
  currency: "THB";
  timezone: "Asia/Bangkok";
  month: string;
  previous_month: string;
  today: string;
  days: DailyTotal[];
  previous_days: DailyTotal[];
  comparison: {
    as_of_day: number;
    current_expense_baht: string;
    previous_expense_baht: string;
    difference_baht: string;
    direction: "more" | "less" | "same";
  };
  as_of: string;
}

export type ChecklistKey = "first_transaction" | "savings_goal" | "three_day_streak";

export interface Insights {
  greeting: string;
  advice: string[];
  streak: { days: number; last_recorded_on: string | null };
  checklist: {
    items: { key: ChecklistKey; done: boolean }[];
    done_count: number;
    total: 3;
    complete: boolean;
  };
  as_of: string;
}

export const INSIGHTS_PATH = "/api/me/insights";

export function dailyPath(month?: string): string {
  const path = "/api/me/analytics/daily";
  return month === undefined ? path : `${path}?${new URLSearchParams({ month })}`;
}

export function fetchDaily(token: string, signal: AbortSignal, month?: string): Promise<DailyAnalytics> {
  return getMe<DailyAnalytics>(dailyPath(month), token, signal);
}

export function fetchInsights(token: string, signal: AbortSignal): Promise<Insights> {
  return getMe<Insights>(INSIGHTS_PATH, token, signal);
}

export interface CategoryTotals {
  type: "income" | "expense";
  total_baht: string;
  total_satang: number;
  items: {
    category: string;
    amount_baht: string;
    amount_satang: number;
    transaction_count: number;
    share_percent: string;
  }[];
  as_of: string;
}

const KNOWN: ReadonlySet<string> = new Set([
  "UNAUTHORIZED", "AUTH_UNAVAILABLE", "DATA_UNAVAILABLE", "WEBAPP_UNAVAILABLE", "INVALID_REQUEST",
  "NOT_FOUND", "INVALID_FIELD", "CONFLICT",
]);

export interface CategoryItem {
  id: number | null;
  name: string;
  transaction_type: "income" | "expense";
  icon: string;
  hue: string;
  keywords: string[];
  is_default: boolean;
  // A default the user hid on the start page: pickers leave it out, nothing else changes.
  hidden?: boolean;
}

// expense/income list names (defaults first, then the user's own); items carry the style.
export interface Categories {
  expense: string[];
  income: string[];
  items?: CategoryItem[];
}

export interface EditBody {
  transaction_type: TransactionType;
  amount_baht: string;
  category: string;
  description: string | null;
  occurred_on: string;
  occurred_time: string | null;
  account_id?: number | null;
  to_account_id?: number | null;
}

export interface AddTransactionBody extends EditBody {
  request_id: string;
}

export interface SavingsGoalBody {
  title: string;
  target_baht: string;
  deadline: string | null;
}

export interface SavingsProgressBody {
  request_id: string;
  amount_baht: string;
  // Earlier tries of this entry whose answer never came, newest first: only this amount counts.
  replaces?: string[];
}

export interface FeedbackBody {
  request_id: string;
  rating: number;
  comment: string | null;
}

export interface EmptyBody {}

export interface ExportResponse {
  url: string;
}

export interface ClearKeywordsResponse {
  cleared: number;
}

export interface DeleteAllStartResponse {
  action_id: string;
  version: number;
  transaction_count: number;
  expires_at: string;
  // Present when a Google Sheet is linked: its rows stay after the delete.
  sheet_linked?: boolean;
}

export interface DeleteAllActionBody {
  action_id: string;
  version: number;
}

// GET /api/me/onboarding: the start page (/app/start).
export type OnboardingSource =
  | "friend" | "school" | "tiktok" | "instagram" | "facebook" | "youtube" | "line_search" | "other";

export interface Onboarding {
  completed: boolean;
  source: OnboardingSource | null;
  ai_available: boolean;
}

export interface OnboardingCompleteBody {
  request_id: string;
  source: OnboardingSource | null;
}

// Replaces the whole set of hidden default categories.
export interface CategoryVisibilityBody {
  expense_hidden: string[];
  income_hidden: string[];
}

export interface AiConsent {
  enabled: boolean;
  provider?: string;
  notice?: string;
  consented: boolean | null;
  decided_at: string | null;
}

// PATCH /api/me/categories/{id}: transaction_type never changes.
export interface CategoryUpdateBody {
  name: string;
  icon: string;
  hue: string;
  keywords: string[];
}

export interface CategoryCreateBody extends CategoryUpdateBody {
  request_id: string;
  transaction_type: "income" | "expense";
}

export interface CategoryDeleteResponse {
  moved: number;
  moved_to: string;
}

export type AccountKind = "cash" | "savings" | "debt" | "other";

export interface AccountBody {
  name: string;
  kind: AccountKind;
  icon: string;
  hue: string;
  opening_balance_baht: string;
  archived?: boolean;
}

export interface AccountItem extends AccountBody {
  id: number | null;
  balance_baht: string;
  is_main: boolean;
  archived: boolean;
  sort: number;
}

export interface Accounts {
  items: AccountItem[];
}

export interface SheetLink {
  status: "pending" | "active" | "error";
  sheet_url: string;
  nickname: string | null;
  linked_at: string | null;
  error: string | null;
  // Changes saved but not in the sheet yet.
  queued: number;
  // Only while pending: the code to type into A1 of the verify tab.
  challenge: { tab: string; code: string; expires_at: string; tries_left: number } | null;
}

// enabled: false when the server has no Google service account.
export interface SheetState {
  enabled: boolean;
  service_account_email?: string;
  link?: SheetLink | null;
}

export interface SheetExport {
  tab: string;
  rows: number;
}

export type WriteBody =
  | { request_id: string; sheet_url: string }
  | { request_id: string }
  | { nickname: string | null }
  | { consented: boolean }
  | { confirm: true }
  | CategoryVisibilityBody
  | OnboardingCompleteBody
  | CategoryCreateBody
  | CategoryUpdateBody
  | AccountBody
  | (AccountBody & { request_id: string })
  | EditBody
  | AddTransactionBody
  | SavingsGoalBody
  | SavingsProgressBody
  | FeedbackBody
  | EmptyBody
  | DeleteAllActionBody;

export type WriteMethod = "POST" | "PUT" | "PATCH" | "DELETE";

// 32 lowercase hex chars from Web Crypto for idempotent POST retries.
export function createRequestId(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  let hex = "";
  for (let i = 0; i < bytes.length; i += 1) {
    hex += bytes[i].toString(16).padStart(2, "0");
  }
  return hex;
}

async function readBody(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    return null;
  }
}

function toError(response: Response, body: unknown): ApiError {
  const { code, field, message } = (body ?? {}) as { code?: unknown; field?: unknown; message?: unknown };
  const known = typeof code === "string" && KNOWN.has(code) ? (code as ErrorCode) : null;
  const detail = typeof message === "string" && message.trim() ? message : undefined;
  return new ApiError(
    response.status,
    known ?? (response.status === 401 ? "UNAUTHORIZED" : "DATA_UNAVAILABLE"),
    typeof field === "string" ? field : undefined,
    detail,
  );
}

// Every financial read carries the LINE ID token; no cookies, no HTTP cache.
export async function getMe<T>(path: string, token: string, signal: AbortSignal): Promise<T> {
  if (import.meta.env.DEV && previewMode) {
    const { previewRead } = await import("./dev/fixtures");
    await previewWait(signal);
    if (previewFailRead) throw new ApiError(503, "DATA_UNAVAILABLE");
    return previewRead(path, previewScenario) as T;
  }
  const response = await fetch(path, {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
    credentials: "omit",
    signal,
  });
  const body = await readBody(response);
  if (!response.ok) throw toError(response, body);
  if (body === null) throw new ApiError(response.status, "DATA_UNAVAILABLE");
  return body as T;
}

// Bearer-only JSON writes matching getMe transport guarantees; 204 resolves to null.
export async function sendMe<T = TransactionItem>(
  method: WriteMethod,
  path: string,
  token: string,
  body?: WriteBody,
): Promise<T | null> {
  if (import.meta.env.DEV && previewMode) {
    if (previewWriteLost) {
      await previewWait();
      throw new TypeError("Failed to fetch");
    }
    if (previewWriteOk) {
      const { previewWrite } = await import("./dev/fixtures");
      const write = previewWrite(method, path, body, previewScenario);
      if (write) {
        await previewWait();
        return write() as T | null;
      }
    }
    throw new ApiError(409, "CONFLICT", undefined, "โหมดตัวอย่างไม่บันทึกข้อมูล");
  }
  const hasBody = body !== undefined;
  const response = await fetch(path, {
    method,
    headers: hasBody
      ? { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }
      : { Authorization: `Bearer ${token}` },
    ...(hasBody ? { body: JSON.stringify(body) } : {}),
    cache: "no-store",
    credentials: "omit",
  });
  if (response.status === 204) return null;
  const parsed = await readBody(response);
  if (!response.ok) throw toError(response, parsed);
  if (parsed === null) throw new ApiError(response.status, "DATA_UNAVAILABLE");
  return parsed as T;
}
