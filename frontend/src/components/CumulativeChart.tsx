import { Line } from "react-chartjs-2";
import type { DailyAnalytics } from "../api";
import { cumulativeSatang } from "../calendar";
import { chartColors, chartFontSize } from "../charts";
import { baht, monthLabel } from "../money";
import { useResolvedTheme } from "../theme";
import { Amount } from "./Amount";
import { Card, CardTitle, Empty, Skeleton, SkeletonRows } from "./ui";

function thaiMonth(month: string) {
  const [year, number] = month.split("-").map(Number);
  return monthLabel(number, year + 543);
}

export function comparisonCaption({ month, today, comparison }: DailyAnalytics): string {
  const prefix = month === today.slice(0, 7) ? "ถึงวันนี้" : `ถึงวันที่ ${comparison.as_of_day} `;
  const direction = { more: "มากกว่า", less: "น้อยกว่า", same: "เท่ากับ" }[comparison.direction];
  return `${prefix}ใช้${direction}เดือนก่อน ${baht(comparison.difference_baht)}`;
}

/** The card stays while another month loads, with no month and no amount of the last one in it. */
export function CumulativeChart({ data, busy }: { data: DailyAnalytics | null; busy?: boolean }) {
  return (
    <Card busy={busy}>
      <CardTitle>รายจ่ายสะสมเทียบเดือนก่อน</CardTitle>
      {data ? <Comparison data={data} /> : (
        <>
          <Skeleton className="h-44" />
          <Skeleton className="mt-3 h-[1.4rem] w-44" />
          <div className="mt-4 border-t border-line pt-3"><Skeleton className="h-[1.4rem] w-4/5" /></div>
          <SkeletonRows rows={2} height="h-[1.9rem]" className="mt-2" />
        </>
      )}
    </Card>
  );
}

function Comparison({ data }: { data: DailyAnalytics }) {
  const theme = useResolvedTheme();
  const colors = chartColors();
  const month = thaiMonth(data.month);
  const previous = thaiMonth(data.previous_month);
  const { comparison } = data;
  const currentPoints = cumulativeSatang(data.days.map((day) => day.expense_satang), comparison.as_of_day);
  const previousPoints = cumulativeSatang(data.previous_days.map((day) => day.expense_satang));
  const width = Math.max(currentPoints.length, previousPoints.length);
  const empty = !currentPoints.some((value) => value) && !previousPoints.some((value) => value);
  return (
    <>
      {empty ? <Empty title="ยังไม่มีรายจ่ายให้เปรียบเทียบ" /> : (
        <>
          <div className="relative h-44 min-w-0">
            <Line key={theme} role="img" aria-label={`กราฟรายจ่ายสะสม ${month} เทียบกับ ${previous}`}
              data={{
                labels: Array.from({ length: width }, (_, index) => String(index + 1)),
                datasets: [
                  { label: month, data: currentPoints, borderColor: colors.expenseInk, borderWidth: 2,
                    pointRadius: (context) => context.dataIndex === comparison.as_of_day - 1 ? 3 : 0 },
                  { label: previous, data: previousPoints, borderColor: colors.muted, borderWidth: 2, borderDash: [5, 4], pointRadius: 0 },
                ],
              }}
              options={{
                animation: false,
                maintainAspectRatio: false,
                scales: {
                  x: { grid: { display: false }, ticks: { color: colors.muted, font: { size: chartFontSize() }, maxRotation: 0, maxTicksLimit: 6 } },
                  y: { beginAtZero: true, ticks: { display: false }, grid: { color: colors.line }, border: { display: false } },
                },
                // The chart uses integer satang only for geometry. Amounts below are API strings.
                plugins: { tooltip: { enabled: false } },
              }} />
          </div>
          <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-sm" aria-hidden="true">
            <span className="flex items-center gap-2 text-expense-ink"><i className="w-5 border-t-2 border-current" />{month}</span>
            <span className="flex items-center gap-2 text-muted"><i className="w-5 border-t-2 border-dashed border-current" />{previous}</span>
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
