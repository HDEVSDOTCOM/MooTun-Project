import { iconPath } from "../category_style";

// Matches taxonomy.categories() and the category tokens in index.css.
const categories = new Map([
  ["อาหาร", "food"], ["เดินทาง", "transport"], ["ที่พัก", "housing"],
  ["บิลและบริการ", "bills"], ["การศึกษา", "education"], ["สุขภาพ", "health"],
  ["ชอปปิง", "shopping"], ["บันเทิง", "entertainment"], ["อื่นๆ", "other"],
  ["เงินเดือน", "salary"], ["ขายของ", "sales"], ["งานพิเศษ", "freelance"],
  ["เงินได้รับ", "received"], ["รายรับอื่นๆ", "other-income"],
]);

function categoryKey(category: string) {
  return categories.get(category) ?? "other";
}

export function categoryColor(category: string): string {
  return `var(--color-${categoryKey(category)})`;
}

export function CategoryIcon({ category }: { category: string }) {
  const name = categoryKey(category);
  const path = iconPath(name);
  return (
    <span
      aria-hidden="true"
      className="grid size-9 shrink-0 place-items-center rounded-xl"
      style={{ color: categoryColor(category), backgroundColor: `var(--color-${name}-soft)` }}
    >
      <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor"
        strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
        <path d={path} />
      </svg>
    </span>
  );
}
