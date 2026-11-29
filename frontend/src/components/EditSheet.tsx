import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { normalizeAmount } from "../amount";
import { ApiError, sendMe, type Categories, type EditBody, type TransactionItem } from "../api";
import { closeWindow, sendToChat } from "../liff";
import { useMe, useSession } from "../session";
import {
  bangkokToday,
  BottomSheetDialog,
  CONFLICT_HINT,
  FALLBACK_FIELD_HINT,
  SheetDone,
  TransactionFormFields,
  type FieldError,
  type Kind,
} from "./TransactionSheetFields";
import { InlineError, Skeleton } from "./ui";

export { bangkokToday };

type Method = "PATCH" | "DELETE";

// Must match app.EDIT_RECEIPT and app.DELETE_RECEIPT on the bot side.
export function editReceipt(id: number): string {
  return `แก้รายการ #${id} แล้ว`;
}

export function deleteReceipt(id: number): string {
  return `ลบรายการ #${id} แล้ว`;
}

const DONE_MS = 800;
const DELETE_NOTICE_MS = 1600;
const ARM_MS = 3000;
// A second touch this soon after arming is a double tap, not a confirmation.
const CONFIRM_AFTER_MS = 400;
const DELETE_UNDO_NOTE = "เอาคืนได้โดยพิมพ์ “เลิกทำ” ในแชตภายใน 10 นาที";

// The row's own category stays selectable for its own type, so legacy rows save unchanged.
// A row saved without a category gets a real one instead, since an empty one cannot be saved.
export function categoryOptions(categories: Categories, kind: Kind, original: TransactionItem): string[] {
  const options = categories[kind];
  return kind === original.transaction_type && original.category.trim() && !options.includes(original.category)
    ? [original.category, ...options]
    : options;
}

function startingCategory(categories: Categories, kind: Kind, original: TransactionItem): string {
  return kind === original.transaction_type && original.category.trim()
    ? original.category
    : categories[kind][categories[kind].length - 1];
}

interface Draft {
  kind: Kind;
  amount: string;
  category: string;
  description: string;
  date: string;
}

