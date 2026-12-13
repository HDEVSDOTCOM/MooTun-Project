import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { normalizeAmount } from "../amount";
import {
  ApiError,
  createRequestId,
  sendMe,
  type AddTransactionBody,
  type Categories,
  type TransactionItem,
} from "../api";
import { useMe, useSession } from "../session";
import {
  bangkokToday,
  BottomSheetDialog,
  CONFLICT_HINT,
  FALLBACK_FIELD_HINT,
  SheetDone,
  TransactionFormFields,
  validateTime,
  type FieldError,
  type Kind,
} from "./TransactionSheetFields";
import { btnPrimary, InlineError, Skeleton } from "./ui";

const DONE_MS = 800;

interface Props {
  initialType?: Kind;
  onClose: () => void;
  onSaved: (item: TransactionItem) => void;
}

export function AddSheet({ initialType = "expense", onClose, onSaved }: Props) {
  const categories = useMe<Categories>("/api/me/categories");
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
  busy: { current: boolean };
  onDone: (item: TransactionItem) => void;
}

function defaultCategory(categories: Categories, kind: Kind): string {
  return categories[kind][0] ?? "";
}

function payloadSignature(payload: Omit<AddTransactionBody, "request_id">): string {
  return JSON.stringify(payload);
}

function AddForm({ categories, initialType, busy, onDone }: FormProps) {
  const { token, requireAuth } = useSession();
  const [kind, setKind] = useState<Kind>(initialType);
  const [amount, setAmount] = useState("");
  const [category, setCategory] = useState(() => defaultCategory(categories, initialType));
  const [description, setDescription] = useState("");
  const [date, setDate] = useState(() => bangkokToday());
  const [time, setTime] = useState("");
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

  const options = categories[kind];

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

    const basePayload = {
      transaction_type: kind,
      amount_baht: normalized.value,
      category,
      description: description.trim() || null,
      occurred_on: date,
      occurred_time: time || null,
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
      else if (error instanceof ApiError && error.code === "INVALID_FIELD" && error.field && error.field !== "body") {
        setFieldError({ field: error.field, message: error.detail ?? FALLBACK_FIELD_HINT });
      } else if (error instanceof ApiError && error.code === "CONFLICT") {
        setErrorMessage(error.detail ?? CONFLICT_HINT);
      } else {
        setErrorMessage("");
      }
    }
  };

  if (done) {
    return <SheetDone title="บันทึกแล้ว" />;
  }

  return (
    <form onSubmit={(event) => void submit(event)} noValidate className="space-y-4">
      <TransactionFormFields
        kind={kind}
        amount={amount}
        category={category}
        categories={options}
        description={description}
        date={date}
        time={time}
        fieldError={fieldError}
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
