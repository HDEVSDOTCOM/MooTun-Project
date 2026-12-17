import { useEffect, useId, useRef, useState, type CSSProperties, type FormEvent, type Ref, type RefObject } from "react";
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
import pigCelebrate from "../assets/pig-celebrate.webp";
import pigSavings from "../assets/pig-savings.webp";
import { Amount, amountRem } from "../components/Amount";
import { EmptyState } from "../components/EmptyState";
import { HeroCard, InsetTile } from "../components/HeroCard";
import {
  CONFLICT_HINT,
  FALLBACK_FIELD_HINT,
  FieldHint,
  refusal,
  useShowRefusal,
  type FieldError,
} from "../components/TransactionSheetFields";
import { btnPrimary, btnSecondary, Card, CardTitle, InlineError, inputBase, noticeGood, Skeleton } from "../components/ui";
import { bangkokToday } from "../components/TransactionSheetFields";
import { baht, calendarDate, fromSatang, toSatang } from "../money";
import { useMe, useSession } from "../session";
import { useDataVersion } from "../data_version";
import { useGoalGrowth } from "../goal_growth";

const MAX_SAVINGS_TITLE = 200;
const MAX_TRIES = 21; // webapp_edit.MAX_REPLACED_REQUESTS, and the one being sent.
const TILE_AMOUNT = "1.25rem, max(16cqi, 1rem)"; // As on สรุป.

export function Savings() {
  const { data, error, loading, refreshing, retry } = useMe<SavingsData>("/api/me/savings", useDataVersion());
  const [editingGoal, setEditingGoal] = useState(false);
  const [goalMessage, setGoalMessage] = useState<string | null>(null);
  const [progressSaved, setProgressSaved] = useState(false);
  const goal = data?.goal ?? null;
  const editButton = useRef<HTMLButtonElement>(null);
  // The next read of the goal answers an amount saved here: its bar may show the step.
  const justSaved = useRef(false);

  const closeGoalForm = () => {
    setEditingGoal(false);
    editButton.current?.focus({ preventScroll: true }); // What had the focus leaves with the form.
  };

  const handleGoalSaved = (isUpdate: boolean) => {
    closeGoalForm();
    setProgressSaved(false);
    setGoalMessage(isUpdate ? "อัปเดตเป้าหมายการออมเรียบร้อยแล้ว" : "ตั้งเป้าหมายการออมเรียบร้อยแล้ว");
    retry();
  };

  const handleProgressSaved = (saved: SavingsGoal | null) => {
    justSaved.current = true;
    // On its way before the goal is read again, so the pig is there when the bar gets to the end.
    if (saved && isDone(saved)) new Image().src = pigCelebrate;
    // A goal notice above the form stays: taking it away would move the button just tapped.
    setProgressSaved(true);
    retry();
  };

  // The goal forms wait while the goal is read again: they send it whole, and the old values would
  // undo the change just saved.
  return (
    <div className="space-y-6">
      {loading && <Skeleton className="h-[23.5rem] rounded-3xl" />}
      {error && <InlineError onRetry={retry} />}
      {data && !goal && (
        <Card>
          <CardTitle>เป้าหมายการออม</CardTitle>
          <EmptyState pig={pigSavings} title="ยังไม่มีเป้าหมาย" hint="กรุณาตั้งเป้าหมายแรกด้านล่าง" />
          <div className="mt-2" inert={refreshing}>
            <GoalForm goal={null} onSaved={() => handleGoalSaved(false)} />
          </div>
          <p className="mt-3 text-sm text-muted">
            หรือพิมพ์ <span className="font-medium text-ink">“ตั้งเป้า 1500 ซื้อหนังสือ”</span> ในแชต
          </p>
        </Card>
      )}
      {goal && (
        <Goal
          goal={goal}
          busy={refreshing}
          editing={editingGoal}
          editButton={editButton}
          justSaved={justSaved}
          onToggleEdit={() => {
            setGoalMessage(null);
            setProgressSaved(false);
            setEditingGoal((current) => !current);
          }}
        />
      )}
      {/* Below the goal, where its form was: a notice never moves the goal. */}
      {goalMessage && (
        <div role="status" className={noticeGood}>
          {goalMessage}
        </div>
      )}
      {goal && editingGoal && (
        <Card>
          <CardTitle>แก้ไขเป้าหมายการออม</CardTitle>
          <div inert={refreshing}>
            <GoalForm goal={goal} onCancel={closeGoalForm} onSaved={() => handleGoalSaved(true)} />
          </div>
        </Card>
      )}
      {/* Hidden, not removed, while there is no goal or the goal is edited, so the page has one main
          button: in-flight progress and its retry ID outlive that, and a reload of the resource. */}
      <div hidden={!goal || editingGoal}>
        <Card>
          <CardTitle>เพิ่มเงินออม</CardTitle>
          <ProgressForm hasGoal={Boolean(goal)} saved={progressSaved} onEdit={() => setProgressSaved(false)} onSaved={handleProgressSaved} />
        </Card>
      </div>
    </div>
  );
}

