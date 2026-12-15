import { useEffect, useState, type CSSProperties } from "react";
import { useDataVersion } from "../add_sheet";
import { Link } from "react-router-dom";
import { transactionAccountRoute, useAccounts } from "../accounts";
import type { Accounts, CategoryTotals, RecentTransactions, Summary as SummaryData } from "../api";
import { AccountLine } from "../components/AccountsSheet";
import pigRecord from "../assets/pig-record.webp";
import { Amount } from "../components/Amount";
import { EditSheet, rememberedEdit } from "../components/EditSheet";
import { EmptyState } from "../components/EmptyState";
import { HeroCard, InsetTile } from "../components/HeroCard";
import { Checklist } from "../components/Checklist";
import { InsightCard } from "../components/InsightCard";
import { ShareBar } from "../components/ShareBar";
import { SheetStoppedNotice } from "../components/SheetStoppedNotice";
import { Shortcuts } from "../components/Shortcuts";
import { StreakChip } from "../components/StreakChip";
import { btnGhost, btnPrimary, Card, CardTitle, InlineError, Skeleton } from "../components/ui";
import { TransactionRow, transactionKey } from "../components/TransactionRow";
import { isNegative, monthLabel, monthParam } from "../money";
import { useInsights, useMe, useSession } from "../session";

// Each block enters a little after the one above it (see .rise in index.css).
const step = (index: number) => ({ "--i": index }) as CSSProperties;

export function Summary() {
  const { summary, summaryError, reload, refreshSummary } = useSession();
  const version = useDataVersion();
  const accounts = useAccounts();
  const { data: insights, error: insightsError, retry: retryInsights } = useInsights();
  // A recent row opens the same edit sheet as the รายการ tab. Reopen one the app was hidden on.
  const [editing, setEditing] = useState<number | null>(() => rememberedEdit()?.id ?? null);
  // Bumped after an edit or delete so the category and recent cards load again.
  const [revision, setRevision] = useState(0);

  // Refresh the shared hero totals on entry and after saving from this tab.
  useEffect(() => {
    refreshSummary?.();
  }, [refreshSummary, version]);

  return (
    <div className="space-y-6">
      <SheetStoppedNotice />
      {summary ? <Totals data={summary} /> : summaryError && <InlineError onRetry={reload} />}
      {insights && (
        <section className="space-y-3" aria-label="จากหมูตุ๋น">
          <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
            <div>
              <h2 className="text-lg font-semibold text-ink">{insights.greeting}</h2>
              <p className="text-sm text-muted">บันทึกรายรับรายจ่ายกับหมูตุ๋น</p>
            </div>
            <StreakChip days={insights.streak.days} />
          </div>
          <InsightCard advice={insights.advice} />
        </section>
      )}
      {insightsError && <InlineError message="โหลดข้อมูลจากหมูตุ๋นไม่สำเร็จ" onRetry={retryInsights} />}
      <Shortcuts />
      <AccountsSection accounts={accounts} />
      <Checklist checklist={insights?.checklist ?? null} />
      {summary && <TopCategories key={`categories-${revision}`} data={summary} />}
      <Recent key={`recent-${revision}`} accounts={accounts.data} onSelect={setEditing} />
      {editing !== null && (
        <EditSheet
          id={editing}
          fromChat={false}
          onClose={() => setEditing(null)}
          onChanged={() => {
            setRevision((value) => value + 1);
            accounts.retry();
            refreshSummary?.();
          }}
        />
      )}
    </div>
  );
}

function AccountsSection({ accounts }: { accounts: ReturnType<typeof useAccounts> }) {
  return (
    <Card>
      <CardTitle action={<Link to="/settings" className={`${btnGhost} -me-3 text-sm`}>จัดการบัญชี</Link>}>บัญชี</CardTitle>
      {accounts.error && <InlineError message="โหลดยอดบัญชีไม่สำเร็จ" onRetry={accounts.retry} />}
      {accounts.loading && <Skeleton className="h-14" />}
      <ul className="-my-2 divide-y divide-line">
        {accounts.data?.items?.filter((item) => !item.archived).map((item) => (
          <li key={item.id ?? "main"} className="flex min-h-14 items-center gap-2.5 py-3">
            <AccountLine item={item} />
          </li>
        ))}
      </ul>
    </Card>
  );
}

