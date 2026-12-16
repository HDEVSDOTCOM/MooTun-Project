import { comparisonWords, nothingSpent } from "../comparison";
import { baht } from "../money";
import type { Resource } from "../session";
import type { DailyAnalytics } from "../api";
import { SkeletonText } from "./ui";

/**
 * A hero's one line on this month's spending against the same days of last month. Its place is held
 * while it is read. If that fails the line goes, and the rest of the hero does not need it.
 */
export function HeroComparison({ daily, className = "" }: { daily: Pick<Resource<DailyAnalytics>, "data" | "error">; className?: string }) {
  const { data, error } = daily;
  if (error) return null;
  return (
    <p className={`text-sm font-medium ${className}`}>
      {!data ? <SkeletonText className="w-56 opacity-40" />
        : nothingSpent(data) ? "ยังไม่มีรายจ่ายให้เปรียบเทียบ"
          : (
            <>
              {comparisonWords(data)}
              {/* "The same as last month ฿0.00" would read as nothing spent. */}
              {data.comparison.direction !== "same" && <> <span className="whitespace-nowrap">{baht(data.comparison.difference_baht)}</span></>}
            </>
          )}
    </p>
  );
}
