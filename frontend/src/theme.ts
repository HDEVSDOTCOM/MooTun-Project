import { useSyncExternalStore } from "react";

export type ThemePreference = "system" | "light" | "dark";
export type ResolvedTheme = Exclude<ThemePreference, "system">;

export const transactionColors = {
  expense: { text: "text-expense-ink", fill: "bg-expense", soft: "bg-expense-soft" },
  income: { text: "text-income-ink", fill: "bg-income", soft: "bg-income-soft" },
  transfer: { text: "text-ink", fill: "bg-ink", soft: "bg-track" },
};

const STORAGE_KEY = "mootun:theme";
const COLOR_SCHEME = "(prefers-color-scheme: dark)";
let preference: ThemePreference = "system";
let resolved: ResolvedTheme = "light";
let system: MediaQueryList | undefined;
const listeners = new Set<() => void>();

function readPreference(): ThemePreference {
  try {
    const value = window.localStorage.getItem(STORAGE_KEY);
    return value === "light" || value === "dark" ? value : "system";
  } catch {
    return "system";
  }
}

function applyTheme() {
  resolved = preference === "system" ? (system?.matches ? "dark" : "light") : preference;
  const root = document.documentElement;
  root.dataset.theme = resolved;
  const canvas = getComputedStyle(root).getPropertyValue("--color-canvas").trim();
  if (canvas) document.querySelector('meta[name="theme-color"]')?.setAttribute("content", canvas);
  listeners.forEach((listener) => listener());
}

export function initializeTheme() {
  system?.removeEventListener("change", applyTheme);
  preference = readPreference();
  system = window.matchMedia?.(COLOR_SCHEME);
  system?.addEventListener("change", applyTheme);
  applyTheme();
}

export function setThemePreference(value: ThemePreference) {
  preference = value;
  try {
    window.localStorage.setItem(STORAGE_KEY, value);
  } catch {
    // The current session can still change theme when browser storage is blocked.
  }
  applyTheme();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

export function useThemePreference() {
  return useSyncExternalStore(subscribe, () => preference);
}

export function useResolvedTheme() {
  return useSyncExternalStore(subscribe, () => resolved);
}
