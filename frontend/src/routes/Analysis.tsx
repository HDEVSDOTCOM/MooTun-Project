import { useRef } from "react";
import { Bar } from "react-chartjs-2";
import { useSearchParams } from "react-router-dom";
import type { CategoryTotals, DailyAnalytics, MonthlySeries } from "../api";
import { barData, barTooltip, chartColors, chartFontSize } from "../charts";
import { Amount } from "../components/Amount";
import { CumulativeChart } from "../components/CumulativeChart";
import { MonthCalendar } from "../components/MonthCalendar";
import { MonthPicker } from "../components/MonthPicker";
import { ShareBar, ShareBarSkeleton } from "../components/ShareBar";
import { SpendingHero } from "../components/SpendingHero";
import { Card, CardTitle, Empty, InlineError, Segmented, Skeleton, SkeletonRows, SkeletonText, transactionOptions } from "../components/ui";
import { bangkokMonth, fromSatang, monthLabel, monthParam, toSatang, type YearMonth } from "../money";
import { useKept, useScrollTarget } from "../scroll";
import { useDaily, useMe, useSession, type Resource } from "../session";
import { useDataVersion } from "../data_version";
import { useResolvedTheme } from "../theme";

type Range = "3" | "6" | "12";
type Kind = "expense" | "income";

export function Analysis() {
  const { summary } = useSession();
  // The rich menu's หมวด/งบ button opens ?section=categories: the page keeps its order and
  // brings the categories into view.
  const [params] = useSearchParams();
  const categories = useRef<HTMLDivElement>(null);
  useScrollTarget(params.get("section") === "categories" ? "categories" : null, true,
    () => categories.current?.scrollIntoView?.({ block: "start" }));

  // The hero always shows the current month and the calendar the chosen one. While they are the
  // same month they share its read.
  const latest = summary ? { yearCe: summary.year_ce, month: summary.month } : bangkokMonth();
  const [selectedMonth, setSelectedMonth] = useKept<YearMonth | null>("calendar month", null);
  const month = selectedMonth ?? latest;
  const [latestKey, monthKey] = [latest, month].map((value) => monthParam(value.yearCe, value.month));
  const current = useDaily(latestKey);
  const other = useDaily(monthKey === latestKey ? null : monthKey);
  return (
    <div className="space-y-6">
      <SpendingHero month={latest} daily={current} />
      <div ref={categories} className="scroll-mt-[calc(1rem+env(safe-area-inset-top))]"><CategoryBreakdown /></div>
      <DailySpending daily={monthKey === latestKey ? current : other} month={month} latest={latest} onMonth={setSelectedMonth} />
      <MonthlyHistory />
    </div>
  );
}

function DailySpending({ daily, month, latest, onMonth }: {
  daily: Resource<DailyAnalytics>;
  month: YearMonth;
  latest: YearMonth;
  onMonth: (month: YearMonth) => void;
}) {
  const { data, loading, refreshing, error, retry } = daily;
  const busy = loading || refreshing;

  return (
    <>
      <Card className="spending-calendar-card" busy={busy}>
        <CardTitle>ปฏิทินรายจ่าย</CardTitle>
        <MonthPicker value={month} onChange={onMonth} latest={latest} label="เดือนปฏิทินรายจ่าย" />
        {error ? <div className="mt-4"><InlineError onRetry={retry} /></div>
          : <MonthCalendar key={monthParam(month.yearCe, month.month)} data={data} month={month} />}
      </Card>
      {!error && <CumulativeChart data={data} busy={busy} />}
    </>
  );
}

const hasEntries = (row: MonthlySeries["items"][number]) => row.income_satang !== 0 || row.expense_satang !== 0;

// Monthly averages, as under the ref's history chart. Only months with any entry count, so the
// months before someone started do not drag the average down. Exact satang, rounded half up.
export function monthlyAverages(series: MonthlySeries): { expense: string; income: string; months: number } | null {
  const active = series.items.filter(hasEntries);
  if (active.length === 0) return null;
  const average = (pick: (row: MonthlySeries["items"][number]) => string) =>
    fromSatang(Math.round(active.reduce((total, row) => total + toSatang(pick(row)), 0) / active.length));
  return { expense: average((row) => row.expense_baht), income: average((row) => row.income_baht), months: active.length };
}

