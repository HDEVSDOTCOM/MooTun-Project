import type { ReactNode } from "react";
import pigRecord from "../assets/pig-record.webp";

// Without an action the next step is whatever follows it on the page, such as a form.
export function EmptyState({ title, hint, action, pig = pigRecord }: {
  title: string;
  hint?: string;
  action?: ReactNode;
  pig?: string;
}) {
  return (
    <div className="flex flex-col items-center gap-1 p-3 text-center">
      <img src={pig} alt="" width={64} height={64} className="mb-1 size-16 select-none" />
      <p className="font-semibold">{title}</p>
      {hint && <p className="text-sm text-balance text-muted">{hint}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}
