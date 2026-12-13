import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ThemeToggle } from "../components/ThemeToggle";
import { initializeTheme } from "../theme";

const key = "mootun:theme";

function systemTheme(initial: boolean) {
  let dark = initial;
  const media = new EventTarget();
  Object.defineProperty(media, "matches", { get: () => dark });
  vi.stubGlobal("matchMedia", vi.fn(() => media));
  return (next: boolean) => {
    dark = next;
    act(() => { media.dispatchEvent(new Event("change")); });
  };
}

function applied() {
  return document.documentElement.dataset.theme;
}

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.unstubAllGlobals();
  initializeTheme();
});

describe("Mini App theme", () => {
  it("follows the device in real time and uses System for an unknown saved value", () => {
    const setDevice = systemTheme(true);
    localStorage.setItem(key, "sepia");
    initializeTheme();
    render(<ThemeToggle />);
    expect(applied()).toBe("dark");
    expect(screen.getByRole("radio", { name: "ระบบ", checked: true })).toBeTruthy();
    setDevice(false);
    expect(applied()).toBe("light");
    setDevice(true);
    expect(applied()).toBe("dark");
  });

  it.each([["light", "สว่าง"], ["dark", "มืด"], ["system", "ระบบ"]])(
    "remembers %s after reopening",
    (value, label) => {
      const setDevice = systemTheme(value === "light");
      initializeTheme();
      const { unmount } = render(<ThemeToggle />);
      fireEvent.click(screen.getByRole("radio", { name: label }));
      expect(localStorage.getItem(key)).toBe(value);

      unmount();
      initializeTheme();
      render(<ThemeToggle />);
      expect(screen.getByRole("radio", { name: label, checked: true })).toBeTruthy();
      setDevice(true);
      expect(applied()).toBe(value === "light" ? "light" : "dark");
      setDevice(false);
      expect(applied()).toBe(value === "dark" ? "dark" : "light");
    },
  );

  it("falls back to light with no device preference API", () => {
    vi.stubGlobal("matchMedia", undefined);
    initializeTheme();
    expect(applied()).toBe("light");
  });

  it("updates theme-color from the applied canvas token", () => {
    const meta = document.createElement("meta");
    meta.name = "theme-color";
    const style = document.createElement("style");
    style.textContent = ':root{--color-canvas:#f3eee9}[data-theme="dark"]{--color-canvas:#1a1216}';
    document.head.append(meta, style);
    try {
      const setDevice = systemTheme(false);
      initializeTheme();
      expect(meta.content).toBe("#f3eee9");
      setDevice(true);
      expect(meta.content).toBe("#1a1216");
    } finally {
      meta.remove();
      style.remove();
    }
  });
});
