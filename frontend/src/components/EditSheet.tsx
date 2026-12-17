import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { normalizeAmount } from "../amount";
import { transferAccountError, useAccountChoices } from "../accounts";
import { ApiError, sendMe, type Categories, type EditBody, type TransactionItem } from "../api";
import { useCategories } from "../categories";
import { buildCategoryLookup, visibleCategories } from "../category_lookup";
import { closeWindow, sendToChat } from "../liff";
import { useMe, useSession } from "../session";
import {
  bangkokToday,
  BottomSheetDialog,
  CONFLICT_HINT,
  errorAfter,
  FALLBACK_FIELD_HINT,
  fieldProps,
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
import { btnPrimary, btnSecondary, InlineError, Skeleton } from "./ui";

export { bangkokToday };

type Method = "PATCH" | "DELETE";

// Must match app.EDIT_RECEIPT and app.DELETE_RECEIPT on the bot side.
export function editReceipt(id: number): string {
  return `แก้รายการ #${id} แล้ว`;
}

export function deleteReceipt(id: number): string {
  return `ลบรายการ #${id} แล้ว`;
}

const DELETE_NOTICE_MS = 1600;
const ARM_MS = 6000;
// A second touch this soon after arming is a double tap, not a confirmation.
const CONFIRM_AFTER_MS = 400;
const DELETE_UNDO_NOTE = "สามารถกู้คืนได้โดยพิมพ์ “เลิกทำ” ในแชตภายใน 10 นาที";

// The row's own category stays selectable for its own type, so legacy rows and rows in a
// hidden category save unchanged.
// A row saved without a category gets a real one instead, since an empty one cannot be saved.
export function categoryOptions(categories: Categories, kind: Kind, original: TransactionItem): string[] {
  if (kind === "transfer") return [];
  const options = visibleCategories(categories, kind);
  return kind === original.transaction_type && original.category.trim() && !options.includes(original.category)
    ? [original.category, ...options]
    : options;
}

function startingCategory(categories: Categories, kind: Kind, original: TransactionItem): string {
  if (kind === "transfer") return "โอน";
  return kind === original.transaction_type && original.category.trim()
    ? original.category
    : visibleCategories(categories, kind).at(-1) ?? "";
}

function storedValues(categories: Categories, item: TransactionItem): SheetValues {
  return {
    kind: item.transaction_type,
    amount: item.amount_baht,
    category: startingCategory(categories, item.transaction_type, item),
    description: item.description ?? "",
    date: item.occurred_on,
    time: item.occurred_time ?? "",
    source: item.account_id ?? null,
    destination: item.to_account_id ?? undefined,
  };
}

// Hiding the app drops every rendered value (session.tsx), which unmounts this sheet.
// Remember which sheet was open, what it opened with and what was typed, in memory only, until it
// closes.
interface Open {
  id: number;
  fromChat: boolean;
  form: { start: SheetValues; now: SheetValues } | null;
}
let open: Open | null = null;

// What was typed into the remembered sheet, if anything was. An untouched one takes the row as it
// is now.
function typedInto(id: number): Open["form"] {
  return open?.id === id && open.form && !sameValues(open.form.start, open.form.now) ? open.form : null;
}

export const rememberedEdit = Object.assign(
  (): { id: number; fromChat: boolean } | null => (open ? { id: open.id, fromChat: open.fromChat } : null),
  { forget: () => { open = null; } },
);

interface Props {
  id: number;
  fromChat: boolean;
  onClose: () => void;
  onChanged: () => void;
}

export function EditSheet({ id, fromChat, onClose, onChanged }: Props) {
  const item = useMe<TransactionItem>(`/api/me/transactions/${id}`);
  const categories = useCategories();
  const [gone, setGone] = useState(false);
  const busy = useRef(false);
  // A save or delete ended without an answer: the row may have changed after all.
  const unknown = useRef(false);
  const withApp = useRef(false);
  useState(() => {
    if (open?.id !== id) open = { id, fromChat, form: null };
  });

  // Read before the form is there, because the row loads again after the app was hidden.
  const [unsaved, setUnsaved] = useState(() => typedInto(id) !== null);

  const close = () => {
    if (busy.current) return;
    rememberedEdit.forget();
    if (unknown.current) onChanged();
    onClose();
  };

  useEffect(() => {
    if (open?.id !== id) open = { id, fromChat, form: null };
  }, [id, fromChat]);

  const finish = async (method: Method) => {
    rememberedEdit.forget();
    if (fromChat) {
      withApp.current = true;
      // The bot answers these with fresh Flex cards (app.EDIT_RECEIPT / app.DELETE_RECEIPT).
      const receipt = method === "PATCH" ? editReceipt(id) : deleteReceipt(id);
      await sendToChat(receipt).catch(() => {});
      closeWindow();
    }
    onChanged();
    onClose();
  };

  const deleted = gone || item.error?.code === "NOT_FOUND";
  let body: ReactNode;
  if (deleted) {
    body = (
      <div className="py-6 text-center">
        <p className="font-medium">รายการนี้ถูกลบไปแล้ว</p>
        <button
          type="button"
          onClick={close}
          className={`${btnSecondary} mt-4 px-6`}
        >
          ปิด
        </button>
      </div>
    );
  } else if (item.error || categories.error) {
    body = <InlineError onRetry={() => { item.retry(); categories.retry(); }} />;
  } else if (item.data && categories.data) {
    body = (
      <EditForm
        item={item.data}
        categories={categories.data}
        fromChat={fromChat}
        busy={busy}
        unknown={unknown}
        onUnsaved={setUnsaved}
        onGone={() => setGone(true)}
        onDone={(method) => void finish(method)}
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
    <BottomSheetDialog
      title="แก้ไขรายการ"
      unsaved={unsaved && !deleted}
      onClose={close}
      withApp={withApp}
      onUnmount={() => {
        // Hiding the app unmounts the sheet to be reopened; any other unmount ends it.
        if (!document.hidden) rememberedEdit.forget();
      }}
    >
      {body}
    </BottomSheetDialog>
  );
}

interface FormProps {
  item: TransactionItem;
  categories: Categories;
  fromChat: boolean;
  busy: { current: boolean };
  unknown: { current: boolean };
  onUnsaved: (unsaved: boolean) => void;
  onGone: () => void;
  onDone: (method: Method) => void;
}

function EditForm({ item, categories, fromChat, busy, unknown, onUnsaved, onGone, onDone }: FormProps) {
  const { token, requireAuth } = useSession();
  const accounts = useAccountChoices();
  const [start] = useState(() => typedInto(item.id)?.start ?? storedValues(categories, item));
  const [values, setValues] = useState(() => typedInto(item.id)?.now ?? start);
  const { kind, amount, category, description, date, time, source, destination } = values;

  useEffect(() => {
    if (open?.id === item.id) open.form = { start, now: values };
  }, [item.id, start, values]);

  const [sending, setSending] = useState<Method | null>(null);
  const [fieldError, setFieldError] = useState<FieldError | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [armed, setArmed] = useState(false);
  const armedAt = useRef(0);
  const armTimer = useRef<number | undefined>(undefined);
  const [done, setDone] = useState<{ title: string; note?: string } | null>(null);
  const timers = useRef<number[]>([]);

  useEffect(() => {
    onUnsaved(!sending && !done && !sameValues(start, values));
  }, [onUnsaved, sending, done, start, values]);

  useEffect(() => () => {
    timers.current.forEach((timer) => window.clearTimeout(timer));
    window.clearTimeout(armTimer.current);
  }, []);

  const later = (callback: () => void, ms: number) => {
    timers.current.push(window.setTimeout(callback, ms));
  };

  const options = categoryOptions(categories, kind, item);
  const lookup = useMemo(() => buildCategoryLookup(categories), [categories]);
  const form = useRef<HTMLFormElement>(null);
  useShowRefusal(form, fieldError);

  const change = (next: Partial<SheetValues>) => {
    setValues({ ...values, ...next });
    setFieldError(errorAfter(fieldError, next));
  };

  const run = async (method: Method, title: string, normalizedAmount?: string) => {
    if (!token || busy.current) return;
    busy.current = true;
    setSending(method);
    setFieldError(null);
    setErrorMessage(null);
    const body: EditBody | undefined = method === "PATCH"
      ? {
          transaction_type: kind,
          amount_baht: normalizedAmount ?? amount.trim(),
          category,
          description: description.trim() || null,
          occurred_on: date,
          occurred_time: time || null,
          ...(source !== (item.account_id ?? null) ? { account_id: source } : {}),
          ...(kind === "transfer" ? { to_account_id: destination } : {}),
        }
      : undefined;
    try {
      await sendMe(method, `/api/me/transactions/${item.id}`, token, body);
      // Saved: nothing left to reopen. busy stays set so nothing closes the sheet twice.
      rememberedEdit.forget();
      const note = method === "DELETE" && !fromChat ? DELETE_UNDO_NOTE : undefined;
      setDone({ title, note });
      later(() => onDone(method), note ? DELETE_NOTICE_MS : SAVED_HOLD_MS);
    } catch (error) {
      busy.current = false;
      setSending(null);
      setArmed(false);
      if (error instanceof ApiError && error.status === 401) requireAuth();
      else if (error instanceof ApiError && error.code === "NOT_FOUND" && error.field) {
        accounts.retry();
        setFieldError({ field: error.field, message: error.detail ?? "ไม่พบบัญชี" });
      } else if (error instanceof ApiError && error.code === "NOT_FOUND") onGone();
      else if (error instanceof ApiError && error.code === "INVALID_FIELD" && error.field && error.field !== "body") {
        setFieldError({ field: error.field, message: error.detail ?? FALLBACK_FIELD_HINT });
      } else if (error instanceof ApiError && error.code === "CONFLICT") {
        setErrorMessage(error.detail ?? CONFLICT_HINT);
      } else {
        unknown.current = true;
        setErrorMessage("");
      }
    }
  };

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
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
    void run("PATCH", "บันทึกเรียบร้อยแล้ว", normalized.value);
  };

  const remove = () => {
    if (!armed) {
      setArmed(true);
      armedAt.current = Date.now();
      window.clearTimeout(armTimer.current);
      armTimer.current = window.setTimeout(() => setArmed(false), ARM_MS);
      return;
    }
    if (Date.now() - armedAt.current < CONFIRM_AFTER_MS) return;
    void run("DELETE", "ลบเรียบร้อยแล้ว");
  };

  if (done) {
    return <SheetDone title={done.title} note={done.note} />;
  }

  return (
    <form ref={form} onSubmit={submit} noValidate className="space-y-4">
      {/* Nothing can be typed while a write is on its way: it would be lost when the sheet closes. */}
      <div inert={sending !== null} className="space-y-4">
        <TransactionFormFields
          {...fieldProps(values, change)}
          onKindChange={(next) => {
            // Back to the original type restores the original category, legacy ones included.
            if (next !== kind) change({ kind: next, category: startingCategory(categories, next, item) });
          }}
          categories={options}
          lookup={lookup}
          fieldError={fieldError}
          accounts={accounts}
          originalSource={item.account_id}
          originalDestination={item.to_account_id}
        />
      </div>

      {errorMessage !== null && <InlineError message={errorMessage || undefined} />}

      <div className="space-y-2 pt-2">
        <button
          type="submit"
          disabled={sending !== null}
          className={`${btnPrimary} min-h-12 w-full`}
        >
          {sending === "PATCH" ? "กำลังบันทึก…" : "บันทึก"}
        </button>
        <button
          type="button"
          onClick={remove}
          disabled={sending !== null}
          aria-live="polite"
          className={`min-h-11 w-full rounded-[10px] text-sm font-medium transition-colors duration-150 disabled:opacity-60 ${
            armed || sending === "DELETE" ? "bg-expense-ink text-on-expense" : "text-expense-ink"
          }`}
        >
          {sending === "DELETE" ? "กำลังลบ…" : armed ? "แตะอีกครั้งเพื่อลบ" : "ลบรายการนี้"}
        </button>
      </div>
    </form>
  );
}
