export function StreakChip({ days }: { days: number }) {
  if (days <= 0) return null;

  return (
    <span className="inline-flex w-fit items-center gap-1.5 whitespace-nowrap rounded-full bg-brand-soft px-3 py-1 text-xs font-semibold text-brand">
      <svg aria-hidden="true" viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round">
        <path d="M12 22a7 7 0 0 0 7-7c0-2.5-1.4-4.6-3-6.5.1 2-1 3-1.8 3.5C14 8 11.5 5 10 3c.3 3.5-1 5.4-2.4 7.1A7.8 7.8 0 0 0 5 15a7 7 0 0 0 7 7Z" />
        <path d="M12 22a3 3 0 0 0 3-3c0-1.5-1-2.5-3-4.5-2 2-3 3-3 4.5a3 3 0 0 0 3 3Z" />
      </svg>
      บันทึกต่อเนื่อง {days} วัน
    </span>
  );
}
