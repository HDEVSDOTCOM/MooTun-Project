import { previewMode } from "./dev/mode";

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
}

export interface TransactionItem {
  id: number;
  transaction_type: "income" | "expense";
  amount_baht: string;
  category: string;
  description: string | null;
  occurred_on: string;
  created_at: string;
}

export interface RecentTransactions {
  items: TransactionItem[];
  as_of: string;
}

export interface MonthTransactions {
  year_ce: number;
  year_be: number;
  month: number;
  type: "income" | "expense" | null;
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

export interface Categories {
  expense: string[];
  income: string[];
}

export interface EditBody {
  transaction_type: "income" | "expense";
  amount_baht: string;
  category: string;
  description: string | null;
  occurred_on: string;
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

export interface DeleteAllStartResponse {
  action_id: string;
  version: number;
  transaction_count: number;
  expires_at: string;
}

export interface DeleteAllActionBody {
  action_id: string;
  version: number;
}

export type WriteBody =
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
    signal.throwIfAborted();
    return previewRead(path) as T;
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