export function monthBalance(row: MonthlySeries["items"][number]): string {
  return fromSatang(toSatang(row.income_baht) - toSatang(row.expense_baht));
}

// As tall as the history of that many months: the chart, its legend, the averages and the list.
function HistorySkeleton({ months }: { months: number }) {
  return (
    <>
      <Skeleton className="h-60" />
      <Skeleton className="mt-3 h-[1.4rem] w-40" />
      <Skeleton className="mt-4 h-[6.6rem]" />
      <Skeleton className="mt-4 h-[1.4rem]" />
      <SkeletonRows rows={months} height="h-16" className="divide-y divide-dashed divide-line" />
    </>
  );
}

function MonthlyHistory() {
  const theme = useResolvedTheme();
  const colors = chartColors();
  const [range, setRange] = useKept<Range>("range", "6");
  const { data, error, loading, refreshing, retry } = useMe<MonthlySeries>(`/api/me/analytics/monthly?months=${range}`, useDataVersion());
  const averages = data ? monthlyAverages(data) : null;
  const empty = data !== null && averages === null;
  const idle = data && averages ? data.items.length - averages.months : 0;
  return (
    <Card busy={loading || refreshing}>
      {/* A break between two words, not in the middle of รายจ่าย. */}
      <CardTitle>ประวัติ<span className="whitespace-nowrap">รายรับ</span><span className="whitespace-nowrap">รายจ่าย</span></CardTitle>
      <Segmented label="ช่วงเวลา" value={range} onChange={setRange}
        options={[{ value: "3", label: "3 เดือน" }, { value: "6", label: "6 เดือน" }, { value: "12", label: "12 เดือน" }]} />
      <div className="mt-5">
        {loading && <HistorySkeleton months={Number(range)} />}
        {error && <InlineError onRetry={retry} />}
        {data && empty && <Empty title="ยังไม่มีข้อมูลในช่วงนี้" hint="กรุณาบันทึกรายการในแชต แล้วกลับมาดูกราฟ" />}
        {data && !empty && (
          <>
            <div className="h-60" aria-hidden="true">
              <Bar
                key={theme}
                data={barData(data, colors)}
                options={{
                  maintainAspectRatio: false,
                  animation: false,
                  scales: {
                    // Month only on the axis; the table below carries the year.
                    x: {
                      grid: { display: false },
                      border: { display: false },
                      ticks: {
                        color: colors.muted,
                        font: { size: chartFontSize() },
                        maxRotation: 0,
                        callback(value) {
                          return String(this.getLabelForValue(Number(value))).split(" ")[0];
                        },
                      },
                    },
                    // Axis numbers would be float-derived; exact values live in tooltips and the table.
                    y: { ticks: { display: false }, grid: { color: colors.line }, border: { display: false } },
                  },
                  plugins: {
                    tooltip: {
                      backgroundColor: colors.card, titleColor: colors.ink, bodyColor: colors.ink,
                      borderColor: colors.line, borderWidth: 1,
                      callbacks: {
                        label: (context) => barTooltip(data, context.datasetIndex, context.dataIndex),
                        labelTextColor: (context) => context.datasetIndex === 0 ? colors.expenseInk : colors.incomeInk,
                      },
                    },
                  },
                }}
              />
            </div>
            <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-sm whitespace-nowrap">
              <span className="flex items-center gap-2 text-expense-ink"><i className="h-3.5 w-2.5 rounded-[3px] bg-expense" />รายจ่าย</span>
              <span className="flex items-center gap-2 text-income-ink"><i className="h-3.5 w-2.5 rounded-[3px] border-2 border-income bg-card" />รายรับ</span>
            </div>
            {averages && (
              // Label and amount on one row each, so a five-digit average never splits at 320px.
              <div className="mt-4 border-t border-dashed border-line pt-3">
                <dl className="@container">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3 py-1 text-expense-ink">
                    <dt className="text-sm">รายจ่ายเฉลี่ย/เดือน</dt>
                    <dd className="ms-auto"><Amount kind="expense" value={averages.expense} fit="1.125rem" className="text-lg" /></dd>
                  </div>
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3 py-1 text-income-ink">
                    <dt className="text-sm">รายรับเฉลี่ย/เดือน</dt>
                    <dd className="ms-auto"><Amount kind="income" value={averages.income} fit="1.125rem" className="text-lg" /></dd>
                  </div>
                </dl>
                <p className="text-xs text-muted">เฉลี่ยจาก {averages.months} เดือนที่มีรายการ</p>
              </div>
            )}
            {/* A ledger list, not a four-column table: exact amounts stay whole even at 320px. */}
            <div className="mt-4 flex justify-between text-sm text-muted">
              <span>เดือน</span>
              <span>สุทธิ</span>
            </div>
            <ul aria-label="รายรับ รายจ่าย และยอดสุทธิรายเดือน" className="@container divide-y divide-dashed divide-line">
              {data.items.filter(hasEntries).reverse().map((row) => {
                const balance = monthBalance(row);
                return (
                  <li key={`${row.year_ce}-${row.month}`} className="py-2">
                    <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                      <span>{monthLabel(row.month, row.year_be)}</span>
                      <span className="ms-auto"><span className="sr-only">สุทธิ </span><Amount kind="total" value={balance} fit="1rem" /></span>
                    </div>
                    <p className="flex flex-wrap gap-x-3 text-sm">
                      <span className="whitespace-nowrap text-expense-ink">จ่าย <Amount kind="total" value={row.expense_baht} fit="0.875rem" inset="2.25rem" /></span>
                      <span className="whitespace-nowrap text-income-ink">รับ <Amount kind="total" value={row.income_baht} fit="0.875rem" inset="2.25rem" /></span>
                    </p>
                  </li>
                );
              })}
              {idle > 0 && <li className="py-3 text-sm text-muted">ไม่มีรายการ {idle} เดือน</li>}
            </ul>
          </>
        )}
      </div>
    </Card>
  );
}

