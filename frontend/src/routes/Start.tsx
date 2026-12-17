import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { ACCOUNTS_PATH, useAccountChoices } from "../accounts";
import { normalizeAmount } from "../amount";
import {
  ApiError, createRequestId, sendMe,
  type AiConsent, type Onboarding, type OnboardingSource, type Savings, type WriteBody, type WriteMethod,
} from "../api";
import pigAi from "../assets/pig-ai.webp";
import pigAsk from "../assets/pig-ask.webp";
import pigReady from "../assets/pig-ready.webp";
import pigSavings from "../assets/pig-savings.webp";
import pigSummary from "../assets/pig-summary.webp";
import pigWave from "../assets/pig-wave.webp";
import { useCategories, useRefreshCategories } from "../categories";
import { CategoryStep, Chips, GoalTitle, hiddenNames, MoneyField, type HiddenNames } from "../components/StartSteps";
import { FieldHint, useShowRefusal } from "../components/TransactionSheetFields";
import { btnGhost, btnPrimary, InlineError, Skeleton } from "../components/ui";
import { previewMode } from "../dev/mode";
import { canSendToChat, closeWindow, sendChatMessage } from "../liff";
import { baht } from "../money";
import { useMe, useSession } from "../session";

// Posted to the chat as the user when the page is finished. Must match app.START_RECEIPT.
export const START_RECEIPT = "ตั้งค่าหมูตุ๋นเสร็จแล้ว";
const MAX_SAVINGS_TITLE = 200;

const STEPS = ["categories", "money", "goal", "ai", "source", "done"] as const;
type Step = (typeof STEPS)[number];
type Question = Exclude<Step, "done">;

const PAGES: Record<Step, { title: string; text: string; pig: string }> = {
  categories: { title: "หมวดหมู่ที่ใช้บ่อย", text: "เลือกหมวดหมู่ที่ต้องการให้แสดงเมื่อเพิ่มรายการใน Mini\u00a0App", pig: pigWave },
  money: { title: "ขณะนี้มีเงินเท่าใด", text: "ระบบจะใช้เป็นยอดเริ่มต้นของบัญชีหลัก", pig: pigSummary },
  goal: { title: "เป้าหมายการออมแรก", text: "ตั้งชื่อและยอดเงินที่ต้องการออม", pig: pigSavings },
  ai: { title: "ต้องการให้ AI ช่วยอ่านข้อความหรือไม่", text: "", pig: pigAi },
  source: { title: "รู้จักหมูตุ๋นจากช่องทางใด", text: "กรุณาเลือก 1 ช่องทาง", pig: pigAsk },
  done: { title: "พร้อมใช้งานแล้ว", text: "พิมพ์ “ข้าว 50” ในแชตเพื่อเริ่มบันทึก", pig: pigReady },
};

// Must match ONBOARDING_SOURCES in webapp_edit.py.
export const SOURCES: readonly { value: OnboardingSource; label: string }[] = [
  { value: "friend", label: "เพื่อนแนะนำ" },
  { value: "school", label: "สถานศึกษา" },
  { value: "tiktok", label: "TikTok" },
  { value: "instagram", label: "Instagram" },
  { value: "facebook", label: "Facebook" },
  { value: "youtube", label: "YouTube" },
  { value: "line_search", label: "ค้นหาใน LINE" },
  { value: "other", label: "อื่นๆ" },
];

interface Answers {
  categories: HiddenNames;
  money: string;
  goal: { title: string; target: string };
  ai: boolean | null;
  source: OnboardingSource | null;
}

// Hiding the app drops every rendered value (session.tsx), which unmounts this page: checking a
// bank app in the middle of step 2 must not lose what was typed. Kept in memory only.
let drafts: Partial<Answers> = {};

export function forgetStart(): void {
  drafts = {};
  remember(null);
}

// Only the name of the step, so closing the Mini App and opening it again continues there.
const STORAGE_KEY = "mootun:start-step";
const preview = import.meta.env.DEV && previewMode;

function remember(step: Step | null): void {
  if (preview) return;
  try {
    if (step) window.localStorage.setItem(STORAGE_KEY, step);
    else window.localStorage.removeItem(STORAGE_KEY);
  } catch {
    // Storage may be blocked in a WebView; the page then starts from the first step.
  }
}

function remembered(): Step {
  try {
    const value = preview ? null : window.localStorage.getItem(STORAGE_KEY);
    return STEPS.find((step) => step === value) ?? "categories";
  } catch {
    return "categories";
  }
}

// "2500.00" is how the API spells what the user typed as 2500.
const typed = (value: string) => value.replace(/\.00$/, "");

