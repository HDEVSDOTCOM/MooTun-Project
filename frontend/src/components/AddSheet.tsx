import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { normalizeAmount } from "../amount";
import { transferAccountError, useAccountChoices } from "../accounts";
import {
  ApiError,
  createRequestId,
  sendMe,
  type AddTransactionBody,
  type Categories,
  type TransactionItem,
} from "../api";
import { useCategories } from "../categories";
import { buildCategoryLookup, visibleCategories } from "../category_lookup";
import { useSession } from "../session";
import {
  bangkokToday,
  BottomSheetDialog,
  CONFLICT_HINT,
  EARLIEST_TRANSACTION_DATE,
  errorAfter,
  FALLBACK_FIELD_HINT,
  fieldProps,
  isTransactionTime,
  MAX_TRANSACTION_DESCRIPTION,
  sameValues,
  SAVED_HOLD_MS,
  SheetDone,
  TransactionFormFields,
  useShowRefusal,
  validateTime,
  type FieldError,
  type Kind,
  type SheetValues,
} from "./TransactionSheetFields";
import { btnPrimary, InlineError, Skeleton } from "./ui";

const PATH = "/api/me/transactions";
const ANSWER_LOST = "ยังไม่ทราบผลการบันทึก กรุณากดบันทึกอีกครั้ง ระบบจะไม่บันทึกรายการซ้ำ";

type Payload = Omit<AddTransactionBody, "request_id">;

// Fields arrive from a network response and are not trusted until checked against the form rules.
export type AddPrefill = Partial<Record<keyof Payload, unknown>>;

// A save the server may have carried out, whether or not its answer arrived.
interface Sent {
  id: string;
  payload: Payload;
  // Known once the server has confirmed it.
  row: TransactionItem | null;
  // An edit of that row was sent too, so it may no longer hold `payload`.
  edited: boolean;
}

const samePayload = (a: Payload, b: Payload) => JSON.stringify(a) === JSON.stringify(b);
const status = (error: unknown) => (error instanceof ApiError ? error.status : 0);
// The row is gone, as opposed to an account the row names (that answer carries a field).
const rowGone = (error: unknown) => error instanceof ApiError && error.status === 404 && !error.field;

async function write(method: "POST" | "PATCH", path: string, token: string,
  body: AddTransactionBody | Payload): Promise<TransactionItem> {
  const row = await sendMe<TransactionItem>(method, path, token, body);
  if (!row) throw new ApiError(500, "DATA_UNAVAILABLE");
  return row;
}

interface Props {
  initialType?: Kind;
  prefill?: AddPrefill;
  // False while the app is hidden or reconnecting: nothing is drawn, what was typed waits here.
  shown?: boolean;
  onClose: () => void;
  // Also called with what is known (null: perhaps nothing) when a save of unknown outcome is let go.
  onSaved: (item: TransactionItem | null) => void;
}

/**
 * Hiding the app takes every page off the screen (session.tsx), but this component stays mounted
 * above them, so the draft lives in its state: in memory only, and gone as soon as it unmounts.
 */