function isDone(goal: SavingsGoal): boolean {
  return goal.remaining_baht === "0.00";
}

// Ten thousand steps for the bar. Floor so the display never rounds up to 100%.
// Savings can be stored up to BIGINT satang, so parse the exact decimal strings as BigInts.
function goalProgress(goal: SavingsGoal): bigint {
  if (isDone(goal)) return 10_000n;
  const saved = BigInt(goal.saved_baht.replace(".", ""));
  const target = BigInt(goal.target_baht.replace(".", ""));
  return saved * 10_000n / target;
}

// What it takes to meet the deadline: the rest split over the months left, this one included.
// A deadline in April leaves December to March; rounded up to the satang so it is enough.
export function pacePlan(goal: SavingsGoal, today = bangkokToday()): string | null {
  if (!goal.deadline || isDone(goal)) return null;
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
  editButton,
  justSaved,
  onToggleEdit,
}: {
  goal: SavingsGoal;
  busy: boolean;
  editing: boolean;
  editButton: Ref<HTMLButtonElement>;
  justSaved: RefObject<boolean>;
  onToggleEdit: () => void;
}) {
  const done = isDone(goal);
  const progress = goalProgress(goal);
  const { bar, reached } = useGoalGrowth(goal, Number(progress), justSaved);
  const today = bangkokToday();
  const pace = pacePlan(goal, today);
  const overdue = !done && goal.deadline !== null && goal.deadline < today;
  const room = Math.max(amountRem(goal.remaining_baht, "total"), amountRem(goal.target_baht, "total"));
  return (
    <HeroCard tab="savings" busy={busy}>
      <div className="flex items-start justify-between gap-3">
        {/* Up to 200 characters: the rest of a very long name is in the goal's form. */}
        <h2 className="line-clamp-3 min-w-0 wrap-anywhere text-lg font-semibold">{goal.title}</h2>
        <span className="relative -mt-1 -mr-1 -mb-6 size-[68px] shrink-0 select-none">
          {/* A reached goal has the celebrating pig. It arrives once, when the bar has filled up. */}
          <img src={done && reached !== "soon" ? pigCelebrate : pigSavings} alt="" width={68} height={68}
            className={reached === "now" ? "pig-arrive" : undefined} />
          {reached === "now" && <img src={pigSavings} alt="" width={68} height={68} className="fade-away absolute inset-0" />}
        </span>
      </div>

      <dl>
        <dt className="text-sm">ออมแล้ว</dt>
        <dd className="@container">
          <Amount kind="total" value={goal.saved_baht} fit="2.25rem, max(11cqi, 1.75rem)" className="inline-block leading-[1.5]" />
        </dd>
      </dl>

      <div className="mt-1 mb-1.5 flex flex-wrap items-baseline justify-between gap-x-3 text-sm">
        <span className="text-base font-bold tabular-nums">{String(progress / 100n)}%</span>
        <span>{goal.deadline ? `กำหนด ${calendarDate(goal.deadline)}` : "ไม่มีกำหนด"}</span>
      </div>
      {/* Numeric attribute only: native progress is styled through theme tokens, not inline CSS. */}
      <progress ref={bar} className="savings-progress" aria-label="ความคืบหน้าเป้าหมายการออม"
        aria-valuetext={`${String(progress / 100n)}%`} max={10_000} value={Number(progress)} />

      {/* Side by side while both amounts fit, like the tiles on สรุป. */}
      <dl className="mt-4 grid grid-cols-[repeat(auto-fit,minmax(min(100%,var(--tile)),1fr))] gap-2"
        style={{ "--tile": `${room + 1.25}rem` } as CSSProperties}>
        <InsetTile>
          <dt className="text-sm">เหลือ</dt>
          <dd><Amount kind="total" value={goal.remaining_baht} fit={TILE_AMOUNT} /></dd>
        </InsetTile>
        <InsetTile>
          <dt className="text-sm">ยอดเป้าหมาย</dt>
          <dd><Amount kind="total" value={goal.target_baht} fit={TILE_AMOUNT} /></dd>
        </InsetTile>
      </dl>

      {(done || pace) && (
        <p className={`mt-3 text-sm font-medium ${overdue ? "rounded-xl bg-expense-soft px-3 py-2 text-negative" : ""}`}>
          {done ? "ถึงเป้าหมายแล้ว" : pace}
        </p>
      )}

      <button ref={editButton} type="button" onClick={onToggleEdit} aria-expanded={editing}
        className="-mx-2 -mb-2 mt-1 min-h-11 rounded-lg px-2 text-sm font-semibold underline underline-offset-4 transition-colors duration-100 active:bg-on-hero-savings/10">
        {editing ? "ปิดฟอร์มแก้ไข" : "แก้ไขเป้าหมาย"}
      </button>
    </HeroCard>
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
  const form = useRef<HTMLFormElement>(null);
  useShowRefusal(form, fieldError);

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
    <form ref={form} onSubmit={(event) => void submit(event)} noValidate className="space-y-4">
      <div>
        <label htmlFor={ids.title} className="text-sm text-muted">ชื่อเป้าหมาย</label>
        <input
          {...refusal(ids.title, messageFor("title"))}
          value={title}
          maxLength={MAX_SAVINGS_TITLE}
          placeholder="เช่น ซื้อหนังสือ ทริปญี่ปุ่น"
          onChange={(event) => {
            setTitle(event.target.value);
            if (fieldError?.field === "title") setFieldError(null);
          }}
          className={`mt-1 ${input}${invalid("title")}`}
        />
        <FieldHint id={`${ids.title}-hint`} message={messageFor("title")} />
      </div>

      <div>
        <label htmlFor={ids.target} className="text-sm text-muted">ยอดเป้าหมาย (บาท)</label>
        <input
          {...refusal(ids.target, messageFor("target_baht"))}
          inputMode="decimal"
          autoComplete="off"
          value={target}
          placeholder="เช่น 1,500 หรือ 1500.00"
          onChange={(event) => {
            setTarget(event.target.value);
            if (fieldError?.field === "target_baht") setFieldError(null);
          }}
          className={`mt-1 ${input}${invalid("target_baht")}`}
        />
        <FieldHint id={`${ids.target}-hint`} message={messageFor("target_baht")} />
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
            {...refusal(ids.deadline, messageFor("deadline"))}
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
            className="absolute inset-0 block h-full w-full min-w-0 appearance-none opacity-0"
          />
        </div>
        <FieldHint id={`${ids.deadline}-hint`} message={messageFor("deadline")} />
      </div>

      {errorMessage !== null && <InlineError message={errorMessage || undefined} />}

      <div className="flex flex-wrap gap-3 pt-1">
        {onCancel && (
          <button
            type="button"
            disabled={sending}
            onClick={onCancel}
            className={`${btnSecondary} flex-[1_1_auto]`}
          >
            ยกเลิก
          </button>
        )}
        <button
          type="submit"
          disabled={sending}
          className={`${btnPrimary} flex-[2_1_auto]`}
        >
          {sending ? "กำลังบันทึก…" : goal ? "บันทึกเป้าหมาย" : "ตั้งเป้าหมาย"}
        </button>
      </div>
    </form>
  );
}