// Hiding the app drops every rendered value (session.tsx), which unmounts this sheet.
// Remember which sheet was open and what was typed, in memory only, until it closes.
let open: { id: number; fromChat: boolean; draft: Draft | null } | null = null;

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
  const categories = useMe<Categories>("/api/me/categories");
  const [gone, setGone] = useState(false);
  const busy = useRef(false);
  useState(() => {
    if (open?.id !== id) open = { id, fromChat, draft: null };
  });

  const close = () => {
    if (busy.current) return;
    rememberedEdit.forget();
    onClose();
  };

  useEffect(() => {
    if (open?.id !== id) open = { id, fromChat, draft: null };
  }, [id, fromChat]);

  const finish = async (method: Method) => {
    rememberedEdit.forget();
    if (fromChat) {
      // The bot answers these with fresh Flex cards (app.EDIT_RECEIPT / app.DELETE_RECEIPT).
      const receipt = method === "PATCH" ? editReceipt(id) : deleteReceipt(id);
      await sendToChat(receipt).catch(() => {});
      closeWindow();
    }
    onChanged();
    onClose();
  };

  let body: ReactNode;
  if (gone || item.error?.code === "NOT_FOUND") {
    body = (
      <div className="py-6 text-center">
        <p className="font-medium">รายการนี้ถูกลบไปแล้ว</p>
        <button
          type="button"
          onClick={close}
          className="mt-4 min-h-11 rounded-2xl bg-brand-soft px-6 font-medium text-brand"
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
      onClose={close}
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
  onGone: () => void;
  onDone: (method: Method) => void;
}

function EditForm({ item, categories, fromChat, busy, onGone, onDone }: FormProps) {
  const { token, requireAuth } = useSession();
  const [saved] = useState(() => (open?.id === item.id ? open.draft : null));
  const [kind, setKind] = useState<Kind>(saved?.kind ?? item.transaction_type);
  const [amount, setAmount] = useState(saved?.amount ?? item.amount_baht);
  const [category, setCategory] = useState(
    () => saved?.category ?? startingCategory(categories, item.transaction_type, item),
  );
  const [description, setDescription] = useState(saved?.description ?? item.description ?? "");
  const [date, setDate] = useState(saved?.date ?? item.occurred_on);

  useEffect(() => {
    if (open?.id === item.id) open.draft = { kind, amount, category, description, date };
  }, [item.id, kind, amount, category, description, date]);

  const [sending, setSending] = useState(false);
  const [fieldError, setFieldError] = useState<FieldError | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [armed, setArmed] = useState(false);
  const armedAt = useRef(0);
  const armTimer = useRef<number | undefined>(undefined);
  const [done, setDone] = useState<{ title: string; note?: string } | null>(null);
  const timers = useRef<number[]>([]);

  useEffect(() => () => {
    timers.current.forEach((timer) => window.clearTimeout(timer));
    window.clearTimeout(armTimer.current);
  }, []);

  const later = (callback: () => void, ms: number) => {
    timers.current.push(window.setTimeout(callback, ms));
  };

  const options = categoryOptions(categories, kind, item);

  const switchKind = (next: Kind) => {
    if (next === kind) return;
    setKind(next);
    // Back to the original type restores the original category, legacy ones included.
    setCategory(startingCategory(categories, next, item));
    setFieldError(null);
  };

  const run = async (method: Method, title: string, normalizedAmount?: string) => {
    if (!token || busy.current) return;
    busy.current = true;
    setSending(true);
    setFieldError(null);
    setErrorMessage(null);
    const body: EditBody | undefined = method === "PATCH"
      ? {
          transaction_type: kind,
          amount_baht: normalizedAmount ?? amount.trim(),
          category,
          description: description.trim() || null,
          occurred_on: date,
        }
      : undefined;
    try {
      await sendMe(method, `/api/me/transactions/${item.id}`, token, body);
      // Saved: nothing left to reopen. busy stays set so nothing closes the sheet twice.
      rememberedEdit.forget();
      const note = method === "DELETE" && !fromChat ? DELETE_UNDO_NOTE : undefined;
      setDone({ title, note });
      later(() => onDone(method), note ? DELETE_NOTICE_MS : DONE_MS);
    } catch (error) {
      busy.current = false;
      setSending(false);
      setArmed(false);
      if (error instanceof ApiError && error.status === 401) requireAuth();
      else if (error instanceof ApiError && error.code === "NOT_FOUND") onGone();
      else if (error instanceof ApiError && error.code === "INVALID_FIELD" && error.field && error.field !== "body") {
        setFieldError({ field: error.field, message: error.detail ?? FALLBACK_FIELD_HINT });
      } else if (error instanceof ApiError && error.code === "CONFLICT") {
        setErrorMessage(error.detail ?? CONFLICT_HINT);
      } else {
        setErrorMessage("");
      }
    }
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setErrorMessage(null);
    const normalized = normalizeAmount(amount);
    if (!normalized.ok) {
      setFieldError({ field: "amount_baht", message: normalized.error });
      return;
    }
    void run("PATCH", "บันทึกแล้ว", normalized.value);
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
    void run("DELETE", "ลบแล้ว");
  };

  if (done) {
    return <SheetDone title={done.title} note={done.note} />;
  }

  return (
    <form onSubmit={submit} noValidate className="space-y-4">
      <TransactionFormFields
        kind={kind}
        amount={amount}
        category={category}
        categories={options}
        description={description}
        date={date}
        fieldError={fieldError}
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
      />

      {errorMessage !== null && <InlineError message={errorMessage || undefined} />}

      <div className="space-y-2 pt-2">
        <button
          type="submit"
          disabled={sending}
          className="min-h-12 w-full rounded-2xl bg-brand font-display font-medium text-white shadow-[0_6px_16px_-8px_rgba(216,27,114,.7)] disabled:opacity-60"
        >
          บันทึก
        </button>
        <button
          type="button"
          onClick={remove}
          disabled={sending}
          aria-live="polite"
          className={`min-h-11 w-full rounded-2xl text-sm font-medium transition-colors duration-200 disabled:opacity-60 ${
            armed ? "bg-expense text-white" : "text-expense"
          }`}
        >
          {armed ? "แตะอีกครั้งเพื่อลบ" : "ลบรายการนี้"}
        </button>
      </div>
    </form>
  );
}
