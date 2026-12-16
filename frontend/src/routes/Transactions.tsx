import { useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useAddSheet } from "../add_sheet";
import { transactionAccountRoute, useAccounts } from "../accounts";
import type { CategoryTotals, MonthTransactions, TransactionItem } from "../api";
import { parseCalendarLink } from "../calendar";
import { Amount } from "../components/Amount";
import { EditSheet, rememberedEdit } from "../components/EditSheet";
import { EmptyState } from "../components/EmptyState";
import { MonthPicker } from "../components/MonthPicker";
import { TransactionRow, transactionKey } from "../components/TransactionRow";
import { bangkokToday } from "../components/TransactionSheetFields";
import { btnPrimary, Card, InlineError, Segmented, SkeletonRows, SkeletonText, transactionEntryOptions } from "../components/ui";
import { useBumpDataVersion, useDataVersion } from "../data_version";
import { bangkokMonth, dayLabel, fromSatang, monthParam, toSatang, type YearMonth } from "../money";
import { useKept, useScrollTarget } from "../scroll";
import { useMe, useSession } from "../session";

type Filter = "all" | TransactionItem["transaction_type"];

const FILTERS = [
  { value: "all", label: "ทั้งหมด" },
  ...transactionEntryOptions,
] as const;

// Items arrive newest first; keep that order while grouping by calendar day.
export function groupByDay(items: TransactionItem[]): [string, TransactionItem[]][] {
  const groups: [string, TransactionItem[]][] = [];
  for (const item of items) {
    const last = groups[groups.length - 1];
    if (last && last[0] === item.occurred_on) last[1].push(item);
    else groups.push([item.occurred_on, [item]]);
  }
  return groups;
}

// A day's spending and income, summed in exact satang. Null when the day has none of that kind.
export function dayTotals(items: TransactionItem[]): { expense: string | null; income: string | null } {
  const sum = (kind: TransactionItem["transaction_type"]) => {
    const rows = items.filter((item) => item.transaction_type === kind);
    return rows.length ? fromSatang(rows.reduce((total, item) => total + toSatang(item.amount_baht), 0)) : null;
  };
  return { expense: sum("expense"), income: sum("income") };
}

// The month's totals come from the category totals API, not from the list: the list stops at
// its limit and follows the filter, the totals never do.
function MonthTotals({ month }: { month: string }) {
  const version = useDataVersion();
  const expense = useMe<CategoryTotals>(`/api/me/analytics/categories?month=${month}&type=expense`, version);
  const income = useMe<CategoryTotals>(`/api/me/analytics/categories?month=${month}&type=income`, version);
  if (expense.error || income.error) return null;
  const amount = (totals: CategoryTotals | null, kind: "expense" | "income") => (
    totals ? <Amount kind={kind} value={totals.total_baht} fit="1rem" /> : <SkeletonText className="w-28" />
  );
  return (
    // Rows, not two columns: a five-digit amount stays whole at 320px. The month is the picker's.
    <dl aria-busy={expense.loading || expense.refreshing || income.loading || income.refreshing || undefined}
      className="rounded-2xl border border-line bg-card px-gutter py-2">
      <div className="@container flex flex-wrap items-baseline justify-between gap-x-3 py-1">
        <dt className="text-sm text-expense-ink">รายจ่าย</dt>
        <dd className="ms-auto">{amount(expense.data, "expense")}</dd>
      </div>
      <div className="@container flex flex-wrap items-baseline justify-between gap-x-3 border-t border-dashed border-line py-1">
        <dt className="text-sm text-income-ink">รายรับ</dt>
        <dd className="ms-auto">{amount(income.data, "income")}</dd>
      </div>
    </dl>
  );
}

const NO_ROWS: Record<Filter, { title: string; hint: string }> = {
  all: { title: "ไม่มีรายการในเดือนนี้", hint: "บันทึกได้ที่นี่ หรือพิมพ์ “ข้าว 50” ในแชต" },
  expense: { title: "ไม่มีรายจ่ายในเดือนนี้", hint: "บันทึกได้ที่นี่ หรือพิมพ์ “ข้าว 50” ในแชต" },
  income: { title: "ไม่มีรายรับในเดือนนี้", hint: "บันทึกได้ที่นี่ หรือพิมพ์ “เงินเดือน 20000” ในแชต" },
  transfer: { title: "ไม่มีรายการโอนในเดือนนี้", hint: "บันทึกได้ที่นี่หรือผ่านแชต" },
};

// The month as it is filtered: the next step records the kind of row being looked for.
function NoRows({ filter }: { filter: Filter }) {
  const { open } = useAddSheet();
  return (
    <EmptyState {...NO_ROWS[filter]}
      action={(
        <button type="button" className={btnPrimary}
          onClick={() => open(filter === "expense" || filter === "income" ? { type: filter } : undefined)}>
          บันทึกรายการ
        </button>
      )} />
  );
}

// ✏️ on a chat card opens /transactions?edit=<id>; anything else is ignored.
const EDIT_ID = /^[0-9]{1,9}$/;

interface Editing {
  id: number;
  fromChat: boolean;
}