function ProgressForm({ hasGoal, saved, onEdit, onSaved }: {
  hasGoal: boolean;
  saved: boolean;
  onEdit: () => void;
  onSaved: (goal: SavingsGoal | null) => void;
}) {
  const { token, requireAuth } = useSession();
  const amountId = useId();
  const [amount, setAmount] = useState("");
  const [sending, setSending] = useState(false);
  const [fieldError, setFieldError] = useState<FieldError | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const busy = useRef(false);
  // The tries of this entry without a good answer, newest first; any of them may have counted. The
  // same amount goes again with its own id, another one replaces them all.
  const tries = useRef<{ amount: string; id: string }[]>([]);
  const amountError = fieldError?.field === "amount_baht" ? fieldError.message : null;
  const form = useRef<HTMLFormElement>(null);
  useShowRefusal(form, fieldError);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!hasGoal || !token || busy.current) return;
    setErrorMessage(null);

    const normalized = normalizeAmount(amount);
    if (!normalized.ok) {
      setFieldError({ field: "amount_baht", message: normalized.error });
      return;
    }

    if (tries.current[0]?.amount !== normalized.value) {
      tries.current = [{ amount: normalized.value, id: createRequestId() }, ...tries.current].slice(0, MAX_TRIES);
    }
    const [current, ...earlier] = tries.current;
    const body: SavingsProgressBody = {
      request_id: current.id,
      amount_baht: current.amount,
      ...(earlier.length > 0 && { replaces: earlier.map(({ id }) => id) }),
    };

    busy.current = true;
    setSending(true);
    setFieldError(null);
    try {
      const updated = await sendMe<SavingsData>("POST", "/api/me/savings/progress", token, body);
      if (!updated) throw new ApiError(500, "DATA_UNAVAILABLE");
      tries.current = [];
      busy.current = false;
      setSending(false);
      setAmount("");
      onSaved(updated.goal);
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
    <form ref={form} onSubmit={(event) => void submit(event)} noValidate className="space-y-3">
      {/* The notice takes the place of this note, so the button just tapped stays where it was. */}
      <div className="grid *:col-start-1 *:row-start-1">
        <p className={`text-sm text-muted ${saved ? "invisible" : ""}`}>ยอดออมแยกจากรายรับรายจ่ายของเดือน</p>
        {saved && <div role="status" className={`-my-2 self-center ${noticeGood}`}>เพิ่มเงินออมเรียบร้อยแล้ว</div>}
      </div>
      <div>
        <label htmlFor={amountId} className="text-sm text-muted">จำนวนเงินที่ต้องการออม (บาท)</label>
        <input
          {...refusal(amountId, amountError)}
          inputMode="decimal"
          autoComplete="off"
          disabled={!hasGoal || sending}
          value={amount}
          placeholder="เช่น 100 หรือ 1,200.50"
          onChange={(event) => {
            setAmount(event.target.value);
            onEdit();
            if (fieldError?.field === "amount_baht") setFieldError(null);
          }}
          className={`mt-1 ${inputBase}${fieldError?.field === "amount_baht" ? " border-negative" : ""}`}
        />
        <FieldHint id={`${amountId}-hint`} message={amountError} />
      </div>

      {errorMessage !== null && <InlineError message={errorMessage || undefined} />}

      <button
        type="submit"
        disabled={!hasGoal || sending}
        className={`${btnPrimary} w-full`}
      >
        {sending ? "กำลังบันทึก…" : "เพิ่มเงินออม"}
      </button>
      <p className="text-sm text-muted">
        หรือพิมพ์ <span className="font-medium text-ink">“ออม 100”</span> ในแชต
      </p>
    </form>
  );
}
