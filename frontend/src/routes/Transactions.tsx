import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { CategoryTotals, MonthTransactions, TransactionItem } from "../api";
import { AddSheet } from "../components/AddSheet";
import { EditSheet, rememberedEdit } from "../components/EditSheet";
import { MonthPicker } from "../components/MonthPicker";
import { TransactionRow, transactionKey } from "../components/TransactionRow";
import { Card, Empty, InlineError, Segmented, Skeleton } from "../components/ui";
import { bangkokMonth, baht, calendarDate, fromSatang, monthParam, toSatang, type YearMonth } from "../money";
import { useMe, useSession } from "../session";

type Filter = "all" | "expense" | "income";

const FILTERS: { value: Filter; label: string }[] = [
  { value: "all", label: "ทั้งหมด" },
  { value: "expense", label: "รายจ่าย" },
  { value: "income", label: "รายรับ" },
];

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
  const expense = useMe<CategoryTotals>(`/api/me/analytics/categories?month=${month}&type=expense`);
  const income = useMe<CategoryTotals>(`/api/me/analytics/categories?month=${month}&type=income`);
  if (expense.error || income.error) return null;
  if (!expense.data || !income.data) return <Skeleton className="h-[88px] rounded-2xl" />;
  return (
    // Rows, not two columns: a five-digit amount stays whole at 320px. The month is the picker's.
    <dl className="rounded-2xl border border-line bg-card px-5 py-2">
      <div className="flex items-baseline justify-between gap-3 py-1">
        <dt className="text-sm text-muted">รายจ่าย</dt>
        <dd className="font-medium tabular-nums">{baht(expense.data.total_baht)}</dd>
      </div>
      <div className="flex items-baseline justify-between gap-3 border-t border-dashed border-line py-1">
        <dt className="text-sm text-muted">รายรับ</dt>
        <dd className="font-medium tabular-nums text-income-ink">{baht(income.data.total_baht)}</dd>
      </div>
    </dl>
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
  const [params, setParams] = useSearchParams();
  const [editing, setEditing] = useState<Editing | null>(() => {
    const edit = params.get("edit");
    // Otherwise reopen a sheet the app was hidden on (the session unmounts every screen then).
    return edit && EDIT_ID.test(edit) ? { id: Number(edit), fromChat: true } : rememberedEdit();
  });
  const [adding, setAdding] = useState(false);
  const [month, setMonth] = useState<YearMonth>(() =>
    summary ? { yearCe: summary.year_ce, month: summary.month } : bangkokMonth(),
  );
  const [filter, setFilter] = useState<Filter>("all");
  // Bumped after any write so the month totals load again.
  const [revision, setRevision] = useState(0);
  const type = filter === "all" ? "" : `&type=${filter}`;
  const { data, error, loading, retry } = useMe<MonthTransactions>(
    `/api/me/transactions?month=${monthParam(month.yearCe, month.month)}${type}`,
  );

  const handleChanged = () => {
    retry();
    setRevision((value) => value + 1);
    refreshSummary?.();
  };

  return (
    <div className="space-y-5 pb-16">
      <MonthPicker value={month} onChange={setMonth} />
      <MonthTotals key={`${monthParam(month.yearCe, month.month)}-${revision}`} month={monthParam(month.yearCe, month.month)} />
      <Segmented label="ประเภทรายการ" value={filter} onChange={setFilter} options={FILTERS} />

      {loading && (
        <Card>
          <div className="space-y-3"><Skeleton className="h-5 w-24" /><Skeleton className="h-12" /><Skeleton className="h-12" /></div>
        </Card>
      )}
      {error && <InlineError onRetry={retry} />}
      {data && data.items.length === 0 && (
        <Card>
          <Empty
            title="ไม่มีรายการในเดือนนี้"
            hint="กดปุ่ม + มุมขวาล่าง หรือจดผ่านแชต เช่น “ข้าว 50”"
          />
        </Card>
      )}
      {data && data.items.length > 0 && (
        <Card>
          {/* One card for the month; each day is a group, so the list reads as one ledger. */}
          <div className="-mb-3 space-y-5">
            {groupByDay(data.items).map(([day, items]) => {
              const totals = dayTotals(items);
              return (
              <div key={day}>
                <div className="flex items-baseline justify-between gap-3">
                  <h2 className="text-sm text-muted">{calendarDate(day)}</h2>
                  <p className="flex gap-3 text-sm tabular-nums">
                    {totals.expense && (
                      <span className="text-ink-2"><span className="sr-only">รายจ่ายของวัน </span>−{baht(totals.expense)}</span>
                    )}
                    {totals.income && (
                      <span className="text-income-ink"><span className="sr-only">รายรับของวัน </span>+{baht(totals.income)}</span>
                    )}
                  </p>
                </div>
                <ul className="divide-y divide-dashed divide-line">
                  {items.map((item) => (
                    <TransactionRow
                      key={transactionKey(item)}
                      item={item}
                      showDate={false}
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
          แสดง {data.limit} รายการล่าสุดของเดือน ดูทั้งหมดได้ด้วยคำสั่ง “ส่งออกข้อมูล” ในแชต
        </p>
      )}
      {/* Floating add, as in the ref: above the tab bar, inside the centred column on wide screens. */}
      <button
        type="button"
        aria-label="เพิ่มรายการ"
        onClick={() => setAdding(true)}
        className="fixed right-[max(1.25rem,calc((100vw-36rem)/2+1.25rem))] bottom-[calc(3.5rem+env(safe-area-inset-bottom)+1rem)] z-20 grid size-14 place-items-center rounded-full bg-brand text-white shadow-[0_6px_16px_-4px_rgba(216,27,114,0.5)] transition-transform duration-150 active:scale-[0.94]"
      >
        <svg viewBox="0 0 24 24" width="26" height="26" fill="none" stroke="currentColor" strokeWidth="2"
          strokeLinecap="round" aria-hidden="true">
          <path d="M12 5v14M5 12h14" />
        </svg>
      </button>
      {editing && (
        <EditSheet
          id={editing.id}
          fromChat={editing.fromChat}
          onChanged={handleChanged}
          onClose={() => {
            setEditing(null);
            if (params.has("edit")) setParams({}, { replace: true });
          }}
        />
      )}
      {adding && (
        <AddSheet
          onClose={() => setAdding(false)}
          onSaved={handleChanged}
        />
      )}
    </div>
  );
}