export function Transactions() {
  const { summary, refreshSummary } = useSession();
  const bump = useBumpDataVersion();
  const [params, setParams] = useSearchParams();
  const [editing, setEditing] = useState<Editing | null>(() => {
    const edit = params.get("edit");
    // Otherwise reopen a sheet the app was hidden on (the session unmounts every screen then).
    return edit && EDIT_ID.test(edit) ? { id: Number(edit), fromChat: true } : rememberedEdit();
  });
  const requestedDate = params.getAll("date").length === 1 ? params.get("date") : null;
  const linkedMonth = parseCalendarLink(requestedDate);
  const targetDay = linkedMonth ? requestedDate : null;
  const today = bangkokToday();
  const latest = summary ? { yearCe: summary.year_ce, month: summary.month } : bangkokMonth();
  const [pickedMonth, setMonth] = useKept<YearMonth | null>("month", null);
  const month = linkedMonth ?? pickedMonth ?? latest;
  const [pickedFilter, setFilter] = useKept<Filter>("filter", "all");
  const filter = targetDay ? "all" : pickedFilter;
  const clearDate = () => {
    if (!targetDay) return;
    const next = new URLSearchParams(params);
    next.delete("date");
    setParams(next, { replace: true });
  };
  const targetGroup = useRef<HTMLDivElement>(null);
  const type = filter === "all" ? "" : `&type=${filter}`;
  const { data, error, loading, refreshing, retry } = useMe<MonthTransactions>(
    `/api/me/transactions?month=${monthParam(month.yearCe, month.month)}${type}`,
    useDataVersion(),
  );

  // Read once a row names an account, and kept from then on: another month shows the names at once.
  const [named, setNamed] = useState(false);
  if (!named && data?.items.some((item) => item.account_id != null || item.to_account_id != null)) setNamed(true);
  const accounts = useAccounts(named);
  const groups = data ? groupByDay(data.items) : [];
  const hasTarget = targetDay !== null && groups.some(([day]) => day === targetDay);
  useScrollTarget(targetDay, hasTarget, (first) => {
    const group = targetGroup.current;
    if (!group) return;
    if (!first) {
      group.scrollIntoView?.({ block: "start" });
      return;
    }
    group.focus({ preventScroll: true });
    const reduceMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
    group.scrollIntoView?.({ block: "start", behavior: reduceMotion ? "auto" : "smooth" });
  });

  const handleChanged = () => {
    bump();
    refreshSummary?.(); // Not shown here: it saves the สรุป tab from opening on the old totals.
  };

  return (
    <div className="space-y-5">
      <MonthPicker value={month} latest={latest} onChange={(next) => { setMonth(next); clearDate(); }} />
      <MonthTotals month={monthParam(month.yearCe, month.month)} />
      <Segmented label="ประเภทรายการ" value={filter}
        onChange={(next) => { setMonth(month); setFilter(next); clearDate(); }} options={FILTERS} />

      {loading && (
        // Most of a screen, whatever the month holds: the page stays long enough to keep its position.
        <Card busy className="h-[80dvh] overflow-hidden">
          <SkeletonRows rows={12} height="h-[4.1rem]" icon className="divide-y divide-dashed divide-line" />
        </Card>
      )}
      {error && <InlineError onRetry={retry} />}
      {data && data.items.length === 0 && (
        <Card busy={refreshing}>
          <NoRows filter={filter} />
        </Card>
      )}
      {data && targetDay && !hasTarget && (
        <p className="text-sm text-muted">{data.truncated
          ? "ไม่พบรายการของวันที่เลือกในรายการล่าสุดที่แสดง"
          : "ไม่พบรายการของวันที่เลือก"}</p>
      )}
      {groups.length > 0 && (
        <Card busy={refreshing}>
          {/* One card for the month; each day is a group, so the list reads as one ledger. */}
          <div className="-mt-1.5 -mb-3 space-y-4">
            {groups.map(([day, items]) => {
              const totals = dayTotals(items);
              return (
              <div key={day} id={`transactions-${day}`} data-day={day}
                ref={day === targetDay ? targetGroup : undefined} tabIndex={day === targetDay ? -1 : undefined}
                className={`@container scroll-mt-[calc(1rem+env(safe-area-inset-top))] ${day === targetDay ? "-mx-2 rounded-lg bg-brand-soft px-2 ring-2 ring-brand-soft" : ""}`}>
                {/* Stays at the top while its own day scrolls. It is in the flow of its day, so a day
                    brought into view starts with it, and no row of that day is behind it. */}
                <div className={`sticky top-[env(safe-area-inset-top)] z-[1] flex flex-wrap items-baseline justify-between gap-x-3 border-b border-line py-1.5 ${day === targetDay ? "rounded-t-lg bg-brand-soft" : "bg-card"}`}>
                  <h2 className="font-semibold">{dayLabel(day, today)}</h2>
                  <p className="ml-auto flex flex-wrap justify-end gap-x-3 gap-y-1 text-sm">
                    {totals.expense && (
                      <span><span className="sr-only">รายจ่ายของวัน </span><Amount kind="expense" value={totals.expense} fit="0.875rem" /></span>
                    )}
                    {totals.income && (
                      <span><span className="sr-only">รายรับของวัน </span><Amount kind="income" value={totals.income} fit="0.875rem" /></span>
                    )}
                  </p>
                </div>
                <ul className="divide-y divide-dashed divide-line">
                  {items.map((item) => (
                    <TransactionRow
                      key={transactionKey(item)}
                      item={item}
                      showDate={false}
                      accountRoute={transactionAccountRoute(item, accounts.data)}
                      onSelect={() => setEditing({ id: item.id, fromChat: false })}
                    />
                  ))}
                </ul>
              </div>
              );
            })}
          </div>
        </Card>
      )}
      {data?.truncated && (
        <p className="text-center text-sm text-muted">
          แสดง {data.limit} รายการล่าสุดของเดือน สามารถดูทั้งหมดได้ด้วยคำสั่ง “ส่งออกข้อมูล” ในแชต
        </p>
      )}
      {editing && (
        <EditSheet
          id={editing.id}
          fromChat={editing.fromChat}
          onChanged={handleChanged}
          onClose={() => {
            setEditing(null);
            if (params.has("edit")) {
              const next = new URLSearchParams(params);
              next.delete("edit");
              setParams(next, { replace: true });
            }
          }}
        />
      )}
    </div>
  );
}
