import { useEffect, useId, useState } from "react";
import { Link } from "react-router-dom";
import { useAddSheet } from "../add_sheet";
import type { Insights } from "../api";
import { previewMode } from "../dev/mode";
import { Card, CardTitle } from "./ui";

type ChecklistData = Insights["checklist"];
const storageKey = "mootun:checklist-done";
const labels: Record<ChecklistData["items"][number]["key"], string> = {
  first_transaction: "บันทึกรายการแรก",
  savings_goal: "ตั้งเป้าหมายการออม",
  three_day_streak: "บันทึกครบ 3 วันติดต่อกัน",
};
const row = "flex min-h-11 w-full items-center gap-3 px-1 py-2 text-start text-sm";
const actionable = `${row} rounded-lg font-medium text-ink transition-colors duration-100 hover:bg-inset active:bg-track`;

export function Checklist({ checklist }: { checklist: ChecklistData | null }) {
  const { open } = useAddSheet();
  const title = useId();
  const persist = !(import.meta.env.DEV && previewMode);
  const [finished, setFinished] = useState(() => {
    try {
      return persist && localStorage.getItem(storageKey) === "1";
    } catch {
      return false;
    }
  });

  const complete = checklist?.complete;
  useEffect(() => {
    if (!complete) return;
    setFinished(true);
    if (!persist) return;
    try {
      localStorage.setItem(storageKey, "1");
    } catch {
      // Storage may be blocked in a WebView; still remember while mounted.
    }
  }, [complete, persist]);

  if (!checklist || complete || finished) return null;

  return (
    <section aria-labelledby={title}>
      <Card>
        <CardTitle action={<span className="rounded-full bg-brand-soft px-2.5 py-0.5 text-sm font-semibold tabular-nums text-brand">{checklist.done_count}/{checklist.total}</span>}>
          <span id={title}>เริ่มต้นกับหมูตุ๋น</span>
        </CardTitle>
        <ul className="divide-y divide-line">
          {checklist.items.map(({ key, done }) => {
            const content = (
              <>
                <span className={`grid size-5 shrink-0 place-items-center rounded-full ${done ? "bg-income-soft text-income-ink" : "border border-control-line"}`} aria-hidden="true">
                  {done && <svg viewBox="0 0 16 16" className="size-4" fill="none" stroke="currentColor" strokeWidth="1.75"><path d="m4 8 2.5 2.5L12 5" /></svg>}
                </span>
                <span className="flex-1">{labels[key]}{done && <span className="sr-only"> (เสร็จแล้ว)</span>}</span>
                {!done && <svg aria-hidden="true" viewBox="0 0 16 16" className="size-4 shrink-0 text-muted" fill="none" stroke="currentColor" strokeWidth="1.5"><path d="m6 4 4 4-4 4" /></svg>}
              </>
            );
            return <li key={key}>
              {done ? <div className={`${row} text-muted`}>{content}</div>
                : key === "savings_goal" ? <Link className={actionable} to="/savings">{content}</Link>
                  : <button className={actionable} type="button" onClick={() => open()}>{content}</button>}
            </li>;
          })}
        </ul>
      </Card>
    </section>
  );
}
