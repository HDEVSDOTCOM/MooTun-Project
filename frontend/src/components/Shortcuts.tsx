import { useId } from "react";
import { Link } from "react-router-dom";
import { useAddSheet } from "../add_sheet";
import { useCsvExport } from "../use_csv_export";
import { InlineError, noticeGood } from "./ui";

const tile = "flex min-h-[68px] min-w-0 flex-col items-center justify-start gap-1 rounded-2xl border border-line bg-card px-1 py-2 text-center text-xs leading-snug font-semibold text-ink transition-[scale,background-color] duration-100 hover:bg-inset active:scale-[0.97] disabled:opacity-60";
const icons = {
  expense: { tone: "bg-expense-soft text-expense-ink", path: "M7 17 17 7m-8 0h8v8" },
  income: { tone: "bg-income-soft text-income-ink", path: "M17 7 7 17m0-8v8h8" },
  savings: { tone: "bg-income-soft text-income-ink", path: "M12 3a9 9 0 1 0 9 9m-9-5a5 5 0 1 0 5 5m-5 0 8-8m-4 0h4v4" },
  export: { tone: "bg-brand-soft text-brand", path: "M12 3v12m-4-4 4 4 4-4M5 16v4h14v-4" },
};

function Icon({ name }: { name: keyof typeof icons }) {
  const { tone, path } = icons[name];
  return <span aria-hidden="true" className={`grid size-7 shrink-0 place-items-center rounded-full ${tone}`}>
    <svg viewBox="0 0 24 24" className="size-9/14" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
      <path d={path} />
    </svg>
  </span>;
}

export function Shortcuts() {
  const { open } = useAddSheet();
  const { available, sending, statusMessage, errorMessage, handleExport } = useCsvExport();
  const title = useId();
  return (
    <section className="@container space-y-2" aria-labelledby={title}>
      <h2 id={title} className="font-semibold text-ink">ทางลัด</h2>
      <div className={`grid gap-2 @max-[12rem]:grid-cols-1 ${available ? "grid-cols-4 @max-[17rem]:grid-cols-2" : "grid-cols-3"}`}>
        <button className={tile} type="button" onClick={() => open({ type: "expense" })}>
          <Icon name="expense" /> <span>บันทึก<span className="whitespace-nowrap">รายจ่าย</span></span>
        </button>
        <button className={tile} type="button" onClick={() => open({ type: "income" })}>
          <Icon name="income" /> <span>บันทึก<span className="whitespace-nowrap">รายรับ</span></span>
        </button>
        <Link className={tile} to="/savings"><Icon name="savings" /> ออม</Link>
        {available && <button className={tile} type="button" disabled={sending} onClick={() => void handleExport()}>
          <Icon name="export" /> {sending ? "กำลังสร้างไฟล์…" : "ส่งออก CSV"}
        </button>}
      </div>
      {statusMessage && <div role="status" className={noticeGood}>{statusMessage}</div>}
      {errorMessage && <InlineError message={errorMessage} />}
    </section>
  );
}
