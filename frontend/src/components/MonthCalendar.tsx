import { useState } from "react";
import { Link } from "react-router-dom";
import type { DailyAnalytics } from "../api";
import { monthGrid, spendingLevel } from "../calendar";
import { baht, calendarDate, dayLabel, dayMonth, type YearMonth } from "../money";
import { Amount } from "./Amount";
import { btnSecondary } from "./ui";

const weekdays = ["อา", "จ", "อ", "พ", "พฤ", "ศ", "ส"];

/** Without data it is the same calendar with blank days, so nothing moves when the days arrive. */
export function MonthCalendar({ data, month }: { data: DailyAnalytics | null; month: YearMonth }) {
  const [selected, setSelected] = useState<string | null>(null);
  const day = data?.days.find((item) => item.date === selected);
  const max = Math.max(0, ...(data?.days ?? []).map((item) => item.expense_satang));
  const hasTransactions = day && (day.expense_baht !== "0.00" || day.income_baht !== "0.00");

  return (
    <div className="mt-4">
      <table className="w-full table-fixed text-center text-[min(0.875rem,4.4vw)]" aria-label="ปฏิทินรายจ่ายรายวัน" aria-hidden={data ? undefined : true}>
        <thead>
          <tr>{weekdays.map((name) => <th key={name} scope="col" className="pb-1 font-medium text-muted">{name}</th>)}</tr>
        </thead>
        <tbody className={data ? undefined : "animate-pulse"}>
          {monthGrid(month).map((week, index) => (
            <tr key={index}>
              {week.map((number, column) => {
                const item = number === null ? null : data?.days[number - 1];
                return (
                  <td key={column} className="p-px">
                    {number !== null && !data && <span className="block min-h-tap rounded-lg bg-track" />}
                    {item && (
                      <button type="button" className="spending-day min-h-tap w-full rounded-lg border border-line font-medium whitespace-nowrap tabular-nums transition-colors duration-100"
                        data-level={spendingLevel(item.expense_satang, max)}
                        aria-current={item.date === data?.today ? "date" : undefined}
                        aria-pressed={item.date === selected}
                        aria-label={`${calendarDate(item.date)} รายจ่าย ${baht(item.expense_baht)}`}
                        onClick={() => setSelected(item.date)}>
                        {number}
                      </button>
                    )}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-3 flex flex-wrap items-center justify-end gap-1 text-xs whitespace-nowrap text-muted" aria-hidden="true">
        <span className="me-1">จ่ายน้อย</span>
        {[0, 1, 2, 3, 4].map((level) => <span key={level} data-level={level} className="spending-day size-3.5 rounded-sm border border-line" />)}
        <span className="ms-1">จ่ายมาก</span>
      </div>
      {data && max === 0 && <p className="mt-3 text-sm text-muted">ไม่มีรายจ่ายในเดือนนี้</p>}
      <div className="mt-3 border-t border-line pt-3 text-sm" aria-live="polite">
        {day ? (
          <>
            <p className="text-base font-semibold">{dayLabel(day.date, data!.today)}</p>
            <p className="@container flex flex-wrap gap-x-3 gap-y-1">
              <span className="text-expense-ink">รายจ่าย <Amount kind="expense" value={day.expense_baht} fit="0.875rem" /></span>
              <span className="text-income-ink">รายรับ <Amount kind="income" value={day.income_baht} fit="0.875rem" /></span>
            </p>
            {hasTransactions && <Link to={`/transactions?date=${day.date}`} className={`${btnSecondary} mt-3`}>ดูรายการวันที่ {dayMonth(day.date)}</Link>}
          </>
        ) : <p className="text-muted">แตะวันที่เพื่อดูยอดรายจ่ายและรายรับ</p>}
      </div>
    </div>
  );
}
