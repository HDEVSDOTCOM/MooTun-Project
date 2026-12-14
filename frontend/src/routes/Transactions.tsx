import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { transactionAccountRoute, useAccounts } from "../accounts";
import type { CategoryTotals, MonthTransactions, TransactionItem } from "../api";
import { useDataVersion } from "../add_sheet";
import { parseCalendarLink } from "../calendar";
import { EditSheet, rememberedEdit } from "../components/EditSheet";
import { MonthPicker } from "../components/MonthPicker";
import { TransactionRow, transactionKey } from "../components/TransactionRow";
import { Card, Empty, InlineError, Segmented, Skeleton, transactionEntryOptions } from "../components/ui";
import { bangkokMonth, baht, calendarDate, fromSatang, monthParam, toSatang, type YearMonth } from "../money";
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
  if (!expense.data || !income.data) return <Skeleton className="h-[88px] rounded-2xl" />;
  return (
    // Rows, not two columns: a five-digit amount stays whole at 320px. The month is the picker's.
    <dl className="rounded-2xl border border-line bg-card px-5 py-2">
      <div className="flex items-baseline justify-between gap-3 py-1">
        <dt className="text-sm text-expense-ink">รายจ่าย</dt>
        <dd className="font-medium tabular-nums text-expense-ink">{baht(expense.data.total_baht)}</dd>
      </div>
      <div className="flex items-baseline justify-between gap-3 border-t border-dashed border-line py-1">
        <dt className="text-sm text-income-ink">รายรับ</dt>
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
  const requestedDate = params.getAll("date").length === 1 ? params.get("date") : null;
  const linkedMonth = parseCalendarLink(requestedDate);
  const targetDay = linkedMonth ? requestedDate : null;
  const latest = summary ? { yearCe: summary.year_ce, month: summary.month } : bangkokMonth();
  const [pickedMonth, setMonth] = useState<YearMonth | null>(null);
  const month = linkedMonth ?? pickedMonth ?? latest;
  const [pickedFilter, setFilter] = useState<Filter>("all");
  const filter = targetDay ? "all" : pickedFilter;
  const clearDate = () => {
    if (!targetDay) return;
    const next = new URLSearchParams(params);
    next.delete("date");
    setParams(next, { replace: true });
  };
  const targetGroup = useRef<HTMLDivElement>(null);
  const scrolledTo = useRef<string | null>(null);
  // Bumped after an edit or delete so the month totals load again.
  const [revision, setRevision] = useState(0);
  const type = filter === "all" ? "" : `&type=${filter}`;
  const { data, error, loading, retry } = useMe<MonthTransactions>(
    `/api/me/transactions?month=${monthParam(month.yearCe, month.month)}${type}`,
    useDataVersion(),
  );

  const visible = data?.year_ce === month.yearCe && data.month === month.month &&
    data.type === (filter === "all" ? null : filter) ? data : null;
  const accounts = useAccounts(visible?.items.some((item) => item.account_id != null || item.to_account_id != null) ?? false);
  const groups = visible ? groupByDay(visible.items) : [];
  const hasTarget = targetDay !== null && groups.some(([day]) => day === targetDay);
  useEffect(() => {
    if (!targetDay) scrolledTo.current = null;
    if (!targetDay || !hasTarget || scrolledTo.current === targetDay) return;
    const group = targetGroup.current;
    if (!group) return;
    scrolledTo.current = targetDay;
    group.focus({ preventScroll: true });
    const reduceMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches;
    group.scrollIntoView?.({ block: "start", behavior: reduceMotion ? "auto" : "smooth" });
  }, [targetDay, hasTarget]);

  const handleChanged = () => {
    retry();
    setRevision((value) => value + 1);
    refreshSummary?.();
  };

  return (
    <div className="space-y-5">
      <MonthPicker value={month} latest={latest} onChange={(next) => { setMonth(next); clearDate(); }} />
      <MonthTotals key={`${monthParam(month.yearCe, month.month)}-${revision}`} month={monthParam(month.yearCe, month.month)} />
      <Segmented label="ประเภทรายการ" value={filter}
        onChange={(next) => { setMonth(month); setFilter(next); clearDate(); }} options={FILTERS} />

      {(loading || (data && !visible)) && (
        <Card>
          <div className="space-y-3"><Skeleton className="h-5 w-24" /><Skeleton className="h-12" /><Skeleton className="h-12" /></div>
        </Card>
      )}
      {error && <InlineError onRetry={retry} />}
      {visible && visible.items.length === 0 && (
        <Card>
          <Empty
            title="ไม่มีรายการในเดือนนี้"
            hint="กรุณากดปุ่ม + กลางแถบด้านล่าง หรือบันทึกผ่านแชต เช่น “ข้าว 50”"
          />
        </Card>
      )}
      {visible && targetDay && !hasTarget && (
        <p className="text-sm text-muted">{visible.truncated
          ? "ไม่พบรายการของวันที่เลือกในรายการล่าสุดที่แสดง"
          : "ไม่พบรายการของวันที่เลือก"}</p>
      )}
      {visible && groups.length > 0 && (
        <Card>
          {/* One card for the month; each day is a group, so the list reads as one ledger. */}
          <div className="-mb-3 space-y-5">
            {groups.map(([day, items]) => {
              const totals = dayTotals(items);
              return (
              <div key={day} id={`transactions-${day}`} data-day={day}
                ref={day === targetDay ? targetGroup : undefined} tabIndex={day === targetDay ? -1 : undefined}
                className={`scroll-mt-4 ${day === targetDay ? "rounded-lg bg-brand-soft ring-2 ring-brand-soft" : ""}`}>
                <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
                  <h2 className="text-sm text-muted">{calendarDate(day)}</h2>
                  <p className="ml-auto flex flex-wrap justify-end gap-x-3 gap-y-1 text-sm tabular-nums">
                    {totals.expense && (
                      <span className="whitespace-nowrap text-expense-ink"><span className="sr-only">รายจ่ายของวัน </span>−{baht(totals.expense)}</span>
                    )}
                    {totals.income && (
                      <span className="whitespace-nowrap text-income-ink"><span className="sr-only">รายรับของวัน </span>+{baht(totals.income)}</span>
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
      {visible?.truncated && (
        <p className="text-center text-sm text-muted">
          แสดง {visible.limit} รายการล่าสุดของเดือน สามารถดูทั้งหมดได้ด้วยคำสั่ง “ส่งออกข้อมูล” ในแชต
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