function Totals({ data }: { data: SummaryData }) {
  // The hero is a deep pink, so the sign's green or red sits on a soft pill to stay readable.
  const tone = isNegative(data.balance_baht) ? "rounded-lg bg-expense-soft px-2"
    : Number(data.balance_baht) > 0 ? "rounded-lg bg-income-soft px-2 text-income-ink" : "";
  return (
    <HeroCard tab="summary" className="rise" style={step(0)}>
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold">{monthLabel(data.month, data.year_be)}</h2>
          <p className="mt-1 text-sm">คงเหลือเดือนนี้</p>
        </div>
        <img src={pigRecord} alt="" width={68} height={68} className="-mt-1 -mr-1 -mb-6 size-[68px] shrink-0 select-none" />
      </div>
      <p className="@container mt-2">
        <Amount kind="balance" value={data.balance_baht} fit="2.75rem, 12cqi"
          className={`inline-block text-3xl leading-[1.6] ${tone}`} />
      </p>
      <div aria-hidden="true" className="mt-3 mb-4 border-t border-dashed border-current/60" />
      <div className="grid grid-cols-2 gap-2">
        <InsetTile>
          <p className="text-sm font-semibold text-expense-ink">รายจ่าย</p>
          <Amount kind="expense" value={data.expense_baht} fit="1.25rem, 16cqi" className="text-base" />
        </InsetTile>
        <InsetTile>
          <p className="text-sm font-semibold text-income-ink">รายรับ</p>
          <Amount kind="income" value={data.income_baht} fit="1.25rem, 16cqi" className="text-base" />
        </InsetTile>
      </div>
      <p className="mt-3 text-xs">
        {data.transaction_count} รายการ · สุทธิของเดือน ไม่ใช่ยอดเงินในธนาคาร
      </p>
    </HeroCard>
  );
}

function TopCategories({ data }: { data: SummaryData }) {
  const path = `/api/me/analytics/categories?month=${monthParam(data.year_ce, data.month)}&type=expense`;
  const { data: totals, error, loading, retry } = useMe<CategoryTotals>(path, useDataVersion());
  return (
    <Card className="rise" style={step(1)}>
      <CardTitle><span className="text-expense-ink">รายจ่ายตามหมวด</span></CardTitle>
      {loading && <div className="space-y-4"><Skeleton className="h-10" /><Skeleton className="h-10" /><Skeleton className="h-10" /></div>}
      {error && <InlineError onRetry={retry} />}
      {totals && totals.items.length === 0 && (
        <EmptyState title="ยังไม่มีรายจ่ายเดือนนี้" hint="บันทึกได้ในแท็บรายการ หรือพิมพ์ “ข้าว 50” ในแชต"
          action={<Link to="/transactions" className={btnPrimary}>ไปหน้ารายการ</Link>} />
      )}
      {totals && totals.items.length > 0 && <ShareBar totals={totals} />}
    </Card>
  );
}

function Recent({ onSelect, accounts }: { onSelect: (id: number) => void; accounts: Accounts | null }) {
  const { data, error, loading, retry } = useMe<RecentTransactions>("/api/me/transactions/recent", useDataVersion());
  return (
    <Card className="rise" style={step(2)}>
      <CardTitle action={<Link to="/transactions" className={`${btnGhost} -me-3 text-sm`}>ดูทั้งหมด</Link>}>
        รายการล่าสุด
      </CardTitle>
      {loading && <div className="space-y-3"><Skeleton className="h-12" /><Skeleton className="h-12" /></div>}
      {error && <InlineError onRetry={retry} />}
      {data && data.items.length === 0 && (
        <EmptyState title="ยังไม่มีรายการ" hint="บันทึกได้ในแท็บรายการหรือผ่านแชต"
          action={<Link to="/transactions" className={btnPrimary}>ไปหน้ารายการ</Link>} />
      )}
      {data && data.items.length > 0 && (
        <ul className="-my-2 divide-y divide-line">
          {data.items.map((item) => (
            <TransactionRow key={transactionKey(item)} item={item} categoryStyle
              accountRoute={transactionAccountRoute(item, accounts)} onSelect={() => onSelect(item.id)} />
          ))}
        </ul>
      )}
    </Card>
  );
}
