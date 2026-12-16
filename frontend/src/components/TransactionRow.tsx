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
      <div className="min-w-0 flex-[1_1_4.5rem] wrap-anywhere">
        <p className="line-clamp-3 text-sm font-semibold">{item.description ?? item.category}</p>
        <p className="text-xs text-muted">
          {transfer && accountRoute ? accountRoute : item.category}
          {!transfer && accountRoute && <> · {accountRoute}</>}
          {showDate && <> · <time className="inline-block" dateTime={item.occurred_on}>{calendarDate(item.occurred_on)}</time></>}
          {item.occurred_time && <> · <time className="inline-block tabular-nums" dateTime={item.occurred_time}>{item.occurred_time}</time></>}
        </p>
      </div>
      <div className="ms-auto shrink-0 text-end text-sm @max-[13.2rem]:flex @max-[13.2rem]:w-full @max-[13.2rem]:flex-wrap @max-[13.2rem]:items-baseline @max-[13.2rem]:justify-end @max-[13.2rem]:gap-x-2">
        <Amount kind={item.transaction_type} value={item.amount_baht} fit="0.875rem" />
        <p className={`flex items-center justify-end gap-0.5 text-xs ${transactionColors[item.transaction_type].text}`}>
          {label}
          {/* The quiet sign that the row opens something; the whole row is the button. */}
          {onSelect && (
            <svg aria-hidden="true" viewBox="0 0 16 16" className="-me-1 size-4 text-muted" fill="none" stroke="currentColor"
              strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round"><path d="m6 4 4 4-4 4" /></svg>
          )}
        </p>
      </div>
    </>
  );
  // The amount goes below the name on every row with a large font, and on one row when its amount
  // leaves the name less than 4.5rem.
  const layout = "flex w-full flex-wrap items-center justify-between gap-x-2.5 py-3 text-left";
  return (
    <li className="@container">
      {onSelect ? (
        <button type="button" aria-haspopup="dialog" onClick={onSelect} className={`${layout} min-h-11 scroll-mt-[calc(3.5rem+env(safe-area-inset-top))] rounded-lg transition-colors duration-150 active:bg-inset`}>
          {content}
        </button>
      ) : (
        <div className={layout}>{content}</div>
      )}
    </li>
  );
}
