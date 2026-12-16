import type { TransactionItem } from "../api";
import { findCategoryLook, useCategoryLookup, type CategoryLook } from "../category_lookup";
import { iconPath } from "../category_style";

type Kind = TransactionItem["transaction_type"];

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

// A user's own category (look) uses its hue token; the 14 defaults never change.
function tokens(category: string, look?: CategoryLook | null) {
  const name = categories.get(category);
  if (!name && look) {
    return { icon: look.icon, color: `var(--color-hue-${look.hue})`, soft: `var(--color-hue-${look.hue}-soft)` };
  }
  const key = name ?? "other";
  return { icon: key, color: `var(--color-${key})`, soft: `var(--color-${key}-soft)` };
}

export function categoryColor(category: string, look?: CategoryLook | null): string {
  return look ? tokens(category, look).color : `var(--color-${categoryKey(category)})`;
}

/** The look of a category name for the signed-in user (null for defaults and unknown names). */
export function useCategoryLook(category: string, type?: Kind): CategoryLook | null {
  return findCategoryLook(useCategoryLookup(), category, type);
}

export function CategoryIcon({ category, type, look }: {
  category: string;
  type?: Kind;
  // Pass the look directly where the categories list is at hand (the add/edit pickers).
  look?: CategoryLook | null;
}) {
  const lookup = useCategoryLookup();
  const style = tokens(category, look === undefined ? findCategoryLook(lookup, category, type) : look);
  return (
    <span
      aria-hidden="true"
      className="grid size-icon shrink-0 place-items-center rounded-xl"
      style={{ color: style.color, backgroundColor: style.soft }}
    >
      <svg className="size-5/9" viewBox="0 0 24 24" fill="none" stroke="currentColor"
        strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
        <path d={iconPath(style.icon)} />
      </svg>
    </span>
  );
}
