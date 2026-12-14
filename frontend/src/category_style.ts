// Mirrors category_style.py: the icons and colours a category may use.
// phase5_icons.test.ts checks the two lists stay identical.

const sources = import.meta.glob("../../icons/category-*.svg", { eager: true, query: "?raw", import: "default" }) as Record<string, string>;

export const ICON_KEYS = [
  "food", "transport", "housing", "bills", "education", "health", "shopping", "entertainment", "other",
  "salary", "sales", "freelance", "received", "other-income",
  "coffee", "pets", "gifts", "games", "clothes", "phone",
  "fitness", "travel", "music", "beauty", "groceries", "family",
] as const;

export const HUE_KEYS = ["orange", "blue", "teal", "slate", "indigo", "cyan", "violet", "amber", "grey", "green"] as const;

export type IconKey = (typeof ICON_KEYS)[number];
export type HueKey = (typeof HUE_KEYS)[number];

export function isIconKey(value: string): value is IconKey {
  return (ICON_KEYS as readonly string[]).includes(value);
}

export function isHueKey(value: string): value is HueKey {
  return (HUE_KEYS as readonly string[]).includes(value);
}

/** The single path of icons/category-<key>.svg; unknown keys fall back to "other". */
export function iconPath(key: string): string {
  const source = sources[`../../icons/category-${isIconKey(key) ? key : "other"}.svg`];
  return source?.match(/<path d="([^"]+)"/)?.[1] ?? "";
}
