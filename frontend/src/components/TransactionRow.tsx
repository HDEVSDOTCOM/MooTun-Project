import type { TransactionItem } from "../api";
import { baht, calendarDate } from "../money";

export function transactionKey(item: TransactionItem): string {
  return String(item.id);
}

export function TransactionRow({ item, showDate = true, onSelect }: {
  item: TransactionItem;
  showDate?: boolean;
  onSelect?: () => void;
}) {
  const income = item.transaction_type === "income";
  const content = (
    <>
      <div className="min-w-0">
        <p className="truncate">{item.description ?? item.category}</p>
        <p className="text-sm text-muted">
          {item.category}
          {showDate && ` · ${calendarDate(item.occurred_on)}`}
        </p>
      </div>
      {/* Spending reads in plain ink (the − says enough); only income takes a colour. */}
      <p className={`shrink-0 tabular-nums font-medium ${income ? "text-income-ink" : "text-ink"}`}>
        <span className="sr-only">{income ? "รายรับ " : "รายจ่าย "}</span>
        {income ? "+" : "−"}{baht(item.amount_baht)}
      </p>
    </>
  );
  const layout = "flex w-full items-center justify-between gap-3 py-3 text-left";
  return (
    <li>
      {onSelect ? (
        <button type="button" onClick={onSelect} className={`${layout} min-h-11 rounded-lg transition-colors duration-150 active:bg-ink/[0.04]`}>
          {content}
        </button>
      ) : (
        <div className={layout}>{content}</div>
      )}
    </li>
  );
}
