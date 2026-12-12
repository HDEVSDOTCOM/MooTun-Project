import { useEffect, useRef, useState, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import type { CategoryTotals, RecentTransactions, Summary as SummaryData } from "../api";
import pigRecord from "../assets/pig-record.webp";
import { EditSheet, rememberedEdit } from "../components/EditSheet";
import { Card, CardTitle, Empty, InlineError, Skeleton } from "../components/ui";
import { TransactionRow, transactionKey } from "../components/TransactionRow";
import { baht, isNegative, monthLabel, monthParam, percentWidth } from "../money";
import { useMe, useSession } from "../session";

// Each block enters a little after the one above it (see .rise in index.css).
const step = (index: number) => ({ "--i": index }) as CSSProperties;

export function Summary() {
  const { summary, summaryError, reload, refreshSummary } = useSession();
  const refreshed = useRef(false);
  // A recent row opens the same edit sheet as the รายการ tab. Reopen one the app was hidden on.
  const [editing, setEditing] = useState<number | null>(() => rememberedEdit()?.id ?? null);
  // Bumped after an edit or delete so the category and recent cards load again.
  const [revision, setRevision] = useState(0);

  // Keep totals fresh when returning from tabs that may have written transactions.
  useEffect(() => {
    if (refreshed.current) return;
    refreshed.current = true;
    refreshSummary?.();
  }, [refreshSummary]);

  return (
    <div className="space-y-6">
      {summary ? <Totals data={summary} /> : summaryError && <InlineError onRetry={reload} />}
      {summary && <TopCategories key={`categories-${revision}`} data={summary} />}
      <Recent key={`recent-${revision}`} onSelect={setEditing} />
      {editing !== null && (
        <EditSheet
          id={editing}
          fromChat={false}
          onClose={() => setEditing(null)}
          onChanged={() => {
            setRevision((value) => value + 1);
            refreshSummary?.();
          }}
        />
      )}
    </div>
  );
}

function Totals({ data }: { data: SummaryData }) {
  return (
    <Card className="rise" style={step(0)}>
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-medium">{monthLabel(data.month, data.year_be)}</h2>
          <p className="text-sm text-muted">คงเหลือเดือนนี้</p>
        </div>
        <img src={pigRecord} alt="" width={72} height={72} className="-mt-2 -mr-1 size-[72px] shrink-0 select-none" />
      </div>
      <p className={`-my-1 text-4xl font-medium tabular-nums ${isNegative(data.balance_baht) ? "text-negative" : "text-ink"}`}>
        {baht(data.balance_baht)}
      </p>
      {/* Receipt edge: dashed lines belong to this card and the recent list only. */}
      <div aria-hidden="true" className="my-4 border-t border-dashed border-ink/20" />
      {/* Side by side like the ref's tiles. An amount never splits: below about 360px its size
          follows the column (cqi) instead, and tops out at text-lg. */}
      <div className="grid grid-cols-2">
        <div className="@container min-w-0 pr-4">
          <p className="text-sm text-muted">รายจ่าย</p>
          <p className="text-[length:min(1.125rem,15cqi)] font-medium whitespace-nowrap tabular-nums">{baht(data.expense_baht)}</p>
        </div>
        <div className="@container min-w-0 border-l border-line pl-4">
          <p className="text-sm text-muted">รายรับ</p>
          <p className="text-[length:min(1.125rem,15cqi)] font-medium whitespace-nowrap tabular-nums text-income-ink">{baht(data.income_baht)}</p>
        </div>
      </div>
      <p className="mt-4 text-sm text-muted">
        {data.transaction_count} รายการ · สุทธิของเดือน ไม่ใช่ยอดเงินในธนาคาร
      </p>
    </Card>
  );
}

function TopCategories({ data }: { data: SummaryData }) {
  const path = `/api/me/analytics/categories?month=${monthParam(data.year_ce, data.month)}&type=expense`;
  const { data: totals, error, loading, retry } = useMe<CategoryTotals>(path);
  return (
    <Card className="rise" style={step(1)}>
      <CardTitle>รายจ่ายตามหมวด</CardTitle>
      {loading && <div className="space-y-4"><Skeleton className="h-10" /><Skeleton className="h-10" /><Skeleton className="h-10" /></div>}
      {error && <InlineError onRetry={retry} />}
      {totals && totals.items.length === 0 && <Empty title="ยังไม่มีรายจ่ายเดือนนี้" hint="ลองพิมพ์ “ข้าว 50” ในแชต" />}
      {totals && totals.items.length > 0 && (
        <ul className="space-y-4">
          {totals.items.slice(0, 5).map((item, index) => (
            <li key={item.category}>
              <div className="flex justify-between gap-3">
                <span>{item.category}</span>
                <span className="tabular-nums">{baht(item.amount_baht)}</span>
              </div>
              {/* Only the biggest category carries the accent; the rest sit in neutral. */}
              <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-track">
                <div
                  className={`h-full rounded-full ${index === 0 ? "bg-brand" : "bg-bar"}`}
                  style={{ width: percentWidth(item.share_percent) }}
                />
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

function Recent({ onSelect }: { onSelect: (id: number) => void }) {
  const { data, error, loading, retry } = useMe<RecentTransactions>("/api/me/transactions/recent");
  return (
    <Card className="rise" style={step(2)}>
      <CardTitle action={<Link to="/transactions" className="min-h-11 content-center text-sm text-brand">ดูทั้งหมด</Link>}>
        รายการล่าสุด
      </CardTitle>
      {loading && <div className="space-y-3"><Skeleton className="h-12" /><Skeleton className="h-12" /></div>}
      {error && <InlineError onRetry={retry} />}
      {data && data.items.length === 0 && <Empty title="ยังไม่มีรายการ" hint="จดผ่านแชตกับน้องหมูตุ๋นได้เลย" />}
      {data && data.items.length > 0 && (
        <ul className="-my-3 divide-y divide-dashed divide-line">
          {data.items.map((item) => (
            <TransactionRow key={transactionKey(item)} item={item} onSelect={() => onSelect(item.id)} />
          ))}
        </ul>
      )}
    </Card>
  );
}