export function AddSheet({ initialType = "expense", prefill, shown = true, onClose, onSaved }: Props) {
  const { token, requireAuth } = useSession();
  const categories = useCategories();
  // What the sheet opened with, a proposal's values included, and what it holds now.
  const [start, setStart] = useState<SheetValues | null>(null);
  const [values, setValues] = useState<SheetValues | null>(null);
  const [sending, setSending] = useState(false);
  const [fieldError, setFieldError] = useState<FieldError | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [saved, setSaved] = useState<TransactionItem | null>(null);
  const sent = useRef<Sent | null>(null);
  // The save being waited for. Hiding the app lets go of it: its answer may never come.
  const turn = useRef<object | null>(null);
  const mounted = useRef(false);
  const latest = useRef(values);
  latest.current = values;

  if (!start && categories.data) {
    const opening = startingValues(categories.data, initialType, prefill);
    setStart(opening);
    setValues(opening);
  }

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);

  useEffect(() => {
    if (shown || saved || !turn.current) return;
    turn.current = null;
    setSending(false);
    setErrorMessage(ANSWER_LOST);
  }, [shown, saved]);

  const finish = useRef(() => {});
  finish.current = () => {
    onSaved(saved);
    onClose();
  };
  useEffect(() => {
    if (!saved) return;
    // Saved while the app was hidden: there is nothing to come back to.
    if (!shown) {
      finish.current();
      return;
    }
    const timer = window.setTimeout(() => finish.current(), SAVED_HOLD_MS);
    return () => window.clearTimeout(timer);
  }, [saved, shown]);

  const close = () => {
    if (turn.current) return;
    // The last save may have gone through after all; the lists will tell.
    if (sent.current) onSaved(sent.current.row);
    onClose();
  };

  /**
   * One entry makes one row. A save of unknown outcome is settled with its own request_id before
   * anything else is sent; if it did go through, newer values edit that row.
   * Null when the app was hidden between two steps: the rest waits for the next tap.
   */
  const store = async (payload: Payload, auth: string, live: () => boolean): Promise<TransactionItem | null> => {
    // An attempt that is no longer waited for may not drop a pair a newer tap is sending again.
    const forget = (pair: Sent) => {
      if (live() && sent.current === pair) sent.current = null;
    };
    const pair = sent.current;
    if (pair) {
      const same = !pair.edited && samePayload(pair.payload, payload);
      if (!pair.row) {
        try {
          pair.row = await write("POST", PATH, auth, { request_id: pair.id, ...pair.payload });
        } catch (error) {
          // Only these say that the first try saved nothing, or that its row was deleted since.
          if (status(error) !== 404 && status(error) !== 422) throw error;
          forget(pair);
          if (same && !rowGone(error)) throw error;
        }
      }
      if (pair.row && same) return pair.row;
      if (!live()) return null;
      if (pair.row) {
        pair.edited = true;
        try {
          // An edit without account_id would keep the account of the first try.
          return await write("PATCH", `${PATH}/${pair.row.id}`, auth, { ...payload, account_id: payload.account_id ?? null });
        } catch (error) {
          if (!rowGone(error)) throw error;
          forget(pair);
          if (!live()) return null;
        }
      }
    }
    const fresh: Sent = { id: createRequestId(), payload, row: null, edited: false };
    sent.current = fresh;
    try {
      fresh.row = await write("POST", PATH, auth, { request_id: fresh.id, ...payload });
      return fresh.row;
    } catch (error) {
      // Refused outright, so there is nothing to settle later.
      if ([404, 409, 422].includes(status(error))) forget(fresh);
      throw error;
    }
  };

  const save = async (payload: Payload, reloadAccounts: () => void) => {
    if (!token || turn.current) return;
    const mine = {};
    const typed = latest.current;
    const live = () => turn.current === mine;
    turn.current = mine;
    setSending(true);
    setFieldError(null);
    setErrorMessage(null);
    try {
      const row = await store(payload, token, live);
      // An answer that outlived its wait still counts if nothing was typed or sent since.
      if (row && (live() || (mounted.current && !turn.current && latest.current === typed))) {
        turn.current = mine;
        setSaved(row);
      } else onSaved(row);
    } catch (error) {
      if (!live()) return;
      turn.current = null;
      setSending(false);
      if (status(error) === 401) requireAuth();
      else if (error instanceof ApiError && error.code === "NOT_FOUND" && error.field) {
        reloadAccounts();
        setFieldError({ field: error.field, message: error.detail ?? "ไม่พบบัญชี" });
      } else if (error instanceof ApiError && error.code === "INVALID_FIELD" && error.field && error.field !== "body") {
        setFieldError({ field: error.field, message: error.detail ?? FALLBACK_FIELD_HINT });
      } else if (error instanceof ApiError && error.code === "CONFLICT") {
        setErrorMessage(error.detail ?? CONFLICT_HINT);
      } else {
        setErrorMessage(sent.current ? ANSWER_LOST : "");
      }
    }
  };

  if (!shown) return null;

  const unsaved = start !== null && values !== null && !sending && !saved && !sameValues(start, values);

  let body: ReactNode;
  if (saved) {
    body = <SheetDone title="บันทึกเรียบร้อยแล้ว" />;
  } else if (categories.error) {
    body = <InlineError onRetry={categories.retry} />;
  } else if (categories.data && values) {
    body = (
      <AddForm
        categories={categories.data}
        values={values}
        sending={sending}
        fieldError={fieldError}
        errorMessage={errorMessage}
        onChange={(change) => {
          setValues({ ...values, ...change });
          setFieldError(errorAfter(fieldError, change));
        }}
        onRefuse={(error) => {
          setErrorMessage(null);
          setFieldError(error);
        }}
        onSave={(payload, reloadAccounts) => void save(payload, reloadAccounts)}
      />
    );
  } else {
    body = (
      <div className="space-y-3" aria-busy="true">
        <Skeleton className="h-11" /><Skeleton className="h-16" /><Skeleton className="h-11" /><Skeleton className="h-11" />
      </div>
    );
  }

  return (
    <BottomSheetDialog title="เพิ่มรายการ" unsaved={unsaved} onClose={close}>
      {body}
    </BottomSheetDialog>
  );
}

