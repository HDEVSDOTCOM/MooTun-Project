import { useId } from "react";
import pigRecord from "../assets/pig-record.webp";
import { Card } from "./ui";

export function InsightCard({ advice }: { advice: readonly string[] }) {
  const title = useId();
  if (advice.length === 0) return null;

  return (
    <Card className="flex items-start gap-3">
      <img src={pigRecord} alt="" width={44} height={44} className="size-11 shrink-0 rounded-full bg-brand-soft" />
      <section className="min-w-0" aria-labelledby={title}>
        <h3 id={title} className="font-semibold text-ink">หมูตุ๋นแนะนำ</h3>
        <ul className="mt-1 list-disc space-y-1 ps-4 text-sm wrap-break-word text-ink-2">
          {advice.slice(0, 2).map((tip, index) => <li key={index}>{tip}</li>)}
        </ul>
      </section>
    </Card>
  );
}
