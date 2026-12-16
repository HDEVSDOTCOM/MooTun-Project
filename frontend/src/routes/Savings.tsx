import { useEffect, useId, useRef, useState, type FormEvent, type Ref } from "react";
import { normalizeAmount } from "../amount";
import {
  ApiError,
  createRequestId,
  sendMe,
  type Savings as SavingsData,
  type SavingsGoal,
  type SavingsGoalBody,
  type SavingsProgressBody,
} from "../api";
import { Amount } from "../components/Amount";
import {
  CONFLICT_HINT,
  FALLBACK_FIELD_HINT,
  FieldHint,
  type FieldError,
} from "../components/TransactionSheetFields";
import { btnPrimary, btnSecondary, Card, CardTitle, Empty, InlineError, inputBase, noticeGood, Skeleton } from "../components/ui";
import { bangkokToday } from "../components/TransactionSheetFields";
import { baht, calendarDate, fromSatang, toSatang } from "../money";
import { useMe, useSession } from "../session";
import { useDataVersion } from "../data_version";

const MAX_SAVINGS_TITLE = 200;

export function Savings() {
  const { data, error, loading, refreshing, retry } = useMe<SavingsData>("/api/me/savings", useDataVersion());
  const [editingGoal, setEditingGoal] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const goal = data?.goal ?? null;
  const progressInput = useRef<HTMLInputElement>(null);

  const handleGoalSaved = (isUpdate: boolean) => {
    setEditingGoal(false);
    setStatusMessage(isUpdate ? "อัปเดตเป้าหมายการออมเรียบร้อยแล้ว" : "ตั้งเป้าหมายการออมเรียบร้อยแล้ว");
    retry();
  };

  const handleProgressSaved = () => {
    setStatusMessage("เพิ่มเงินออมเรียบร้อยแล้ว");
    retry();
  };

  // The goal forms wait while the goal is read again: they send it whole, and the old values would
  // undo the change just saved.
  return (
    <div className="space-y-6">
      {loading && <Skeleton className="h-80 rounded-2xl" />}
      {error && <InlineError onRetry={retry} />}
      {statusMessage && (
        <div role="status" className={noticeGood}>
          {statusMessage}
        </div>
      )}
      {data && !goal && (
        <Card>
          <CardTitle>เป้าหมายการออม</CardTitle>
          <Empty
            title="ยังไม่มีเป้าหมาย"
            hint="กรุณาตั้งเป้าหมายด้านล่าง หรือพิมพ์ “ตั้งเป้า 1500 ซื้อหนังสือ” ในแชต"
          />
          <div className="mt-2" inert={refreshing}>
            <GoalForm goal={null} onSaved={() => handleGoalSaved(false)} />
          </div>
        </Card>
      )}
      {goal && (
        <>
          <Goal
            goal={goal}
            busy={refreshing}
            editing={editingGoal}
            onAddSavings={() => progressInput.current?.focus()}
            onToggleEdit={() => {
              setStatusMessage(null);
              setEditingGoal((current) => !current);
            }}
          />
          {editingGoal && (
            <Card>
              <CardTitle>แก้ไขเป้าหมายการออม</CardTitle>
              <div inert={refreshing}>
                <GoalForm
                  goal={goal}
                  onCancel={() => setEditingGoal(false)}
                  onSaved={() => handleGoalSaved(true)}
                />
              </div>
            </Card>
          )}
        </>
      )}
      {/* Keep in-flight progress and its retry ID when the resource reloads. */}
      <div hidden={!goal}>
        <Card>
          <CardTitle>เพิ่มเงินออม</CardTitle>
          <ProgressForm hasGoal={Boolean(goal)} inputRef={progressInput} onSaved={handleProgressSaved} />
        </Card>
      </div>
    </div>
  );
}

// Ten thousand steps for the bar. Floor so the display never rounds up to 100%.
// Savings can be stored up to BIGINT satang, so parse the exact decimal strings as BigInts.
function goalProgress(goal: SavingsGoal): bigint {
  if (goal.remaining_baht === "0.00") return 10_000n;
  const saved = BigInt(goal.saved_baht.replace(".", ""));
  const target = BigInt(goal.target_baht.replace(".", ""));
  return saved * 10_000n / target;
}

