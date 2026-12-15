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
  FALLBACK_FIELD_HINT,
  isTransactionTime,
  MAX_TRANSACTION_DESCRIPTION,
  SheetDone,
  TransactionFormFields,
  validateTime,
  type FieldError,
  type Kind,
} from "./TransactionSheetFields";
import { btnPrimary, InlineError, Skeleton } from "./ui";

const DONE_MS = 800;

// Fields arrive from a network response and are not trusted until checked against the form rules.
export type AddPrefill = Partial<Record<keyof Omit<AddTransactionBody, "request_id">, unknown>>;

interface Props {
  initialType?: Kind;
  prefill?: AddPrefill;
  onClose: () => void;
  onSaved: (item: TransactionItem) => void;
}

export function AddSheet({ initialType = "expense", prefill, onClose, onSaved }: Props) {
  const categories = useCategories();
  const busy = useRef(false);

  const close = () => {
    if (busy.current) return;
    onClose();
  };

  let body: ReactNode;
  if (categories.error) {
    body = <InlineError onRetry={categories.retry} />;
  } else if (categories.data) {
    body = (
      <AddForm
        categories={categories.data}
        initialType={initialType}
        prefill={prefill}
        busy={busy}
        onDone={(created) => {
          onSaved(created);
          onClose();
        }}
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
    <BottomSheetDialog title="เพิ่มรายการ" onClose={close}>
      {body}
    </BottomSheetDialog>
  );
}

interface FormProps {
  categories: Categories;
  initialType: Kind;
  prefill?: AddPrefill;
  busy: { current: boolean };
  onDone: (item: TransactionItem) => void;
}

function defaultCategory(categories: Categories, kind: Kind): string {
  return kind === "transfer" ? "โอน" : visibleCategories(categories, kind)[0] ?? "";
}

function payloadSignature(payload: Omit<AddTransactionBody, "request_id">): string {
  return JSON.stringify(payload);
}

function validPrefillDate(value: unknown, today: string): value is string {
  if (typeof value !== "string" || value.length !== 10 || !/^\d{4}-\d{2}-\d{2}$/.test(value)
      || value < EARLIEST_TRANSACTION_DATE || value > today) return false;
  const date = new Date(`${value}T00:00:00Z`);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

function AddForm({ categories, initialType, prefill, busy, onDone }: FormProps) {
  const { token, requireAuth } = useSession();
  const accounts = useAccountChoices();
  const [source, setSource] = useState<number | null>(null);
  const [destination, setDestination] = useState<number | null | undefined>();
  const [kind, setKind] = useState<Kind>(() => {
    const value = prefill?.transaction_type;
    return value === "expense" || value === "income" || value === "transfer" ? value : initialType;
  });
  const [amount, setAmount] = useState(() => {
    const value = prefill?.amount_baht;
    if (typeof value !== "string") return "";
    const normalized = normalizeAmount(value);
    return normalized.ok ? normalized.value : "";
  });
  const [category, setCategory] = useState(() => {
    const value = prefill?.category;
    return kind !== "transfer" && typeof value === "string" && categories[kind].includes(value)
      ? value : defaultCategory(categories, kind);
  });
  const [description, setDescription] = useState(() => {
    const value = prefill?.description;
    if (typeof value !== "string" || /[\u0000\uD800-\uDFFF]/u.test(value) || /[\r\n]/.test(value)) return "";
    const trimmed = value.trim();
    return trimmed.length <= MAX_TRANSACTION_DESCRIPTION ? trimmed : "";
  });
  const [date, setDate] = useState(() => {
    const today = bangkokToday();
    const value = prefill?.occurred_on;
    return validPrefillDate(value, today) ? value : today;
  });
  const [time, setTime] = useState(() => {
    const value = prefill?.occurred_time;
    return isTransactionTime(value) ? value : "";
  });
  const [sending, setSending] = useState(false);
  const [fieldError, setFieldError] = useState<FieldError | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const timers = useRef<number[]>([]);
  // Reuse the same request_id when retrying identical values; mint a fresh id if any value changes.
  const pendingRequest = useRef<{ signature: string; id: string } | null>(null);

  useEffect(() => () => {
    timers.current.forEach((timer) => window.clearTimeout(timer));
  }, []);

  const visible = kind === "transfer" ? [] : visibleCategories(categories, kind);
  // An AI proposal can arrive in a category the user hid; keep it selectable.
  const options = kind === "transfer" || visible.includes(category) ? visible : [category, ...visible];
  const lookup = useMemo(() => buildCategoryLookup(categories), [categories]);

  const switchKind = (next: Kind) => {
    if (next === kind) return;
    setKind(next);
    setCategory(defaultCategory(categories, next));
    setFieldError(null);
  };

  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!token || busy.current) return;
    setErrorMessage(null);
    const normalized = normalizeAmount(amount);
    if (!normalized.ok) {
      setFieldError({ field: "amount_baht", message: normalized.error });
      return;
    }

    const timeError = validateTime(time, event.currentTarget);
    if (timeError) {
      setFieldError(timeError);
      return;
    }
    const accountError = kind === "transfer" ? transferAccountError(source, destination, accounts.data) : null;
    if (accountError) {
      setFieldError({ field: "to_account_id", message: accountError });
      return;
    }

    const basePayload = {
      transaction_type: kind,
      amount_baht: normalized.value,
      category,
      description: description.trim() || null,
      occurred_on: date,
      occurred_time: time || null,
      ...(source !== null ? { account_id: source } : {}),
      ...(kind === "transfer" ? { to_account_id: destination } : {}),
    };
    const signature = payloadSignature(basePayload);
    if (pendingRequest.current?.signature !== signature) {
      pendingRequest.current = { signature, id: createRequestId() };
    }
    const body: AddTransactionBody = {
      request_id: pendingRequest.current.id,
      ...basePayload,
    };

    busy.current = true;
    setSending(true);
    setFieldError(null);
    try {
      const created = await sendMe<TransactionItem>("POST", "/api/me/transactions", token, body);
      if (!created) throw new ApiError(500, "DATA_UNAVAILABLE");
      pendingRequest.current = null;
      setDone(true);
      timers.current.push(window.setTimeout(() => onDone(created), DONE_MS));
    } catch (error) {
      busy.current = false;
      setSending(false);
      if (error instanceof ApiError && error.status === 401) requireAuth();
      else if (error instanceof ApiError && error.code === "NOT_FOUND" && error.field) {
        accounts.retry();
        setFieldError({ field: error.field, message: error.detail ?? "ไม่พบบัญชี" });
      } else if (error instanceof ApiError && error.code === "INVALID_FIELD" && error.field && error.field !== "body") {
        setFieldError({ field: error.field, message: error.detail ?? FALLBACK_FIELD_HINT });
      } else if (error instanceof ApiError && error.code === "CONFLICT") {
        setErrorMessage(error.detail ?? CONFLICT_HINT);
      } else {
        setErrorMessage("");
      }
    }
  };

  if (done) {
    return <SheetDone title="บันทึกเรียบร้อยแล้ว" />;
  }

  return (
    <form onSubmit={(event) => void submit(event)} noValidate className="space-y-4">
      <TransactionFormFields
        kind={kind}
        amount={amount}
        category={category}
        categories={options}
        lookup={lookup}
        description={description}
        date={date}
        time={time}
        fieldError={fieldError}
        accounts={accounts}
        source={source}
        destination={destination}
        onSourceChange={(next) => { setSource(next); setFieldError(null); }}
        onDestinationChange={(next) => { setDestination(next); setFieldError(null); }}
        autoFocusAmount
        onKindChange={switchKind}
        onAmountChange={(next) => {
          setAmount(next);
          if (fieldError?.field === "amount_baht") setFieldError(null);
        }}
        onCategoryChange={(next) => {
          setCategory(next);
          if (fieldError?.field === "category") setFieldError(null);
        }}
        onDescriptionChange={(next) => {
          setDescription(next);
          if (fieldError?.field === "description") setFieldError(null);
        }}
        onDateChange={(next) => {
          setDate(next);
          if (fieldError?.field === "occurred_on") setFieldError(null);
        }}
        onTimeChange={(next) => {
          setTime(next);
          if (fieldError?.field === "occurred_time") setFieldError(null);
        }}
      />

      {errorMessage !== null && <InlineError message={errorMessage || undefined} />}

      <div className="pt-2">
        <button
          type="submit"
          disabled={sending}
          className={`${btnPrimary} min-h-12 w-full`}
        >
          บันทึก
        </button>
      </div>
    </form>
  );
}
