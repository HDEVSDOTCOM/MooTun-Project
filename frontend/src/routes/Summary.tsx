import { useEffect, useState, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import { transactionAccountRoute, useAccounts } from "../accounts";
import type { Accounts, CategoryTotals, RecentTransactions, Summary as SummaryData } from "../api";
import { AccountLine } from "../components/AccountsSheet";
import pigRecord from "../assets/pig-record.webp";
import { Amount, amountRem } from "../components/Amount";
import { EditSheet, rememberedEdit } from "../components/EditSheet";
import { EmptyState } from "../components/EmptyState";
import { HeroAmount } from "../components/HeroAmount";
import { HeroCard, InsetTile } from "../components/HeroCard";
import { HeroComparison } from "../components/HeroComparison";
import { Checklist, checklistFinished } from "../components/Checklist";
import { InsightCard, InsightCardSkeleton } from "../components/InsightCard";
import { ShareBar, ShareBarSkeleton } from "../components/ShareBar";
import { SheetStoppedNotice } from "../components/SheetStoppedNotice";
import { Shortcuts } from "../components/Shortcuts";
import { StreakChip } from "../components/StreakChip";
import { btnGhost, btnPrimary, Card, CardTitle, InlineError, Skeleton, SkeletonRows, SkeletonText } from "../components/ui";
import { TransactionRow, transactionKey } from "../components/TransactionRow";
import { useBumpDataVersion, useDataVersion } from "../data_version";
import { isNegative, monthLabel, monthParam } from "../money";
import { useDaily, useInsights, useMe, useSession } from "../session";

// The hero rises once, when the app opens on this page, and not again on the way back to it. It is
// the only block that does: the others are below the first screen, or move under it while loading.
let opened = false;

export function Summary() {
  const { summary, summaryError, summaryRefreshing, reload, refreshSummary } = useSession();
  const version = useDataVersion();
  const bump = useBumpDataVersion();
  const accounts = useAccounts();
  const insights = useInsights();
  // A recent row opens the same edit sheet as the รายการ tab. Reopen one the app was hidden on.
  const [editing, setEditing] = useState<number | null>(() => rememberedEdit()?.id ?? null);

  const [rises] = useState(() => !opened);
  useEffect(() => { opened = true; }, []);

  // Refresh the shared hero totals on entry and after each write.
  useEffect(() => {
    refreshSummary?.();
  }, [refreshSummary, version]);

  return (
    <div className="space-y-6">
      <SheetStoppedNotice />
      {/* As on the other cards, no old totals beside an error: they would pass for current ones. */}
      {!summaryError ? summary && <Totals data={summary} busy={summaryRefreshing} rises={rises} />
        : summaryRefreshing ? <Skeleton className="h-[19rem] rounded-3xl" />
          : <InlineError onRetry={summary ? refreshSummary : reload} />}
      <FromPig insights={insights} tipsExpected={tipsExpected(summary)} />
      <Checklist checklist={insights.data?.checklist ?? null} loading={insights.loading} />
      <Shortcuts />
      <Recent accounts={accounts.data} onSelect={setEditing} />
      {summary && <TopCategories data={summary} />}
      <AccountsSection accounts={accounts} />
      {editing !== null && (
        <EditSheet
          id={editing}
          fromChat={false}
          onClose={() => setEditing(null)}
          onChanged={bump}
        />
      )}
    </div>
  );
}

// Nothing is said about a month without records, and hardly ever to someone who is just starting;
// otherwise the tips nearly always come.
function tipsExpected(summary: SummaryData | null): boolean {
  const records = summary?.transaction_count ?? 0;
  return records >= 3 || (records > 0 && checklistFinished());
}

// The greeting and the tips. They arrive after the page, so their place is held from the start.
function FromPig({ insights, tipsExpected }: { insights: ReturnType<typeof useInsights>; tipsExpected: boolean }) {
  const { data, error, loading, refreshing, retry } = insights;
  if (error) return <InlineError message="โหลดข้อมูลจากหมูตุ๋นไม่สำเร็จ" onRetry={retry} />;
  return (
    <section className="space-y-3" aria-label="จากหมูตุ๋น" aria-busy={loading || refreshing || undefined}>
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
        <div>
          {data ? <h2 className="text-lg font-semibold text-ink">{data.greeting}</h2>
            : <p className="text-lg"><SkeletonText className="w-32" /></p>}
          <p className="text-sm text-muted">บันทึกรายรับรายจ่ายกับหมูตุ๋น</p>
        </div>
        {data && <StreakChip days={data.streak.days} />}
      </div>
      {data ? <InsightCard advice={data.advice} /> : tipsExpected && <InsightCardSkeleton />}
    </section>
  );
}

function AccountsSection({ accounts }: { accounts: ReturnType<typeof useAccounts> }) {
  return (
    <Card busy={accounts.loading || accounts.refreshing}>
      <CardTitle action={<Link to="/settings" className={`${btnGhost} -me-3 text-sm`}>จัดการบัญชี</Link>}>บัญชี</CardTitle>
      {accounts.error && <InlineError message="โหลดยอดบัญชีไม่สำเร็จ" onRetry={accounts.retry} />}
      {accounts.loading && <SkeletonRows rows={1} height="h-[4.3rem]" icon className="-my-2" />}
      {accounts.data && (
        <ul className="@container -my-2 divide-y divide-line">
          {accounts.data.items?.filter((item) => !item.archived).map((item) => (
            <li key={item.id ?? "main"} className="flex min-h-14 flex-wrap items-center gap-x-2.5 py-3">
              <AccountLine item={item} />
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

// The same size in both tiles; only an amount that needs more room than the tile has goes below it.
const TILE_AMOUNT = "1.25rem, max(16cqi, 1rem)";

function Totals({ data, busy, rises }: { data: SummaryData; busy: boolean; rises: boolean }) {
  const daily = useDaily(monthParam(data.year_ce, data.month));
  // The hero is a deep pink, so the sign's green or red sits on a soft pill to stay readable.
  const tone = (balance: string) => (isNegative(balance) ? "rounded-lg bg-expense-soft px-2"
    : Number(balance) > 0 ? "rounded-lg bg-income-soft px-2 text-income-ink" : "bg-hero-summary");
  const room = Math.max(amountRem(data.expense_baht, "expense"), amountRem(data.income_baht, "income"));
  return (
    <HeroCard tab="summary" className={rises ? "rise" : ""} busy={busy || daily.loading || daily.refreshing}>
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold">{monthLabel(data.month, data.year_be)}</h2>
          <p className="mt-1 text-sm">สุทธิเดือนนี้</p>
        </div>
        <img src={pigRecord} alt="" width={68} height={68} className="-mt-1 -mr-1 -mb-6 size-[68px] shrink-0 select-none" />
      </div>
      <p className="@container relative mt-2">
        <HeroAmount month={monthParam(data.year_ce, data.month)} kind="balance" value={data.balance_baht}
          fit="2.75rem, max(12cqi, 1.86rem)" inset="1rem"
          look={(value) => `inline-block text-3xl leading-[1.6] ${tone(value)}`} />
      </p>
      <div aria-hidden="true" className="mt-3 mb-4 border-t border-dashed border-current/60" />
      {/* Side by side while both amounts fit at 1rem with the tile's padding, else one above the other. */}
      <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,var(--tile)),1fr))] gap-2"
        style={{ "--tile": `${room + 1.25}rem` } as CSSProperties}>
        <InsetTile>
          <p className="text-sm font-semibold text-expense-ink">รายจ่าย</p>
          <Amount kind="expense" value={data.expense_baht} fit={TILE_AMOUNT} className="text-base" />
        </InsetTile>
        <InsetTile>
          <p className="text-sm font-semibold text-income-ink">รายรับ</p>
          <Amount kind="income" value={data.income_baht} fit={TILE_AMOUNT} className="text-base" />
        </InsetTile>
      </div>
      <div className="mt-3 space-y-1">
        <HeroComparison daily={daily} />
        <p className="text-xs">{data.transaction_count} รายการ · รายรับลบรายจ่าย ไม่ใช่เงินในธนาคาร</p>
      </div>
    </HeroCard>
  );
}

function TopCategories({ data }: { data: SummaryData }) {
  const path = `/api/me/analytics/categories?month=${monthParam(data.year_ce, data.month)}&type=expense`;
  const { data: totals, error, loading, refreshing, retry } = useMe<CategoryTotals>(path, useDataVersion());
  return (
    <Card busy={loading || refreshing}>
      <CardTitle>รายจ่ายตามหมวด</CardTitle>
      {loading && <ShareBarSkeleton />}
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
  const { data, error, loading, refreshing, retry } = useMe<RecentTransactions>("/api/me/transactions/recent", useDataVersion());
  return (
    <Card busy={loading || refreshing}>
      <CardTitle action={<Link to="/transactions" className={`${btnGhost} -me-3 text-sm`}>ดูทั้งหมด</Link>}>
        รายการล่าสุด
      </CardTitle>
      {loading && <SkeletonRows rows={5} height="h-[4.1rem]" icon className="-my-2 divide-y divide-line" />}
      {error && <InlineError onRetry={retry} />}
      {data && data.items.length === 0 && (
        <EmptyState title="ยังไม่มีรายการ" hint="บันทึกได้ในแท็บรายการหรือผ่านแชต"
          action={<Link to="/transactions" className={btnPrimary}>ไปหน้ารายการ</Link>} />
      )}
      {data && data.items.length > 0 && (
        <ul className="-my-2 divide-y divide-line">
          {data.items.map((item) => (
            <TransactionRow key={transactionKey(item)} item={item}
              accountRoute={transactionAccountRoute(item, accounts)} onSelect={() => onSelect(item.id)} />
          ))}
        </ul>
      )}
    </Card>
  );
}
