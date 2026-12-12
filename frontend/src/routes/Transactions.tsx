import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { MonthTransactions, TransactionItem } from "../api";
import { AddSheet } from "../components/AddSheet";
import { EditSheet, rememberedEdit } from "../components/EditSheet";
import { MonthPicker } from "../components/MonthPicker";
import { TransactionRow, transactionKey } from "../components/TransactionRow";
import { Card, Empty, InlineError, Segmented, Skeleton } from "../components/ui";
import { bangkokMonth, calendarDate, monthParam, type YearMonth } from "../money";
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
  const type = filter === "all" ? "" : `&type=${filter}`;
  const { data, error, loading, retry } = useMe<MonthTransactions>(
    `/api/me/transactions?month=${monthParam(month.yearCe, month.month)}${type}`,
  );

  const handleChanged = () => {
    retry();
    refreshSummary?.();
  };

  return (
    <div className="space-y-5 pb-16">
      <MonthPicker value={month} onChange={setMonth} />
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
            {groupByDay(data.items).map(([day, items]) => (
              <div key={day}>
                <h2 className="text-sm text-muted">{calendarDate(day)}</h2>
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
            ))}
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
