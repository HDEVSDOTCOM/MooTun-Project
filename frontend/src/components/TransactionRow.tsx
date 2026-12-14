import type { TransactionItem } from "../api";
import { baht, calendarDate } from "../money";
import { transactionColors } from "../theme";
import { Amount } from "./Amount";
import { CategoryIcon } from "./CategoryIcon";

export function transactionKey(item: TransactionItem): string {
  return String(item.id);
}

export function TransactionRow({ item, showDate = true, categoryStyle = false, onSelect, accountRoute }: {
  item: TransactionItem;
  showDate?: boolean;
  categoryStyle?: boolean;
  onSelect?: () => void;
  accountRoute?: string;
}) {
  const income = item.transaction_type === "income";
  const transfer = item.transaction_type === "transfer";
  const label = transfer ? "โอน" : income ? "รายรับ" : "รายจ่าย";
  const amountColor = transactionColors[item.transaction_type].text;
  const content = (
    <>
      {categoryStyle && <CategoryIcon category={item.category} type={item.transaction_type} />}
      <div className={`min-w-0 ${categoryStyle ? "flex-1" : ""}`}>
        <p className={`truncate ${categoryStyle ? "text-sm font-semibold" : ""}`}>{item.description ?? item.category}</p>
        <p className={`text-muted ${categoryStyle ? "text-xs" : "text-sm"}`}>
          {transfer && accountRoute ? accountRoute : item.category}
          {!transfer && accountRoute && <> · {accountRoute}</>}
          {showDate && <> · <time className="inline-block" dateTime={item.occurred_on}>{calendarDate(item.occurred_on)}</time></>}
          {item.occurred_time && <> · <time className="inline-block tabular-nums" dateTime={item.occurred_time}>{item.occurred_time}</time></>}
        </p>
      </div>
      {categoryStyle ? (
        <div className="shrink-0 text-end text-sm">
          <Amount kind={item.transaction_type} value={item.amount_baht} />
          <p className={`text-xs ${amountColor}`}>{label}</p>
        </div>
      ) : (
        <p className={`shrink-0 tabular-nums font-medium ${amountColor}`}>
          <span className="sr-only">{label}{" "}</span>
          {transfer ? "" : income ? "+" : "−"}{baht(item.amount_baht)}
        </p>
      )}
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