// What it takes to meet the deadline: the rest split over the months left, this one included.
// A deadline in April leaves December to March; rounded up to the satang so it is enough.
export function pacePlan(goal: SavingsGoal, today = bangkokToday()): string | null {
  if (!goal.deadline || goal.remaining_baht === "0.00") return null;
  const remaining = toSatang(goal.remaining_baht);
  if (goal.deadline < today) return `เลยกำหนดแล้ว ยังขาด ${baht(goal.remaining_baht)}`;
  const [year, month] = goal.deadline.split("-").map(Number);
  const [thisYear, thisMonth] = today.split("-").map(Number);
  const months = year * 12 + month - (thisYear * 12 + thisMonth);
  if (months <= 1) return `ควรออมอีก ${baht(goal.remaining_baht)} ก่อนถึงกำหนด`;
  return `ควรออมเดือนละ ${baht(fromSatang(Math.ceil(remaining / months)))} เพื่อให้ถึงเป้าหมายทันกำหนด`;
}

function Goal({
  goal,
  busy,
  editing,
  onAddSavings,
  onToggleEdit,
}: {
  goal: SavingsGoal;
  busy: boolean;
  editing: boolean;
  onAddSavings: () => void;
  onToggleEdit: () => void;
}) {
  const done = goal.remaining_baht === "0.00";
  const progress = goalProgress(goal);
  const today = bangkokToday();
  const pace = pacePlan(goal, today);
  const overdue = !done && goal.deadline !== null && goal.deadline < today;
  return (
    <Card busy={busy}>
      <div className="mb-5 flex flex-wrap items-start gap-3">
        <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-income-soft text-income-ink">
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" className="size-5">
            <circle cx="12" cy="12" r="9" />
            <circle cx="12" cy="12" r="5" />
            <circle cx="12" cy="12" r="1" />
          </svg>
        </span>
        <div className="min-w-0 flex-[1_1_9rem]">
          <p className="text-xs font-medium text-muted">เป้าหมายการออม</p>
          <h2 className="wrap-anywhere text-lg font-semibold">{goal.title}</h2>
        </div>
      </div>

      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-x-2 text-sm">
        <span className="text-muted">{goal.deadline ? `กำหนด ${calendarDate(goal.deadline)}` : "ไม่มีกำหนด"}</span>
        <span className="font-semibold tabular-nums text-income-ink">{String(progress / 100n)}%</span>
      </div>
      {/* Numeric attribute only: native progress is styled through theme tokens, not inline CSS. */}
      <progress className="savings-progress" aria-label="ความคืบหน้าเป้าหมายการออม" max={10_000} value={Number(progress)} />

      <div className="@container mt-4">
      {/* One below the other once an amount of five digits no longer fits in half of the card. */}
      <dl className="grid grid-cols-2 gap-x-3 gap-y-2 @max-[14.5rem]:grid-cols-1">
        <div>
          <dt className="text-sm text-muted">ออมแล้ว</dt>
          <dd className="@container"><Amount kind="total" value={goal.saved_baht} fit="1.125rem" className="text-lg text-income-ink" /></dd>
        </div>
        <div className="border-line @min-[14.5rem]:border-s @min-[14.5rem]:ps-3">
          <dt className="text-sm text-muted">เหลือ</dt>
          <dd className="@container"><Amount kind="total" value={goal.remaining_baht} fit="1.125rem" className="text-lg" /></dd>
        </div>
        <div className="flex flex-wrap items-baseline gap-x-2 text-sm text-muted @min-[14.5rem]:col-span-2">
          <dt>ยอดเป้าหมาย</dt>
          <dd><Amount kind="total" value={goal.target_baht} /></dd>
        </div>
      </dl>
      </div>

      {(done || pace) && (
        <p className={`mt-4 rounded-xl px-3 py-2 text-sm font-medium ${done ? "bg-income-soft text-income-ink" : overdue ? "bg-expense-soft text-negative" : "bg-inset text-ink"}`}>
          {done ? "ถึงเป้าหมายแล้ว" : pace}
        </p>
      )}

      <div className="mt-5 flex flex-wrap gap-2 border-t border-line pt-4">
        <button type="button" onClick={onAddSavings} className={`${btnPrimary} gap-1.5 text-sm`}>
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" className="size-4">
            <path d="M12 5v14M5 12h14" />
          </svg>
          ออมเพิ่ม
        </button>
        <button type="button" onClick={onToggleEdit} aria-expanded={editing} className={`${btnSecondary} text-sm`}>
          {editing ? "ปิดฟอร์มแก้ไข" : "แก้ไขเป้าหมาย"}
        </button>
      </div>
    </Card>
  );
}

