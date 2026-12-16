import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { Amount, amountRem, fitAmount } from "../components/Amount";
import { signedBaht, type AmountKind } from "../money";

afterEach(cleanup);

// The CSS of fitAmount worked out in px, for a container and a root font size.
function px(css: string, container: number, root: number): number {
  const numbers = css.replace(/([\d.]+)rem/g, (_, n) => String(Number(n) * root))
    .replace(/([\d.]+)cqi/g, (_, n) => String(Number(n) / 100 * container)).replace(/([\d.]+)px/g, "$1");
  return Function("min", "max", `return ${numbers}`)(Math.min, Math.max) as number;
}

// The width on screen, from the real advances of IBM Plex Sans Thai Bold.
function drawnWidth(value: string, kind: AmountKind, size: number, root: number): number {
  const { whole, negative } = signedBaht(value, kind);
  const small = Math.max(0.6 * size, 0.75 * root, 12);
  const baht = [...whole].reduce((sum, glyph) => sum + (glyph === "฿" ? 0.665 : glyph === "," ? 0.31 : 0.6), 0);
  return baht * size + (1.51 + (kind === "balance" && negative ? 2.77 : 0)) * small;
}

describe("Amount", () => {
  it("keeps the satang and the ติดลบ label at 0.6 of the baht, and never below 12px", () => {
    const { container } = render(<Amount value="-10.50" kind="balance" />);
    const small = [...container.querySelectorAll("span span")];
    expect(small.map((node) => node.textContent)).toEqual(["ติดลบ ", ".50"]);
    // 0.75rem grows with the phone's own font size; 12px holds when that is smaller than normal.
    for (const node of small) expect(node.classList.contains("text-[max(0.6em,0.75rem,12px)]")).toBe(true);
  });

  it.each([
    ["0.00", "฿0.00", ""], ["34488.75", "฿34,488.75", ""], ["-840.00", "−฿840.00", "text-expense-ink"],
    ["-90071992547409931.99", "−฿90,071,992,547,409,931.99", "text-expense-ink"],
  ])("signs a standing figure only below zero: %s", (value, text, color) => {
    const { container } = render(<Amount value={value} kind="total" />);
    const amount = container.firstElementChild!;
    expect(amount.textContent).toBe(text);
    expect(amount.classList.contains("text-expense-ink")).toBe(color !== "");
    expect(amount.classList.contains("text-income-ink")).toBe(false);
  });

  it.each([
    ["17383.50", "balance"], ["-10.50", "balance"], ["-999999999.99", "balance"], ["999999999.99", "balance"],
    ["11116.50", "expense"], ["999999999.99", "expense"], ["0.00", "income"],
  ] as const)("fits %s as %s in any container, at the normal and at larger font sizes", (value, kind) => {
    const fit = fitAmount(value, kind, "2.75rem, max(12cqi, 1.86rem)", "1rem");
    for (const root of [14, 16, 20.8, 32]) {
      for (const width of [190, 248, 303, 600]) {
        const size = px(fit, width, root);
        expect(size).toBeGreaterThan(0);
        expect(size).toBeLessThanOrEqual(2.75 * root);
        expect(drawnWidth(value, kind, size, root)).toBeLessThanOrEqual(width - root + 0.1);
      }
    }
  });

  it("does not make the month's result smaller when the phone's font is 30% larger", () => {
    const fit = fitAmount("17383.50", "balance", "2.75rem, max(12cqi, 1.86rem)", "1rem");
    // The hero's inside at 320 and 375px, at 100% and then at 130%.
    for (const [normal, large] of [[248, 248], [303, 290]]) {
      expect(px(fit, large, 20.8)).toBeGreaterThanOrEqual(px(fit, normal, 16));
    }
  });

  it("asks for more room for a longer or a negative amount", () => {
    expect(amountRem("1234567.00", "income")).toBeGreaterThan(amountRem("11116.50", "income"));
    expect(amountRem("-10.50", "balance")).toBeGreaterThan(amountRem("10.50", "balance"));
    // Two tiles of five digits, with their padding, still fit side by side at 320px (120px each).
    expect((amountRem("28500.00", "income") + 1.25) * 16).toBeLessThanOrEqual(120);
  });
});
