import type { DailyAnalytics } from "../api";
import pigSummary from "../assets/pig-summary.webp";
import { nothingSpent } from "../comparison";
import { monthLabel, monthParam, toSatang, type YearMonth } from "../money";
import type { Resource } from "../session";
import { HeroAmount } from "./HeroAmount";
import { HeroCard } from "./HeroCard";
import { HeroComparison } from "./HeroComparison";
import { InlineError, SkeletonText } from "./ui";

// The amount's own line, so that its placeholder and the words for "nothing yet" are as tall.
const AMOUNT_SIZE = "2.75rem, max(12cqi, 1.86rem)";
const AMOUNT_LINE = "inline-block text-[min(2.75rem,max(12cqi,1.86rem))] leading-[1.6]";

/** The answer วิเคราะห์ opens with: what was spent this month, always the current one. */
export function SpendingHero({ month, daily }: { month: YearMonth; daily: Resource<DailyAnalytics> }) {
  const { data, error, loading, refreshing, retry } = daily;
  if (error) return <InlineError onRetry={retry} />;
  const spent = data?.comparison.current_expense_baht;
  return (
    <HeroCard tab="analysis" busy={loading || refreshing}>
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold">{monthLabel(month.month, month.yearCe + 543)}</h2>
          <p className="mt-1 text-sm">รายจ่ายเดือนนี้จนถึงวันนี้</p>
        </div>
        <img src={pigSummary} alt="" width={68} height={68} className="-mt-1 -mr-1 -mb-6 size-[68px] shrink-0 select-none" />
      </div>
      <p className="@container relative mt-2">
        {spent === undefined ? <span className={AMOUNT_LINE}><SkeletonText className="w-40 opacity-40" /></span>
          : toSatang(spent) === 0 ? <span className={AMOUNT_LINE}><span className="text-xl font-semibold">ยังไม่มีรายจ่าย</span></span>
            : <HeroAmount month={monthParam(month.yearCe, month.month)} kind="expense" value={spent} fit={AMOUNT_SIZE} inset="1rem"
                look={() => "inline-block rounded-lg bg-expense-soft px-2 leading-[1.6]"} />}
      </p>
      <div aria-hidden="true" className="mt-3 mb-3 border-t border-dashed border-current/60" />
      {data && nothingSpent(data) ? (
        <>
          <p className="text-sm">เมื่อบันทึกรายจ่าย ระบบจะเทียบกับเดือนก่อน</p>
          <p className="mt-1 text-xs">แตะปุ่ม + ด้านล่างเพื่อบันทึกรายการ</p>
        </>
      ) : (
        <>
          <HeroComparison daily={daily} />
          <p className="mt-1 text-xs">เทียบช่วงวันที่เดียวกันของทั้งสองเดือน</p>
        </>
      )}
    </HeroCard>
  );
}