function GoalForm({
  goal,
  onCancel,
  onSaved,
}: {
  goal: SavingsGoal | null;
  onCancel?: () => void;
  onSaved: () => void;
}) {
  const { token, requireAuth } = useSession();
  const ids = { title: useId(), target: useId(), deadline: useId() };
  const [title, setTitle] = useState(goal?.title ?? "");
  const [target, setTarget] = useState(goal?.target_baht ?? "");
  const [deadline, setDeadline] = useState(goal?.deadline ?? "");
  const [sending, setSending] = useState(false);
  const [fieldError, setFieldError] = useState<FieldError | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const busy = useRef(false);

  useEffect(() => {
    setTitle(goal?.title ?? "");
    setTarget(goal?.target_baht ?? "");
    setDeadline(goal?.deadline ?? "");
    setFieldError(null);
    setErrorMessage(null);
  }, [goal?.title, goal?.target_baht, goal?.deadline]);

  const input = inputBase;
  const invalid = (name: string) => (fieldError?.field === name ? " border-negative" : "");
  const messageFor = (name: string) => (fieldError?.field === name ? fieldError.message : null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!token || busy.current) return;
    setErrorMessage(null);

    const trimmedTitle = title.trim();
    if (!trimmedTitle) {
      setFieldError({ field: "title", message: "กรุณากรอกชื่อเป้าหมายการออม" });
      return;
    }
    if (trimmedTitle.length > MAX_SAVINGS_TITLE) {
      setFieldError({ field: "title", message: `ชื่อเป้าหมายต้องไม่เกิน ${MAX_SAVINGS_TITLE} ตัวอักษร` });
      return;
    }

    const normalized = normalizeAmount(target);
    if (!normalized.ok) {
      setFieldError({ field: "target_baht", message: normalized.error });
      return;
    }

    const body: SavingsGoalBody = {
      title: trimmedTitle,
      target_baht: normalized.value,
      deadline: deadline.trim() ? deadline.trim() : null,
    };

    busy.current = true;
    setSending(true);
    setFieldError(null);
    try {
      const saved = await sendMe<SavingsData>("PUT", "/api/me/savings", token, body);
      if (!saved) throw new ApiError(500, "DATA_UNAVAILABLE");
      busy.current = false;
      setSending(false);
      onSaved();
    } catch (error) {
      busy.current = false;
      setSending(false);
      if (error instanceof ApiError && error.status === 401) {
        requireAuth();
      } else if (error instanceof ApiError && error.code === "INVALID_FIELD" && error.field && error.field !== "body") {
        setFieldError({ field: error.field, message: error.detail ?? FALLBACK_FIELD_HINT });
      } else if (error instanceof ApiError && error.code === "CONFLICT") {
        setErrorMessage(error.detail ?? CONFLICT_HINT);
      } else {
        setErrorMessage("");
      }
    }
  };

  return (
    <form onSubmit={(event) => void submit(event)} noValidate className="space-y-4">
      <div>
        <label htmlFor={ids.title} className="text-sm text-muted">ชื่อเป้าหมาย</label>
        <input
          id={ids.title}
          value={title}
          maxLength={MAX_SAVINGS_TITLE}
          placeholder="เช่น ซื้อหนังสือ ทริปญี่ปุ่น"
          onChange={(event) => {
            setTitle(event.target.value);
            if (fieldError?.field === "title") setFieldError(null);
          }}
          aria-invalid={fieldError?.field === "title"}
          className={`mt-1 ${input}${invalid("title")}`}
        />
        <FieldHint message={messageFor("title")} />
      </div>

      <div>
        <label htmlFor={ids.target} className="text-sm text-muted">ยอดเป้าหมาย (บาท)</label>
        <input
          id={ids.target}
          inputMode="decimal"
          autoComplete="off"
          value={target}
          placeholder="เช่น 1,500 หรือ 1500.00"
          onChange={(event) => {
            setTarget(event.target.value);
            if (fieldError?.field === "target_baht") setFieldError(null);
          }}
          aria-invalid={fieldError?.field === "target_baht"}
          className={`mt-1 ${input}${invalid("target_baht")}`}
        />
        <FieldHint message={messageFor("target_baht")} />
      </div>

      <div>
        <div className="flex items-center justify-between gap-2">
          <label htmlFor={ids.deadline} className="text-sm text-muted">วันครบกำหนด (ไม่บังคับ)</label>
          {deadline && (
            <button
              type="button"
              onClick={() => {
                setDeadline("");
                if (fieldError?.field === "deadline") setFieldError(null);
              }}
              className="min-h-11 px-2 text-sm font-medium text-brand"
            >
              ล้างวันครบกำหนด
            </button>
          )}
        </div>
        <div className={`relative mt-1 flex items-center focus-within:ring-2 focus-within:ring-brand/40 ${input}${invalid("deadline")}`}>
          <span aria-hidden="true" className={deadline ? "text-ink" : "text-muted"}>
            {deadline ? calendarDate(deadline) : "ไม่กำหนดวันครบกำหนด"}
          </span>
          <input
            id={ids.deadline}
            type="date"
            value={deadline}
            min="2000-01-01"
            onChange={(event) => {
              setDeadline(event.target.value);
              if (fieldError?.field === "deadline") setFieldError(null);
            }}
            onClick={(event) => {
              try { event.currentTarget.showPicker(); } catch { /* not supported: native focus */ }
            }}
            aria-invalid={fieldError?.field === "deadline"}
            className="absolute inset-0 block h-full w-full min-w-0 appearance-none opacity-0"
          />
        </div>
        <FieldHint message={messageFor("deadline")} />
      </div>

      {errorMessage !== null && <InlineError message={errorMessage || undefined} />}

      <div className="flex gap-3 pt-1">
        {onCancel && (
          <button
            type="button"
            disabled={sending}
            onClick={onCancel}
            className={`${btnSecondary} flex-1`}
          >
            ยกเลิก
          </button>
        )}
        <button
          type="submit"
          disabled={sending}
          className={`${btnPrimary} flex-1`}
        >
          {sending ? "กำลังบันทึก…" : goal ? "บันทึกเป้าหมาย" : "ตั้งเป้าหมาย"}
        </button>
      </div>
    </form>
  );
}