function defaultCategory(categories: Categories, kind: Kind): string {
  return kind === "transfer" ? "โอน" : visibleCategories(categories, kind)[0] ?? "";
}

function validPrefillDate(value: unknown, today: string): value is string {
  if (typeof value !== "string" || value.length !== 10 || !/^\d{4}-\d{2}-\d{2}$/.test(value)
      || value < EARLIEST_TRANSACTION_DATE || value > today) return false;
  const date = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

function prefillDescription(value: unknown): string {
  if (typeof value !== "string" || /[\u0000\uD800-\uDFFF]/u.test(value) || /[\r\n]/.test(value)) return "";
  const trimmed = value.trim();
  return trimmed.length <= MAX_TRANSACTION_DESCRIPTION ? trimmed : "";
}

function startingValues(categories: Categories, initialType: Kind, prefill: AddPrefill = {}): SheetValues {
  const { transaction_type: type, amount_baht: amount, category } = prefill;
  const kind = type === "expense" || type === "income" || type === "transfer" ? type : initialType;
  const normalized = normalizeAmount(typeof amount === "string" ? amount : "");
  const today = bangkokToday();
  return {
    kind,
    amount: normalized.ok ? normalized.value : "",
    category: kind !== "transfer" && typeof category === "string" && categories[kind].includes(category)
      ? category : defaultCategory(categories, kind),
    description: prefillDescription(prefill.description),
    date: validPrefillDate(prefill.occurred_on, today) ? prefill.occurred_on : today,
    time: isTransactionTime(prefill.occurred_time) ? prefill.occurred_time : "",
    source: null,
    destination: undefined,
  };
}

interface FormProps {
  categories: Categories;
  values: SheetValues;
  sending: boolean;
  fieldError: FieldError | null;
  errorMessage: string | null;
  onChange: (change: Partial<SheetValues>) => void;
  onRefuse: (error: FieldError) => void;
  onSave: (payload: Payload, reloadAccounts: () => void) => void;
}

function AddForm({ categories, values, sending, fieldError, errorMessage, onChange, onRefuse, onSave }: FormProps) {
  const accounts = useAccountChoices();
  const { kind, amount, category, description, date, time, source, destination } = values;
  const visible = kind === "transfer" ? [] : visibleCategories(categories, kind);
  // An AI proposal can arrive in a category the user hid; keep it selectable.
  const options = kind === "transfer" || visible.includes(category) ? visible : [category, ...visible];
  const lookup = useMemo(() => buildCategoryLookup(categories), [categories]);
  const form = useRef<HTMLFormElement>(null);
  useShowRefusal(form, fieldError);

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const normalized = normalizeAmount(amount);
    if (!normalized.ok) {
      onRefuse({ field: "amount_baht", message: normalized.error });
      return;
    }
    const timeError = validateTime(time, event.currentTarget);
    if (timeError) {
      onRefuse(timeError);
      return;
    }
    const accountError = kind === "transfer" ? transferAccountError(source, destination, accounts.data) : null;
    if (accountError) {
      onRefuse({ field: "to_account_id", message: accountError });
      return;
    }
    onSave({
      transaction_type: kind,
      amount_baht: normalized.value,
      category,
      description: description.trim() || null,
      occurred_on: date,
      occurred_time: time || null,
      ...(source !== null ? { account_id: source } : {}),
      ...(kind === "transfer" ? { to_account_id: destination } : {}),
    }, accounts.retry);
  };

  return (
    <form ref={form} onSubmit={submit} noValidate className="space-y-4">
      {/* Nothing can be typed while a save is on its way: it would be lost when the sheet closes. */}
      <div inert={sending} className="space-y-4">
        <TransactionFormFields
          {...fieldProps(values, onChange)}
          onKindChange={(next) => {
            if (next !== kind) onChange({ kind: next, category: defaultCategory(categories, next) });
          }}
          categories={options}
          lookup={lookup}
          fieldError={fieldError}
          accounts={accounts}
          autoFocusAmount
        />
      </div>

      {errorMessage !== null && <InlineError message={errorMessage || undefined} />}

      <div className="pt-2">
        <button
          type="submit"
          disabled={sending}
          className={`${btnPrimary} min-h-12 w-full`}
        >
          {sending ? "กำลังบันทึก…" : "บันทึก"}
        </button>
      </div>
    </form>
  );
}
