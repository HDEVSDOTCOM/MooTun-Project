import type { CategoryTotals } from "../api";
import { percentWidth } from "../money";
import { Amount } from "./Amount";
import { findCategoryLook, useCategoryLookup } from "../category_lookup";
import { CategoryIcon, categoryColor } from "./CategoryIcon";
import { Skeleton, SkeletonRows } from "./ui";

/** Holds the place of six categories. */
export function ShareBarSkeleton() {
  return (
    <>
      <Skeleton className="h-2.5" />
      <SkeletonRows rows={6} height="h-[2.6rem]" icon className="mt-4 space-y-3" />
    </>
  );
}

/** Where the money went (or came from): one bar split by category, then a row for each. */
export function ShareBar({ totals }: { totals: CategoryTotals }) {
  const lookup = useCategoryLookup();
  const color = (category: string) => categoryColor(category, findCategoryLook(lookup, category, totals.type));
  return (
    <>
      <div aria-hidden="true" className="flex h-2.5 gap-0.5 overflow-hidden rounded-full bg-track">
        {totals.items.filter((item) => item.amount_satang > 0).map((item) => (
          <span key={item.category} style={{ flexGrow: item.amount_satang, flexBasis: 0, backgroundColor: color(item.category) }} />
        ))}
      </div>
      <ul aria-label="สัดส่วนแต่ละหมวด" className="mt-4 space-y-3">
        {totals.items.map((item) => (
          <li key={item.category} className="flex items-start gap-2.5">
            <CategoryIcon category={item.category} type={totals.type} />
            <div className="@container min-w-0 flex-1">
              <div className="flex flex-wrap items-baseline justify-between gap-x-2">
                <span className="min-w-0 wrap-anywhere text-sm font-semibold">{item.category}</span>
                <Amount value={item.amount_baht} kind={totals.type} fit="0.875rem" className="ms-auto text-sm" />
              </div>
              <div className="flex items-center gap-2">
                <div aria-hidden="true" className="h-1.5 flex-1 overflow-hidden rounded-full bg-track">
                  <div className="h-full rounded-full" style={{ backgroundColor: color(item.category), width: percentWidth(item.share_percent) }} />
                </div>
                <span className="min-w-12 text-end text-xs tabular-nums text-muted">{item.share_percent}%</span>
              </div>
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}
