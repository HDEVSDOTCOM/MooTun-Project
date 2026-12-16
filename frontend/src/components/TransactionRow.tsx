import type { TransactionItem } from "../api";
import { calendarDate } from "../money";
import { transactionColors } from "../theme";
import { Amount } from "./Amount";
import { CategoryIcon } from "./CategoryIcon";

export function transactionKey(item: TransactionItem): string {
  return String(item.id);
}

/** One record, the same on every tab: its category's icon, what it was for, and the amount. */
export function TransactionRow({ item, showDate = true, onSelect, accountRoute }: {
  item: TransactionItem;
  showDate?: boolean;
  onSelect?: () => void;
  accountRoute?: string;
}) {
  const income = item.transaction_type === "income";
  const transfer = item.transaction_type === "transfer";
  const label = transfer ? "โอน" : income ? "รายรับ" : "รายจ่าย";
  const content = (
    <>
      <CategoryIcon category={item.category} type={item.transaction_type} />
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-semibold">{item.description ?? item.category}</p>
        <p className="text-xs text-muted">
          {transfer && accountRoute ? accountRoute : item.category}
          {!transfer && accountRoute && <> · {accountRoute}</>}
          {showDate && <> · <time className="inline-block" dateTime={item.occurred_on}>{calendarDate(item.occurred_on)}</time></>}
          {item.occurred_time && <> · <time className="inline-block tabular-nums" dateTime={item.occurred_time}>{item.occurred_time}</time></>}
        </p>
      </div>
      <div className="shrink-0 text-end text-sm">
        <Amount kind={item.transaction_type} value={item.amount_baht} />
        <p className={`text-xs ${transactionColors[item.transaction_type].text}`}>{label}</p>
      </div>
    </>
  );
  const layout = "flex w-full items-center justify-between gap-2.5 py-3 text-left";
  return (
    <li>
      {onSelect ? (
        <button type="button" onClick={onSelect} className={`${layout} min-h-11 rounded-lg transition-colors duration-150 active:bg-inset`}>
          {content}
        </button>
      ) : (
        <div className={layout}>{content}</div>
      )}
    </li>
  );
}
