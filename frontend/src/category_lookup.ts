import { createContext, useContext } from "react";
import type { Categories, TransactionItem } from "./api";
import { isHueKey, isIconKey, type HueKey, type IconKey } from "./category_style";

type Kind = TransactionItem["transaction_type"];

/** How a user's own category looks. The 14 defaults keep their fixed tokens in CategoryIcon. */
export interface CategoryLook {
  icon: IconKey;
  hue: HueKey;
}

export interface CategoryLookup {
  byType: ReadonlyMap<string, CategoryLook>;
  byName: ReadonlyMap<string, CategoryLook>;
}

export const EMPTY_LOOKUP: CategoryLookup = { byType: new Map(), byName: new Map() };

const typeKey = (type: Kind, name: string) => `${type}\u0000${name}`;

/** name -> {icon, hue} for the user's own categories; unknown icons or hues are ignored. */
export function buildCategoryLookup(data: Categories | null | undefined): CategoryLookup {
  const items = data?.items;
  if (!Array.isArray(items) || items.length === 0) return EMPTY_LOOKUP;
  const byType = new Map<string, CategoryLook>();
  const byName = new Map<string, CategoryLook>();
  for (const item of items) {
    if (!item || item.is_default || typeof item.name !== "string") continue;
    if (item.transaction_type !== "expense" && item.transaction_type !== "income") continue;
    if (typeof item.icon !== "string" || typeof item.hue !== "string") continue;
    if (!isIconKey(item.icon) || !isHueKey(item.hue)) continue;
    const look = { icon: item.icon, hue: item.hue };
    byType.set(typeKey(item.transaction_type, item.name), look);
    if (!byName.has(item.name)) byName.set(item.name, look);
  }
  return byType.size ? { byType, byName } : EMPTY_LOOKUP;
}

/** The names a picker offers for one type: all but the defaults the user hid. */
export function visibleCategories(data: Categories, kind: "expense" | "income"): string[] {
  const hidden = new Set(
    data.items?.filter((item) => item.hidden && item.transaction_type === kind).map((item) => item.name));
  return hidden.size ? data[kind].filter((name) => !hidden.has(name)) : data[kind];
}

export function findCategoryLook(lookup: CategoryLookup, name: string, type?: Kind): CategoryLook | null {
  return (type ? lookup.byType.get(typeKey(type, name)) : undefined) ?? lookup.byName.get(name) ?? null;
}

// Filled by CategoryLookupProvider (categories.tsx); without it only the defaults have styles.
export const CategoryLookupContext = createContext<CategoryLookup>(EMPTY_LOOKUP);

export function useCategoryLookup(): CategoryLookup {
  return useContext(CategoryLookupContext);
}
