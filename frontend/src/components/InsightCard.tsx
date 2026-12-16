import { useId } from "react";
import pigRecord from "../assets/pig-record.webp";
import { Card, SkeletonText } from "./ui";

/** Holds the place of the tips: two of them, one on a single line and one on two. */
export function InsightCardSkeleton() {
  return (
    <Card className="flex flex-wrap items-start gap-3">
      <span aria-hidden="true" className="size-11 shrink-0 animate-pulse rounded-full bg-track" />
      <div aria-hidden="true" className="min-w-0 flex-[1_1_9rem]">
        <p><SkeletonText className="w-28" /></p>
        <div className="mt-1 space-y-1 text-sm">
          <p><SkeletonText className="w-3/5" /></p>
          <p><SkeletonText className="w-full" /><br /><SkeletonText className="w-2/5" /></p>
        </div>
      </div>
    </Card>
  );
}

export function InsightCard({ advice }: { advice: readonly string[] }) {
  const title = useId();
  if (advice.length === 0) return null;

  return (
    <Card className="flex flex-wrap items-start gap-3">
      <img src={pigRecord} alt="" width={44} height={44} className="size-11 shrink-0 rounded-full bg-brand-soft" />
      <section className="min-w-0 flex-[1_1_9rem]" aria-labelledby={title}>
        <h3 id={title} className="font-semibold text-ink">หมูตุ๋นแนะนำ</h3>
        <ul className="mt-1 list-disc space-y-1 ps-4 text-sm text-ink-2">
          {advice.slice(0, 2).map((tip, index) => <li key={index}>{tip}</li>)}
        </ul>
      </section>
    </Card>
  );
}
