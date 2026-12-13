import { useState } from "react";
import { Bar } from "react-chartjs-2";
import { useSearchParams } from "react-router-dom";
import type { CategoryTotals, MonthlySeries } from "../api";
import { barData, barTooltip, chartColors } from "../charts";
import { MonthPicker } from "../components/MonthPicker";
import { Card, CardTitle, Empty, InlineError, Segmented, Skeleton } from "../components/ui";
import { bangkokMonth, baht, fromSatang, isNegative, monthLabel, monthParam, percentWidth, toSatang, type YearMonth } from "../money";
import { useMe, useSession } from "../session";
import { useResolvedTheme } from "../theme";

type Range = "3" | "6" | "12";
type Kind = "expense" | "income";

export function Analysis() {
  // The rich menu's หมวด/งบ button opens ?section=categories: categories come first.
  const [params] = useSearchParams();
  const categoriesFirst = params.get("section") === "categories";
  return (
    <div className="space-y-6">
      {categoriesFirst ? <><CategoryBreakdown /><MonthlyHistory /></> : <><MonthlyHistory /><CategoryBreakdown /></>}
    </div>
  );
}

// Monthly averages, as under the ref's history chart. Only months with any entry count, so the
// months before someone started do not drag the average down. Exact satang, rounded half up.
export function monthlyAverages(series: MonthlySeries): { expense: string; income: string; months: number } | null {
  const active = series.items.filter((row) => row.income_satang !== 0 || row.expense_satang !== 0);
  if (active.length === 0) return null;
  const average = (pick: (row: MonthlySeries["items"][number]) => string) =>
    fromSatang(Math.round(active.reduce((total, row) => total + toSatang(pick(row)), 0) / active.length));
  return { expense: average((row) => row.expense_baht), income: average((row) => row.income_baht), months: active.length };
}

export function monthBalance(row: MonthlySeries["items"][number]): string {
  return fromSatang(toSatang(row.income_baht) - toSatang(row.expense_baht));
}

function MonthlyHistory() {
  const theme = useResolvedTheme();
  const colors = chartColors();
  const [range, setRange] = useState<Range>("6");
  const { data, error, loading, retry } = useMe<MonthlySeries>(`/api/me/analytics/monthly?months=${range}`);
  const averages = data ? monthlyAverages(data) : null;
  const empty = data !== null && averages === null;
  return (
    <Card>
      <CardTitle>ประวัติรายรับรายจ่าย</CardTitle>
      <Segmented label="ช่วงเวลา" value={range} onChange={setRange}
        options={[{ value: "3", label: "3 เดือน" }, { value: "6", label: "6 เดือน" }, { value: "12", label: "12 เดือน" }]} />
      <div className="mt-5">
        {loading && <Skeleton className="h-60" />}
        {error && <InlineError onRetry={retry} />}
        {data && empty && <Empty title="ยังไม่มีข้อมูลในช่วงนี้" hint="จดรายการในแชตแล้วกลับมาดูกราฟได้เลย" />}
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
                      callbacks: { label: (context) => barTooltip(data, context.datasetIndex, context.dataIndex) },
                    },
                  },
                }}
              />
            </div>
            <div className="mt-3 flex gap-5 text-sm text-ink-2">
              <span className="flex items-center gap-2"><i className="size-2.5 rounded-full bg-expense" />รายจ่าย</span>
              <span className="flex items-center gap-2"><i className="size-2.5 rounded-full bg-income" />รายรับ</span>
            </div>
            {averages && (
              // Label and amount on one row each, so a five-digit average never splits at 320px.
              <div className="mt-4 border-t border-dashed border-line pt-3">
              <dl>
                <div className="flex items-baseline justify-between gap-3 py-1">
                  <dt className="text-sm text-muted">รายจ่ายเฉลี่ย/เดือน</dt>
                  <dd className="text-lg font-medium tabular-nums">{baht(averages.expense)}</dd>
                </div>
                <div className="flex items-baseline justify-between gap-3 py-1">
                  <dt className="text-sm text-muted">รายรับเฉลี่ย/เดือน</dt>
                  <dd className="text-lg font-medium tabular-nums text-income-ink">{baht(averages.income)}</dd>
                </div>
              </dl>
              <p className="text-xs text-muted">เฉลี่ยจาก {averages.months} เดือนที่มีรายการ</p>
              </div>
            )}
            {/* A ledger list, not a four-column table: exact amounts stay whole even at 320px. */}
            <div className="mt-4 flex justify-between text-sm text-muted">
              <span>เดือน</span>
              <span>คงเหลือ</span>
            </div>
            <ul aria-label="รายรับ รายจ่าย และคงเหลือรายเดือน" className="divide-y divide-dashed divide-line tabular-nums">
              {[...data.items].reverse().map((row) => {
                const balance = monthBalance(row);
                return (
                  <li key={`${row.year_ce}-${row.month}`} className="py-2">
                    <div className="flex items-baseline justify-between gap-3">
                      <span>{monthLabel(row.month, row.year_be)}</span>
                      <span className={`font-medium ${isNegative(balance) ? "text-negative" : "text-ink"}`}>
                        <span className="sr-only">คงเหลือ </span>{baht(balance)}
                      </span>
                    </div>
                    <p className="flex flex-wrap gap-x-3 text-sm text-muted">
                      <span className="whitespace-nowrap">จ่าย <span>{baht(row.expense_baht)}</span></span>
                      <span className="whitespace-nowrap">รับ <span className="text-income-ink">{baht(row.income_baht)}</span></span>
                    </p>
                  </li>
                );
              })}
            </ul>
          </>
        )}
      </div>
    </Card>
  );
}