function ProgressForm({ hasGoal, inputRef, onSaved }: { hasGoal: boolean; inputRef: Ref<HTMLInputElement>; onSaved: () => void }) {
  const { token, requireAuth } = useSession();
  const amountId = useId();
  const [amount, setAmount] = useState("");
  const [sending, setSending] = useState(false);
  const [fieldError, setFieldError] = useState<FieldError | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const busy = useRef(false);
  // Reuse the same request_id when retrying identical amounts; mint a fresh id if amount changes.
  const pendingRequest = useRef<{ signature: string; id: string } | null>(null);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!hasGoal || !token || busy.current) return;
    setErrorMessage(null);

    const normalized = normalizeAmount(amount);
    if (!normalized.ok) {
      setFieldError({ field: "amount_baht", message: normalized.error });
      return;
    }

    const signature = normalized.value;
    if (pendingRequest.current?.signature !== signature) {
      pendingRequest.current = { signature, id: createRequestId() };
    }
    const body: SavingsProgressBody = {
      request_id: pendingRequest.current.id,
      amount_baht: normalized.value,
    };

    busy.current = true;
    setSending(true);
    setFieldError(null);
    try {
      const updated = await sendMe<SavingsData>("POST", "/api/me/savings/progress", token, body);
      if (!updated) throw new ApiError(500, "DATA_UNAVAILABLE");
      pendingRequest.current = null;
      busy.current = false;
      setSending(false);
      setAmount("");
      onSaved();
    } catch (error) {
      busy.current = false;
      setSending(false);
      if (error instanceof ApiError && error.status === 401) {
        requireAuth();
      } else if (error instanceof ApiError && error.code === "INVALID_FIELD" && error.field && error.field !== "body") {
        setFieldError({ field: error.field, message: error.detail ?? FALLBACK_FIELD_HINT });
      } else if (error instanceof ApiError && error.code === "NOT_FOUND") {
        setErrorMessage("ยังไม่มีเป้าหมายการออม กรุณาตั้งเป้าหมายก่อนเพิ่มเงินออม");
      } else if (error instanceof ApiError && error.code === "CONFLICT") {
        setErrorMessage(error.detail ?? CONFLICT_HINT);
      } else {
        setErrorMessage("");
      }
    }
  };

  return (
    <form onSubmit={(event) => void submit(event)} noValidate className="space-y-3">
      <p className="text-sm text-muted">
        ยอดออมแยกจากรายรับรายจ่ายของเดือน สามารถบันทึกที่นี่หรือพิมพ์ <span className="font-medium text-ink">“ออม 100”</span> ในแชต
      </p>
      <div>
        <label htmlFor={amountId} className="text-sm text-muted">จำนวนเงินที่ต้องการออม (บาท)</label>
        <input
          ref={inputRef}
          id={amountId}
          inputMode="decimal"
          autoComplete="off"
          disabled={!hasGoal || sending}
          value={amount}
          placeholder="เช่น 100 หรือ 1,200.50"
          onChange={(event) => {
            setAmount(event.target.value);
            if (fieldError?.field === "amount_baht") setFieldError(null);
          }}
          aria-invalid={fieldError?.field === "amount_baht"}
          className={`mt-1 ${inputBase}${fieldError?.field === "amount_baht" ? " border-negative" : ""}`}
        />
        <FieldHint message={fieldError?.field === "amount_baht" ? fieldError.message : null} />
      </div>

      {errorMessage !== null && <InlineError message={errorMessage || undefined} />}

      <button
        type="submit"
        disabled={!hasGoal || sending}
        className={`${btnPrimary} w-full`}
      >
        {sending ? "กำลังบันทึก…" : "เพิ่มเงินออม"}
      </button>
    </form>
  );
}
