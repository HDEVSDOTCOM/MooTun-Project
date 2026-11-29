import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { MonthTransactions, TransactionItem } from "../api";
import { AddSheet } from "../components/AddSheet";
import { EditSheet, rememberedEdit } from "../components/EditSheet";
import { MonthPicker } from "../components/MonthPicker";
import { TransactionRow, transactionKey } from "../components/TransactionRow";
import { Card, Empty, InlineError, Skeleton } from "../components/ui";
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
    <div className="space-y-4">
      <MonthPicker value={month} onChange={setMonth} />
      <div className="flex items-center justify-between gap-2">
        <div role="radiogroup" aria-label="ประเภทรายการ" className="grid flex-1 grid-cols-3 gap-2">
          {FILTERS.map((option) => (
            <button
              key={option.value}
              type="button"
              role="radio"
              aria-checked={filter === option.value}
              onClick={() => setFilter(option.value)}
              className={`min-h-11 rounded-full text-sm font-medium ${filter === option.value ? "bg-brand text-white" : "bg-card text-muted"}`}
            >
              {option.label}
            </button>
          ))}
        </div>
        <button
          type="button"
          onClick={() => setAdding(true)}
          className="min-h-11 shrink-0 rounded-full bg-brand px-4 font-display text-sm font-medium text-white shadow-[0_6px_16px_-8px_rgba(216,27,114,.7)]"
        >
          + เพิ่มรายการ
        </button>
      </div>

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
            hint="กด “+ เพิ่มรายการ” ด้านบน หรือจดผ่านแชต เช่น “ข้าว 50”"
          />
        </Card>
      )}
      {data && groupByDay(data.items).map(([day, items]) => (
        <Card key={day}>
          <h2 className="text-sm font-medium text-muted">{calendarDate(day)}</h2>
          <ul className="divide-y divide-line">
            {items.map((item) => (
              <TransactionRow
                key={transactionKey(item)}
                item={item}
                showDate={false}
                onSelect={() => setEditing({ id: item.id, fromChat: false })}
              />
            ))}
          </ul>
        </Card>
      ))}
      {data?.truncated && (
        <p className="text-center text-sm text-muted">
          แสดง {data.limit} รายการล่าสุดของเดือน ดูทั้งหมดได้ด้วยคำสั่ง “ส่งออกข้อมูล” ในแชต
        </p>
      )}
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
