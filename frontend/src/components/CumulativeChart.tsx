import type { Chart, ChartType } from "chart.js";
import { useRef, useState, type MouseEvent } from "react";
import { Line } from "react-chartjs-2";
import type { DailyAnalytics } from "../api";
import { cumulativeSatang, runningTotal } from "../calendar";
import { chartColors, chartFontSize } from "../charts";
import { comparisonCaption } from "../comparison";
import { fromSatang, monthLabel } from "../money";
import { useResolvedTheme } from "../theme";
import { Amount } from "./Amount";
import { Card, CardTitle, Empty, Skeleton, SkeletonRows } from "./ui";

function thaiMonth(month: string) {
  const [year, number] = month.split("-").map(Number);
  return monthLabel(number, year + 543);
}

/** The card stays while another month loads, with no month and no amount of the last one in it. */
export function CumulativeChart({ data, busy }: { data: DailyAnalytics | null; busy?: boolean }) {
  return (
    <Card busy={busy}>
      <CardTitle>รายจ่ายสะสมเทียบเดือนก่อน</CardTitle>
      {data ? <Comparison key={data.month} data={data} /> : (
        <>
          <Skeleton className="h-44" />
          <Skeleton className="mt-3 h-[1.4rem] w-44" />
          <SkeletonRows rows={2} height="h-[1.7rem]" className="mt-1" />
          <div className="mt-4 border-t border-line pt-3"><Skeleton className="h-[1.4rem] w-4/5" /></div>
          <SkeletonRows rows={2} height="h-[1.9rem]" className="mt-2" />
        </>
      )}
    </Card>
  );
}

declare module "chart.js" {
  interface PluginOptionsByType<TType extends ChartType> {
    dayLine?: { index: number | null; color: string };
  }
}

// The line through the tapped day, behind both series. The day sits in the chart's own options, so
// it is drawn with the update that a new one causes.
const dayLine = {
  id: "dayLine",
  beforeDatasetsDraw(chart: Chart, _: unknown, { index, color }: { index?: number | null; color?: string }) {
    if (index == null || !color) return;
    const { ctx, chartArea, scales } = chart;
    const x = Math.round(scales.x.getPixelForValue(index)) + 0.5;
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(x, chartArea.top);
    ctx.lineTo(x, chartArea.bottom);
    ctx.stroke();
    ctx.restore();
  },
};

function Comparison({ data }: { data: DailyAnalytics }) {
  // The tapped day of the month, or null before the first tap.
  const [day, setDay] = useState<number | null>(null);
  const chart = useRef<Chart<"line", (number | null)[], string>>(null);
  const theme = useResolvedTheme();
  const colors = chartColors();
  const month = thaiMonth(data.month);
  const previous = thaiMonth(data.previous_month);
  const { comparison } = data;
  const expenses = data.days.map((item) => item.expense_satang);
  const previousExpenses = data.previous_days.map((item) => item.expense_satang);
  const currentPoints = cumulativeSatang(expenses, comparison.as_of_day);
  const previousPoints = cumulativeSatang(previousExpenses);
  const width = Math.max(currentPoints.length, previousPoints.length);
  const empty = !currentPoints.some((value) => value) && !previousPoints.some((value) => value);
  // A tap anywhere on the canvas counts for the nearest day, on the dates below the lines and at
  // the edges too. The chart's own onClick ends at the area of the lines.
  const pick = (event: MouseEvent<HTMLCanvasElement>) => {
    const index = chart.current?.scales.x.getValueForPixel(event.clientX - event.currentTarget.getBoundingClientRect().left);
    if (index !== undefined) setDay(Math.min(width, Math.max(1, index + 1)));
  };
  const series = [
    { name: month, total: day && runningTotal(expenses, day, comparison.as_of_day), tone: "text-expense-ink", line: "border-t-2" },
    { name: previous, total: day && runningTotal(previousExpenses, day), tone: "text-muted", line: "border-t-2 border-dashed" },
  ];
  return (
    <>
      {empty ? <Empty title="ยังไม่มีรายจ่ายให้เปรียบเทียบ" /> : (
        <>
          <div className="relative h-44 min-w-0">
            <Line key={theme} role="img" ref={chart} className="cursor-pointer" onClick={pick} aria-label={`กราฟรายจ่ายสะสม ${month} เทียบกับ ${previous}`}
              plugins={[dayLine]}
              data={{
                labels: Array.from({ length: width }, (_, index) => String(index + 1)),
                datasets: [
                  { label: month, data: currentPoints, borderColor: colors.expenseInk, borderWidth: 2,
                    pointRadius: (context) => context.dataIndex === (day ?? comparison.as_of_day) - 1 ? 4 : 0 },
                  { label: previous, data: previousPoints, borderColor: colors.muted, borderWidth: 2, borderDash: [5, 4],
                    pointRadius: (context) => context.dataIndex === (day ?? 0) - 1 ? 4 : 0, pointBackgroundColor: colors.card },
                ],
              }}
              options={{
                animation: false,
                maintainAspectRatio: false,
                events: [],
                scales: {
                  x: { grid: { display: false }, ticks: { color: colors.muted, font: { size: chartFontSize() }, maxRotation: 0, maxTicksLimit: 6 } },
                  y: { beginAtZero: true, ticks: { display: false }, grid: { color: colors.line }, border: { display: false } },
                },
                // The chart uses integer satang only for geometry. The amounts below are API strings,
                // or exact sums of whole satang.
                plugins: { tooltip: { enabled: false }, dayLine: { index: day === null ? null : day - 1, color: colors.muted } },
              }} />
          </div>
          {/* The legend has a place for the tapped day's amounts, so a tap moves nothing below it. */}
          <div className="mt-3 text-sm" aria-live="polite">
            <p className={day ? "font-medium" : "text-muted"}>{day ? `ยอดสะสมถึงวันที่ ${day}` : "แตะกราฟเพื่อดูยอดสะสมรายวัน"}</p>
            <ul className="@container mt-1">
              {series.map(({ name, total, tone, line }) => (
                <li key={name} className="flex min-h-[1.7rem] flex-wrap items-center justify-between gap-x-3">
                  <span className={`flex items-center gap-2 ${tone}`}><i aria-hidden="true" className={`w-5 border-current ${line}`} />{name}</span>
                  {day !== null && (total === null ? <span className="ms-auto text-muted">ยังไม่ถึงวันที่ {day}</span>
                    : <Amount kind="total" value={fromSatang(total)} fit="0.875rem" className="ms-auto" />)}
                </li>
              ))}
            </ul>
          </div>
        </>
      )}
      <p className="mt-4 border-t border-line pt-3 text-sm font-medium">{comparisonCaption(data)}</p>
      <table className="mt-2 w-full text-sm" aria-label={`ยอดรายจ่ายสะสมถึงวันที่ ${comparison.as_of_day} ของแต่ละเดือน`}>
        <tbody>
          <tr><th scope="row" className="py-1 text-start font-normal text-muted">{month}</th><td className="w-[62%] text-end"><span className="@container block"><Amount kind="total" value={comparison.current_expense_baht} fit="0.875rem" /></span></td></tr>
          <tr><th scope="row" className="py-1 text-start font-normal text-muted">{previous}</th><td className="text-end"><span className="@container block"><Amount kind="total" value={comparison.previous_expense_baht} fit="0.875rem" /></span></td></tr>
        </tbody>
      </table>
    </>
  );
}