export function Start() {
  const onboarding = useMe<Onboarding>("/api/me/onboarding");
  if (onboarding.error) return <InlineError onRetry={onboarding.retry} />;
  if (!onboarding.data) {
    return (
      <div className="space-y-6" aria-busy="true">
        <Skeleton className="h-2" /><Skeleton className="h-28" /><Skeleton className="h-64" />
      </div>
    );
  }
  return <Wizard onboarding={onboarding.data} />;
}

function Wizard({ onboarding }: { onboarding: Onboarding }) {
  const { token, requireAuth } = useSession();
  const navigate = useNavigate();
  const refreshCategories = useRefreshCategories();
  const categories = useCategories();
  const accounts = useAccountChoices();
  const savings = useMe<Savings>("/api/me/savings");
  const consent = useMe<AiConsent>(onboarding.ai_available ? "/api/me/ai-consent" : null);

  const steps = STEPS.filter((step) => step !== "ai" || onboarding.ai_available);
  const [step, setStep] = useState<Step>(() => {
    const last = remembered();
    // The AI step can be gone since the last visit.
    return last === "ai" && !onboarding.ai_available ? "source" : last;
  });
  const [draft, setDraft] = useState<Partial<Answers>>(drafts);
  const [saved, setSaved] = useState<Partial<Answers>>({});
  const [hint, setHint] = useState<{ field: string; message: string } | null>(null);
  const [failed, setFailed] = useState(false);
  const [sending, setSending] = useState(false);
  const busy = useRef(false);
  const completion = useRef<{ source: OnboardingSource | null; id: string } | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const shown = useRef(step);
  const form = useRef<HTMLFormElement>(null);
  useShowRefusal(form, hint);

  useEffect(() => {
    remember(step);
    // Not for the step the page opened on: that one is already at the top.
    if (shown.current === step) return;
    shown.current = step;
    window.scrollTo?.({ top: 0 });
    heading.current?.focus({ preventScroll: true });
  }, [step]);

  const main = accounts.data?.items?.find((item) => item.is_main);
  const goal = savings.data?.goal;
  const opening = main ? typed(main.opening_balance_baht) : "";
  const answers: Answers = {
    categories: draft.categories ?? saved.categories ?? hiddenNames(categories.data),
    // An untouched account is at 0 too: leave the field empty for a new user to fill in.
    money: draft.money ?? saved.money ?? (opening === "0" && !onboarding.completed ? "" : opening),
    goal: draft.goal ?? saved.goal ?? { title: goal?.title ?? "", target: typed(goal?.target_baht ?? "") },
    ai: draft.ai ?? saved.ai ?? consent.data?.consented ?? null,
    source: draft.source ?? saved.source ?? onboarding.source,
  };
  // What a step needs before it can be answered; skipping never waits for it.
  const reads = { categories, money: accounts, goal: savings, ai: consent, source: null, done: null };
  const read = reads[step];
  const ready = !read || read.data !== null;

  const write = async (method: WriteMethod, path: string, body: WriteBody): Promise<void> => {
    // Preview is read-only: its steps only move on.
    if (!preview && token) await sendMe<unknown>(method, path, token, body);
  };

  const clearErrors = () => {
    setHint(null);
    setFailed(false);
  };
  const change = (next: Partial<Answers>) => {
    drafts = { ...drafts, ...next };
    setDraft(drafts);
    clearErrors();
  };
  const dropDraft = (question: Question) => {
    drafts = { ...drafts, [question]: undefined };
    setDraft(drafts);
  };
  const go = (by: 1 | -1) => {
    clearErrors();
    setStep(steps[steps.indexOf(step) + by]);
  };

  // The same answer keeps its request_id, so finishing after step 5 replays instead of repeating.
  const complete = async (source: OnboardingSource | null) => {
    if (!completion.current || completion.current.source !== source) {
      completion.current = { source, id: createRequestId() };
    }
    await write("POST", "/api/me/onboarding/complete", { request_id: completion.current.id, source });
  };

  // Validates the step and saves it if it changed; false when the user has something to fix.
  const save = async (question: Question): Promise<boolean> => {
    const refuse = (field: string, message: string) => {
      setHint({ field, message });
      return false;
    };
    const sent = draft[question];
    const changed = sent !== undefined;
    // The balance as it was saved is not asked about again: it may be below zero, which only the
    // accounts sheet can set.
    if (question === "money" && !changed && answers.money) return true;
    if (question === "categories") {
      if (changed) {
        await write("PUT", "/api/me/category-visibility", {
          expense_hidden: answers.categories.expense, income_hidden: answers.categories.income,
        });
        refreshCategories();
      }
    } else if (question === "money") {
      const amount = normalizeAmount(answers.money, true);
      if (!amount.ok) return refuse("money", amount.error);
      if (amount.value.startsWith("-")) return refuse("money", "ยอดเงินต้องไม่น้อยกว่า 0 บาท");
      if (changed && main) {
        await write("PATCH", `${ACCOUNTS_PATH}/main`, {
          name: main.name, kind: main.kind, icon: main.icon, hue: main.hue, opening_balance_baht: amount.value,
        });
        accounts.retry(); // The note beside the field shows the current balance.
      }
    } else if (question === "goal") {
      const title = answers.goal.title.trim();
      if (!title) return refuse("title", "กรุณากรอกชื่อเป้าหมายการออม");
      if (title.length > MAX_SAVINGS_TITLE) return refuse("title", `ชื่อเป้าหมายต้องไม่เกิน ${MAX_SAVINGS_TITLE} ตัวอักษร`);
      const target = normalizeAmount(answers.goal.target);
      if (!target.ok) return refuse("target_baht", target.error);
      // A goal set earlier keeps its deadline, which this page does not ask about.
      if (changed) await write("PUT", "/api/me/savings", { title, target_baht: target.value, deadline: goal?.deadline ?? null });
    } else if (question === "ai") {
      if (answers.ai === null) return refuse("ai", "กรุณาเลือก 1 ข้อ หรือกดข้าม");
      if (changed) await write("PUT", "/api/me/ai-consent", { consented: answers.ai });
    } else {
      if (!answers.source) return refuse("source", "กรุณาเลือก 1 ช่องทาง หรือกดข้าม");
      if (changed) await complete(answers.source);
    }
    if (changed) {
      setSaved((current) => ({ ...current, [question]: answers[question] }));
      // The app may have been hidden and the answer changed again while this was on its way.
      if (drafts[question] === sent) dropDraft(question);
    }
    return true;
  };

  const run = async (action: () => Promise<void>) => {
    if (busy.current) return;
    busy.current = true;
    setSending(true);
    clearErrors();
    try {
      await action();
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) requireAuth();
      else if (error instanceof ApiError && error.field && error.detail) {
        setHint({ field: error.field === "opening_balance_baht" ? "money" : error.field, message: error.detail });
      } else setFailed(true);
    } finally {
      busy.current = false;
      setSending(false);
    }
  };

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (step !== "done") {
      if (ready) void run(async () => { if (await save(step)) go(1); });
      return;
    }
    void run(async () => {
      await complete(saved.source ?? onboarding.source);
      const sent = await sendChatMessage(START_RECEIPT);
      forgetStart();
      // Outside LINE, or without the chat_message.write scope, there is no chat to go back to.
      if (sent) closeWindow();
      else navigate("/summary", { replace: true });
    });
  };
  const skip = () => {
    if (busy.current || step === "done") return;
    dropDraft(step);
    go(1);
  };

  const page = PAGES[step];
  const number = steps.indexOf(step) + 1;
  const total = steps.length - 1;
  const message = (field: string) => (hint?.field === field ? hint.message : null);
  // A refusal about a value without an input here, such as a category that cannot be hidden.
  const other = hint && !["money", "title", "target_baht", "ai", "source"].includes(hint.field) ? hint.message : null;

  let body: ReactNode = null;
  if (read?.error) {
    body = <InlineError onRetry={read.retry} />;
  } else if (!ready) {
    body = (
      <div className="space-y-3" aria-busy="true">
        <Skeleton className="h-14" /><Skeleton className="h-14" /><Skeleton className="h-14" />
      </div>
    );
  } else if (step === "categories" && categories.data) {
    body = (
      <CategoryStep data={categories.data} hidden={answers.categories}
        onChange={(next) => change({ categories: next })} />
    );
  } else if (step === "money") {
    // With transactions already recorded, the opening balance is not today's balance.
    const moved = main !== undefined && main.balance_baht !== main.opening_balance_baht;
    body = (
      <MoneyField label={moved ? "ยอดเงินก่อนรายการแรก (บาท)" : "ยอดเงิน (บาท)"} value={answers.money}
        error={message("money")} onChange={(money) => change({ money })}
        note={moved ? `ระบบจะนำรายการที่บันทึกไว้มารวมให้ ยอดคงเหลือในระบบขณะนี้ ${baht(main.balance_baht)}` : undefined} />
    );
  } else if (step === "goal") {
    body = (
      <div className="space-y-5">
        <GoalTitle value={answers.goal.title} error={message("title")} maxLength={MAX_SAVINGS_TITLE}
          onChange={(title) => change({ goal: { ...answers.goal, title } })} />
        <MoneyField label="ยอดเป้าหมาย (บาท)" value={answers.goal.target} error={message("target_baht")}
          onChange={(target) => change({ goal: { ...answers.goal, target } })} />
      </div>
    );
  } else if (step === "ai" && consent.data) {
    body = (
      <>
        <p className="text-sm text-ink-2">
          เมื่อระบบไม่สามารถอ่านข้อความบันทึกรายการได้ ระบบจะส่งข้อความนั้น วันที่ปัจจุบัน ชื่อหมวดหมู่และชื่อบัญชีให้บริการ AI ภายนอก (ผ่าน API)
          โดยไม่ส่ง LINE user ID และไม่บันทึกจนกว่าคุณจะกดบันทึก
        </p>
        {consent.data.notice && <p className="mt-3 text-sm font-semibold">{consent.data.notice}</p>}
        {consent.data.provider && <p className="mt-3 text-xs text-muted">ผู้ให้บริการ: {consent.data.provider}</p>}
        <Chips label={page.title} value={answers.ai === null ? null : answers.ai ? "yes" : "no"}
          options={[{ value: "yes", label: "ยินยอม" }, { value: "no", label: "ไม่ใช้งาน" }]}
          onChange={(value) => change({ ai: value === "yes" })} className="mt-5" />
        {/* The margin keeps the message clear of the buttons stuck to the bottom of the page. */}
        <div className="*:scroll-mb-40"><FieldHint message={message("ai")} /></div>
      </>
    );
  } else if (step === "source") {
    body = (
      <>
        <Chips label={page.title} value={answers.source} options={SOURCES} onChange={(source) => change({ source })} />
        <div className="*:scroll-mb-40"><FieldHint message={message("source")} /></div>
      </>
    );
  }

  return (
    <form ref={form} onSubmit={submit} noValidate className="flex flex-1 flex-col">
      <div className="flex gap-1.5" role="progressbar" aria-label="ความคืบหน้าการตั้งค่า"
        aria-valuemin={0} aria-valuemax={total} aria-valuenow={Math.min(number, total)}
        aria-valuetext={step === "done" ? "เสร็จแล้ว" : `ขั้นที่ ${number} จาก ${total}`}>
        {steps.slice(0, total).map((name, index) => (
          <span key={name} className={`h-1.5 flex-1 rounded-full transition-colors duration-300 ${index < number ? "bg-brand" : "bg-track"}`} />
        ))}
      </div>
      <div className="mt-1 flex min-h-11 items-center justify-between text-sm text-muted">
        {number > 1 ? (
          <button type="button" onClick={() => go(-1)} disabled={sending}
            className="-ms-2 inline-flex min-h-11 items-center gap-1 rounded-lg px-2 text-ink-2">
            <svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.5"
              strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M10 4 6 8l4 4" /></svg>
            ย้อนกลับ
          </button>
        ) : <span />}
        {step !== "done" && <span aria-hidden="true" className="tabular-nums">{number}/{total}</span>}
      </div>

      {step === "done" ? (
        <div key={step} className="rise flex flex-1 flex-col items-center justify-center pb-6 text-center">
          <img src={page.pig} alt="" width={176} height={176} className="size-[min(11rem,55vw)] select-none" />
          <h1 ref={heading} tabIndex={-1} className="mt-5 text-2xl font-semibold text-balance text-brand outline-none!">{page.title}</h1>
          <p className="mt-1 text-ink-2">{page.text}</p>
        </div>
      ) : (
        <div key={step} className="rise flex-1 pb-6">
          <div className="mb-5 flex flex-wrap items-end justify-between gap-x-3 border-b border-line">
            <div className="min-w-0 flex-[1_1_8rem] pb-4">
              <h1 ref={heading} tabIndex={-1} className="text-xl font-semibold text-balance text-brand outline-none!">{page.title}</h1>
              {page.text && <p className="mt-1 text-sm text-ink-2">{page.text}</p>}
            </div>
            <img src={page.pig} alt="" width={96} height={96} className="ms-auto size-[min(6rem,30vw)] shrink-0 select-none" />
          </div>
          <fieldset disabled={sending} className="min-w-0">{body}</fieldset>
        </div>
      )}

      {/* The fade tells that the list goes on under the buttons. */}
      <div className="sticky bottom-0 -mx-gutter space-y-1 bg-canvas px-gutter pt-2 before:pointer-events-none before:absolute before:inset-x-0 before:-top-6 before:h-6 before:bg-linear-to-t before:from-canvas before:to-transparent pb-[max(0.75rem,env(safe-area-inset-bottom))]">
        {(failed || other) && <div className="pb-2"><InlineError message={other ?? "บันทึกไม่สำเร็จ กรุณาลองอีกครั้ง"} /></div>}
        <button type="submit" disabled={sending || !ready} className={`${btnPrimary} min-h-12 w-full`}>
          {sending ? "กำลังบันทึก…" : step !== "done" ? "ถัดไป" : canSendToChat() ? "บันทึกในแชต" : "ไปหน้าสรุป"}
        </button>
        {step !== "done" && (
          <button type="button" onClick={skip} disabled={sending} className={`${btnGhost} w-full`}>ข้าม</button>
        )}
      </div>
    </form>
  );
}
