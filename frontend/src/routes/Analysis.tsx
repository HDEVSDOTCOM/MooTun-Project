import { useState } from "react";
import { Bar } from "react-chartjs-2";
import { useSearchParams } from "react-router-dom";
import type { CategoryTotals, MonthlySeries } from "../api";
import { barData, barTooltip, COLORS } from "../charts";
import { MonthPicker } from "../components/MonthPicker";
import { Card, CardTitle, Empty, InlineError, Segmented, Skeleton } from "../components/ui";
import { bangkokMonth, baht, monthLabel, monthParam, percentWidth, type YearMonth } from "../money";
import { useMe, useSession } from "../session";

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

function MonthlyHistory() {
  const [range, setRange] = useState<Range>("6");
  const { data, error, loading, retry } = useMe<MonthlySeries>(`/api/me/analytics/monthly?months=${range}`);
  const empty = data?.items.every((row) => row.income_satang === 0 && row.expense_satang === 0);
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
                data={barData(data)}
                options={{
                  maintainAspectRatio: false,
                  animation: false,
                  scales: {
                    // Month only on the axis; the table below carries the year.
                    x: {
                      grid: { display: false },
                      border: { display: false },
                      ticks: {
                        maxRotation: 0,
                        callback(value) {
                          return String(this.getLabelForValue(Number(value))).split(" ")[0];
                        },
                      },
                    },
                    // Axis numbers would be float-derived; exact values live in tooltips and the table.
                    y: { ticks: { display: false }, grid: { color: COLORS.line }, border: { display: false } },
                  },
                  plugins: {
                    tooltip: { callbacks: { label: (context) => barTooltip(data, context.datasetIndex, context.dataIndex) } },
                  },
                }}
              />
            </div>
            <div className="mt-3 flex gap-5 text-sm text-ink-2">
              <span className="flex items-center gap-2"><i className="size-2.5 rounded-full" style={{ backgroundColor: COLORS.expense }} />รายจ่าย</span>
              <span className="flex items-center gap-2"><i className="size-2.5 rounded-full" style={{ backgroundColor: COLORS.income }} />รายรับ</span>
            </div>
            <table className="mt-4 w-full">
              <caption className="sr-only">รายรับและรายจ่ายรายเดือน</caption>
              <thead className="text-sm text-muted">
                <tr><th className="py-1 text-left font-normal">เดือน</th><th className="text-right font-normal">รายจ่าย</th><th className="text-right font-normal">รายรับ</th></tr>
              </thead>
              <tbody className="divide-y divide-dashed divide-line tabular-nums">
                {[...data.items].reverse().map((row) => (
                  <tr key={`${row.year_ce}-${row.month}`}>
                    <td className="py-2">{monthLabel(row.month, row.year_be)}</td>
                    <td className="text-right">{baht(row.expense_baht)}</td>
                    <td className="text-right text-income-ink">{baht(row.income_baht)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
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
