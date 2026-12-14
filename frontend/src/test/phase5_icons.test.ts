import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { HUE_KEYS, ICON_KEYS, iconPath } from "../category_style";

// Vitest runs from frontend/; the dev server's fs allow-list stays limited to frontend/ and icons/.
const pythonStyle = readFileSync("../category_style.py", "utf8");
const css = readFileSync("src/index.css", "utf8");

const svgs = import.meta.glob("../../../icons/category-*.svg", { eager: true, query: "?raw", import: "default" }) as Record<string, string>;

function pythonKeys(): { icons: string[]; hues: string[] } {
  // Only DEFAULT_STYLE's entries: other ("icon", "hue") pairs (FALLBACK_STYLE) are not new keys.
  const defaultBlock = pythonStyle.match(/DEFAULT_STYLE = \{([\s\S]*?)\n\}/)?.[1] ?? "";
  const defaults = [...defaultBlock.matchAll(/\("([a-z-]+)", "([a-z]+)"\)/g)].map((match) => match[1]);
  const iconBlock = pythonStyle.match(/ICON_KEYS = \(([\s\S]*?)\n\)/)?.[1] ?? "";
  const extra = [...iconBlock.matchAll(/"([a-z-]+)"/g)].map((match) => match[1]);
  const hueBlock = pythonStyle.match(/HUE_KEYS = \(([^)]*)\)/)?.[1] ?? "";
  return { icons: [...defaults, ...extra], hues: [...hueBlock.matchAll(/"([a-z]+)"/g)].map((match) => match[1]) };
}

function block(selector: string): Record<string, string> {
  const start = css.indexOf(selector);
  const body = css.slice(css.indexOf("{", start) + 1, css.indexOf("\n}", start));
  return Object.fromEntries([...body.matchAll(/(--[a-z0-9-]+):\s*(#[0-9a-f]{6});/g)].map((match) => [match[1], match[2]]));
}

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5].map((index) => {
    const channel = parseInt(hex.slice(index, index + 2), 16) / 255;
    return channel <= 0.03928 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (light + 0.05) / (dark + 0.05);
}

describe("phase 5 category icons and hues", () => {
  it("matches the backend style lists exactly", () => {
    const backend = pythonKeys();
    expect(backend.icons).toHaveLength(26);
    expect([...ICON_KEYS]).toEqual(backend.icons);
    expect([...HUE_KEYS]).toEqual(backend.hues);
  });

  it("has one parseable single-path stroke SVG for every icon key", () => {
    for (const key of ICON_KEYS) {
      const source = svgs[`../../../icons/category-${key}.svg`];
      expect(source, key).toBeTruthy();
      expect(source).toContain('viewBox="0 0 24 24"');
      expect(source.match(/<path /g), key).toHaveLength(1);
      expect(source).toContain('stroke="currentColor"');
      expect(iconPath(key), key).toMatch(/^[Mm][0-9MmLlHhVvCcSsAaZz .,-]+$/);
    }
  });

  it("falls back to the other icon for an unknown key", () => {
    expect(iconPath("unknown")).toBe(iconPath("other"));
  });

  it.each([["@theme static", "light"], ['[data-theme="dark"]', "dark"]])("defines AA hue tokens in the %s block", (selector) => {
    const tokens = block(selector);
    const card = tokens["--color-card"];
    expect(card).toBeTruthy();
    for (const hue of HUE_KEYS) {
      const ink = tokens[`--color-hue-${hue}`];
      const soft = tokens[`--color-hue-${hue}-soft`];
      expect(ink, hue).toBeTruthy();
      expect(soft, hue).toBeTruthy();
      expect(contrast(ink, card), `${hue} on card`).toBeGreaterThanOrEqual(4.5);
      expect(contrast(ink, soft), `${hue} on soft`).toBeGreaterThanOrEqual(4.5);
    }
  });
});
