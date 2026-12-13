import type { ReactNode } from "react";
import pigRecord from "../assets/pig-record.webp";

export function EmptyState({ title, hint, action }: { title: string; hint?: string; action: ReactNode }) {
  return (
    <div className="flex flex-col items-center gap-1 p-3 text-center">
      <img src={pigRecord} alt="" width={64} height={64} className="mb-1 size-16 select-none" />
      <p className="font-semibold">{title}</p>
      {hint && <p className="text-sm text-muted">{hint}</p>}
      <div className="mt-2">{action}</div>
    </div>
  );
}