function CategoryBreakdown() {
  const { summary } = useSession();
  const [month, setMonth] = useState<YearMonth>(() =>
    summary ? { yearCe: summary.year_ce, month: summary.month } : bangkokMonth(),
  );
  const [kind, setKind] = useState<Kind>("expense");
  const { data, error, loading, retry } = useMe<CategoryTotals>(
    `/api/me/analytics/categories?month=${monthParam(month.yearCe, month.month)}&type=${kind}`,
  );
  return (
    <Card>
      <CardTitle>{kind === "expense" ? "รายจ่ายตามหมวด" : "รายรับตามหมวด"}</CardTitle>
      <div className="space-y-4">
        <Segmented label="ประเภท" value={kind} onChange={setKind}
          options={[{ value: "expense", label: "รายจ่าย" }, { value: "income", label: "รายรับ" }]} />
        <MonthPicker value={month} onChange={setMonth} />
      </div>
      <div className="mt-5">
        {loading && <div className="space-y-4"><Skeleton className="h-10" /><Skeleton className="h-10" /><Skeleton className="h-10" /></div>}
        {error && <InlineError onRetry={retry} />}
        {data && data.items.length === 0 && <Empty title="ไม่มีรายการในเดือนนี้" />}
        {data && data.items.length > 0 && (
          <>
            <div className="flex items-baseline justify-between gap-3 border-b border-dashed border-line pb-3">
              <span className="text-sm text-muted">รวม</span>
              <span className="text-2xl font-medium tabular-nums">{baht(data.total_baht)}</span>
            </div>
            {/* A ranked list, not a second chart: only the biggest category carries the accent. */}
            <ul className="mt-4 space-y-4">
              {data.items.map((item, index) => (
                <li key={item.category}>
                  <div className="flex items-baseline gap-3">
                    <span className="min-w-0 flex-1 truncate">{item.category}</span>
                    <span className="text-sm text-muted tabular-nums">{item.share_percent}%</span>
                    <span className="w-28 text-right tabular-nums">{baht(item.amount_baht)}</span>
                  </div>
                  <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-track">
                    <div
                      className={`h-full rounded-full ${index === 0 ? (kind === "income" ? "bg-income" : "bg-brand") : "bg-bar"}`}
                      style={{ width: percentWidth(item.share_percent) }}
                    />
                  </div>
                </li>
              ))}
            </ul>
          </>
        )}
      </div>
    </Card>
  );
}
