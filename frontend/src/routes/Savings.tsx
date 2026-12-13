import { useEffect, useId, useRef, useState, type FormEvent } from "react";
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
import { useDataVersion } from "../add_sheet";

const RADIUS = 52;
const CIRCUMFERENCE = 2 * Math.PI * RADIUS;
const MAX_SAVINGS_TITLE = 200;

export function Savings() {
  const { data, error, loading, retry } = useMe<SavingsData>("/api/me/savings", useDataVersion());
  const [editingGoal, setEditingGoal] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const goal = data?.goal ?? null;

  const handleGoalSaved = (isUpdate: boolean) => {
    setEditingGoal(false);
    setStatusMessage(isUpdate ? "อัปเดตเป้าหมายการออมแล้ว" : "ตั้งเป้าหมายการออมแล้ว");
    retry();
  };

  const handleProgressSaved = () => {
    setStatusMessage("เพิ่มเงินออมแล้ว");
    retry();
  };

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
            hint="ตั้งเป้าหมายด้านล่างได้เลย หรือพิมพ์ “ตั้งเป้า 1500 ซื้อหนังสือ” ในแชต"
          />
          <div className="mt-2">
            <GoalForm goal={null} onSaved={() => handleGoalSaved(false)} />
          </div>
        </Card>
      )}
      {goal && (
        <>
          <Goal
            goal={goal}
            editing={editingGoal}
            onToggleEdit={() => {
              setStatusMessage(null);
              setEditingGoal((current) => !current);
            }}
          />
          {editingGoal && (
            <Card>
              <CardTitle>แก้ไขเป้าหมายการออม</CardTitle>
              <GoalForm
                goal={goal}
                onCancel={() => setEditingGoal(false)}
                onSaved={() => handleGoalSaved(true)}
              />
            </Card>
          )}
        </>
      )}
      <Card>
        <CardTitle>เพิ่มเงินออม</CardTitle>
        <ProgressForm hasGoal={Boolean(goal)} onSaved={handleProgressSaved} />
      </Card>
    </div>
  );
}

// Whole percent for the ring label. Floor, so it never reads 100% before the goal is met.
export function wholePercent(progress: string, done: boolean): string {
  if (done) return "100";
  const value = Number(progress);
  return String(Number.isFinite(value) ? Math.min(99, Math.max(0, Math.floor(value))) : 0);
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
  if (months <= 1) return `ต้องออมอีก ${baht(goal.remaining_baht)} ก่อนถึงกำหนด`;
  return `ออมเดือนละ ${baht(fromSatang(Math.ceil(remaining / months)))} จะถึงเป้าทันกำหนด`;
}

function Goal({
  goal,
  editing,
  onToggleEdit,
}: {
  goal: SavingsGoal;
  editing: boolean;
  onToggleEdit: () => void;
}) {
  // Ring geometry only; every visible number is the exact string from the API.
  const ratio = Math.min(100, Math.max(0, Number(goal.progress_percent))) / 100;
  const done = goal.remaining_baht === "0.00";
  const pace = pacePlan(goal);
  return (
    <Card>
      <CardTitle
        action={(
          <button
            type="button"
            onClick={onToggleEdit}
            className={`${btnSecondary} text-sm`}
          >
            {editing ? "ปิดฟอร์มแก้ไข" : "แก้ไขเป้าหมาย"}
          </button>
        )}
      >
        {goal.title}
      </CardTitle>
      <div className="flex flex-col items-center">
        <div className="relative size-40">
          <svg viewBox="0 0 120 120" className="size-full -rotate-90" aria-hidden="true">
            <circle cx="60" cy="60" r={RADIUS} fill="none" strokeWidth="10" className="stroke-track" />
            <circle
              cx="60"
              cy="60"
              r={RADIUS}
              fill="none"
              strokeWidth="10"
              strokeLinecap="round"
              className={done ? "stroke-income" : "stroke-brand"}
              strokeDasharray={CIRCUMFERENCE}
              strokeDashoffset={CIRCUMFERENCE * (1 - ratio)}
            />
          </svg>
          <div className="absolute inset-0 grid place-content-center text-center">
            <span className="text-2xl font-medium tabular-nums">{wholePercent(goal.progress_percent, done)}%</span>
            <span className="text-sm text-muted">{done ? "ถึงเป้าแล้ว" : "ความคืบหน้า"}</span>
          </div>
        </div>
      </div>
      {/* Ledger rows instead of three tinted tiles: amounts keep their full width at any size. */}
      <dl className="mt-5 divide-y divide-dashed divide-line">
        <div className="flex items-baseline justify-between gap-3 py-2">
          <dt className="text-sm text-muted">ออมแล้ว</dt>
          <dd className="text-lg font-medium tabular-nums">{baht(goal.saved_baht)}</dd>
        </div>
        <div className="flex items-baseline justify-between gap-3 py-2">
          <dt className="text-sm text-muted">เป้าหมาย</dt>
          <dd className="tabular-nums">{baht(goal.target_baht)}</dd>
        </div>
        <div className="flex items-baseline justify-between gap-3 py-2">
          <dt className="text-sm text-muted">เหลือ</dt>
          <dd className="tabular-nums">{baht(goal.remaining_baht)}</dd>
        </div>
      </dl>
      {goal.deadline && <p className="mt-2 text-sm text-muted">กำหนด {calendarDate(goal.deadline)}</p>}
      {pace && <p className="mt-1 text-sm font-medium text-ink">{pace}</p>}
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
          <label htmlFor={ids.deadline} className="text-sm text-muted">วันครบกำหนด (ไม่ใส่ก็ได้)</label>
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
          {goal ? "บันทึกเป้าหมาย" : "ตั้งเป้าหมาย"}
        </button>
      </div>
    </form>
  );
}

function ProgressForm({ hasGoal, onSaved }: { hasGoal: boolean; onSaved: () => void }) {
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
        ยอดออมแยกจากรายรับรายจ่ายของเดือน ทำที่นี่ได้ทันทีหรือพิมพ์ <span className="font-medium text-ink">“ออม 100”</span> ในแชต
      </p>
      {!hasGoal && (
        <p className="text-sm text-muted">
          ตั้งเป้าหมายการออมด้านบนก่อน จึงจะเพิ่มเงินออมได้
        </p>
      )}
      <div>
        <label htmlFor={amountId} className="text-sm text-muted">จำนวนเงินที่ต้องการออม (บาท)</label>
        <input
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
        เพิ่มเงินออม
      </button>
    </form>
  );
}
