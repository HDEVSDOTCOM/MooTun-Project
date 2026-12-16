import { readFileSync } from "node:fs";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { Amount } from "../components/Amount";
import { CategoryIcon, categoryColor } from "../components/CategoryIcon";
import { DeltaPill } from "../components/DeltaPill";

afterEach(cleanup);

describe("financial components", () => {
  it.each([
    ["expense", "12345.06", "−฿12,345.06", "text-expense-ink"],
    ["income", "12345.06", "+฿12,345.06", "text-income-ink"],
    ["balance", "0.00", "+฿0.00", ""],
    ["balance", "-10.50", "ติดลบ −฿10.50", "text-expense-ink"],
  ] as const)("formats a %s amount with an exact sign and satang", (kind, value, text, color) => {
    const { container } = render(<Amount value={value} kind={kind} />);
    const amount = container.firstElementChild!;
    expect(amount.textContent).toBe(text);
    expect(amount.classList.contains("font-bold")).toBe(true);
    if (color) expect(amount.classList.contains(color)).toBe(true);
    expect(amount.lastElementChild?.textContent).toBe(value.slice(-3));
    expect(amount.lastElementChild?.classList.contains("text-[max(0.6em,0.75rem,12px)]")).toBe(true);
  });

  it("uses the Other SVG and token for an unknown category", () => {
    const { container } = render(<><CategoryIcon category="อื่นๆ" /><CategoryIcon category="หมวดใหม่" /></>);
    const paths = [...container.querySelectorAll("svg path")].map((path) => path.getAttribute("d"));
    expect(paths).toHaveLength(2);
    expect(paths[0]).toBeTruthy();
    expect(paths[1]).toBe(paths[0]);
    expect(categoryColor("หมวดใหม่")).toBe(categoryColor("อื่นๆ"));
  });

  it("includes the direction in Thai alongside the delta arrow", () => {
    const { rerender } = render(<DeltaPill direction="up" percent="12" />);
    expect(screen.getByText("มากกว่าเดือนก่อน 12%")).toBeTruthy();
    rerender(<DeltaPill direction="down" percent="5.5" />);
    expect(screen.getByText("น้อยกว่าเดือนก่อน 5.5%")).toBeTruthy();
  });
});

function tokens(block: string) {
  return Object.fromEntries([...block.matchAll(/--color-([\w-]+):\s*(#[0-9a-f]{6});/gi)].map(([, name, hex]) => [name, hex]));
}

function luminance(hex: string) {
  const [red, green, blue] = [1, 3, 5].map((offset) => {
    const channel = Number.parseInt(hex.slice(offset, offset + 2), 16) / 255;
    return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
  });
  return red * 0.2126 + green * 0.7152 + blue * 0.0722;
}

const css = readFileSync("src/index.css", "utf8");
const light = tokens(css.match(/@theme static\s*\{([^}]*)\}/)?.[1] ?? "");
const dark = tokens(css.match(/\[data-theme="dark"\]\s*\{([^}]*)\}/)?.[1] ?? "");

const textPairs = [
  ...["canvas", "card", "inset"].flatMap((surface) => ["ink", "ink-2", "muted", "brand"].map((ink) => [ink, surface])),
  ["on-brand", "brand"], ["card", "ink"], ["ink-2", "track"], ["ink", "brand-soft"], ["brand", "brand-soft"],
  ["expense-ink", "expense-soft"], ["on-expense", "expense-ink"], ["income-ink", "income-soft"],
  ["expense-ink", "track"], ["income-ink", "track"],
  ...["card", "hero-tile"].flatMap((surface) => [["income-ink", surface], ["expense-ink", surface]]),
  ["on-hero-tile", "hero-tile"],
  ...["summary", "analysis", "savings"].map((tab) => [`on-hero-${tab}`, `hero-${tab}`]),
];
const categoryColors = [
  "food", "transport", "housing", "bills", "education", "health", "shopping",
  "entertainment", "other", "salary", "sales", "freelance", "received", "other-income",
];
// Dividers are decorative. These borders and graphics carry a control, category or value.
const graphicPairs = [
  ["control-line", "inset"], ["control-line", "card"], ["brand", "canvas"], ["brand", "card"],
  ["expense-ink", "expense-soft"], ["income", "card"], ["expense", "card"],
  ["income", "track"], ["expense", "track"],
  ...categoryColors.flatMap((name) => [[name, `${name}-soft`], [name, "track"]]),
];

describe.each([{ name: "light", theme: light }, { name: "dark", theme: dark }])("$name contrast", ({ theme }) => {
  const check = (pairs: string[][], minimum: number) => {
    for (const [foreground, background] of pairs) {
      expect(theme[foreground], foreground).toBeDefined();
      expect(theme[background], background).toBeDefined();
      const [a, b] = [luminance(theme[foreground]), luminance(theme[background])];
      expect((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05), `${foreground} on ${background}`).toBeGreaterThanOrEqual(minimum);
    }
  };
  it("meets 4.5:1 for text, including every hero and nested tiles", () => check(textPairs, 4.5));
  it("meets 3:1 for icons, category bars and control borders", () => check(graphicPairs, 3));
});