function CategoryBreakdown() {
  const { summary } = useSession();
  const [pickedMonth, setMonth] = useKept<YearMonth | null>("category month", null);
  const month = pickedMonth ?? (summary ? { yearCe: summary.year_ce, month: summary.month } : bangkokMonth());
  const [kind, setKind] = useKept<Kind>("category type", "expense");
  // The summary already says when this month has none, so no place is held for a list then.
  const none = !pickedMonth && (kind === "expense" ? summary?.expense_baht : summary?.income_baht) === "0.00";
  const { data, error, loading, refreshing, retry } = useMe<CategoryTotals>(
    `/api/me/analytics/categories?month=${monthParam(month.yearCe, month.month)}&type=${kind}`,
    useDataVersion(),
  );
  return (
    <Card busy={loading || refreshing}>
      <CardTitle>{kind === "expense" ? "รายจ่ายตามหมวด" : "รายรับตามหมวด"}</CardTitle>
      <div className="space-y-4">
        <Segmented label="ประเภท" value={kind} onChange={setKind} options={transactionOptions} />
        <MonthPicker value={month} onChange={setMonth} />
      </div>
      <div className="mt-5">
        {loading && (none ? <Skeleton className="h-[4.6rem]" /> : (
          <>
            <div className="border-b border-dashed border-line pb-3 text-2xl"><SkeletonText className="w-full" /></div>
            <div className="mt-4"><ShareBarSkeleton /></div>
          </>
        ))}
        {error && <InlineError onRetry={retry} />}
        {data && data.items.length === 0 && <Empty title="ไม่มีรายการในเดือนนี้" />}
        {data && data.items.length > 0 && (
          <>
            <div className="@container flex flex-wrap items-baseline justify-between gap-x-3 border-b border-dashed border-line pb-3">
              <span className="text-sm text-muted">รวม</span>
              <Amount kind={kind} value={data.total_baht} fit="1.5rem" className="ms-auto leading-[1.6]" />
            </div>
            <div className="mt-4"><ShareBar totals={data} /></div>
          </>
        )}
      </div>
    </Card>
  );
}
