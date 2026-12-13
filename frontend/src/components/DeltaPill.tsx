export function DeltaPill({ direction, percent }: { direction: "up" | "down"; percent: string }) {
  const up = direction === "up";
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-inset px-2.5 py-0.5 text-xs font-semibold text-ink-2">
      <svg aria-hidden="true" viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor"
        strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
        <path d={up ? "m3 12 9-9M6 3h6v6" : "m3 4 9 9m-6 0h6V7"} />
      </svg>
      {up ? "มากกว่าเดือนก่อน" : "น้อยกว่าเดือนก่อน"} {percent}%
    </span>
  );
}
