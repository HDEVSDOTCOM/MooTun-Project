import { readFileSync } from "node:fs";
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { CardTitle, Segmented } from "../components/ui";

afterEach(cleanup);

const css = readFileSync("src/index.css", "utf8");
const token = (name: string) => css.match(new RegExp(`--${name}: ([^;]+);`))![1];

// A length of index.css in px, for a screen width and a root font size.
function px(value: string, screenWidth: number, root: number): number {
  const numbers = value.replace(/([\d.]+)rem/g, (_, n) => String(Number(n) * root))
    .replace(/([\d.]+)vw/g, (_, n) => String(Number(n) / 100 * screenWidth))
    .replace(/([\d.]+)px/g, "$1");
  return Function("min", "max", `return ${numbers}`)(Math.min, Math.max) as number;
}

const SCREENS = [320, 360, 375, 393, 430, 768];

describe("sizes that follow the phone's font size", () => {
  it.each([
    ["spacing-gutter", 20], ["spacing-tap", 44], ["spacing-icon", 36], ["tab-label", 12],
    ["tab-bar-height", 56], ["tab-action", 44], ["tab-action-column", 52], ["tab-action-rise", 14],
  ])("--%s is %ipx on every screen at the normal font size", (name, size) => {
    for (const width of SCREENS) expect(px(token(name), width, 16), `${width}px`).toBeCloseTo(size, 5);
  });

  it("leaves most of a 320px screen to the text at 200%", () => {
    const gutter = px(token("spacing-gutter"), 320, 32);
    expect(320 - 4 * gutter).toBeGreaterThanOrEqual(240); // The page's own margins and a card's.
    expect(px(token("spacing-tap"), 320, 32)).toBeGreaterThanOrEqual(44);
  });

  it("keeps each tab label on one line, inside its own column", () => {
    const widest = 3.465; // "การออม" in em, IBM Plex Sans Thai Medium.
    for (const root of [16, 20.8, 32]) {
      for (const width of SCREENS) {
        const column = (Math.min(width, 36 * root) - px(token("tab-action-column"), width, root)) / 6;
        const label = px(token("tab-label"), width, root);
        expect(label * widest, `${width}px at ${root}px`).toBeLessThan(column);
        expect(label).toBeGreaterThanOrEqual(12);
      }
    }
  });
});

describe("Thai words", () => {
  it("break only as a last resort, and never to make room for a neighbour", () => {
    const body = css.match(/\r?\n\r?\nbody \{([^}]*)\}/)![1];
    expect(body).toContain("overflow-wrap: break-word;");
    expect(css).not.toContain("overflow-wrap: anywhere");
  });

  it("stay whole in choices and titles, which take another line instead", () => {
    render(<>
      <Segmented label="ประเภท" value="a" onChange={() => {}} options={[{ value: "a", label: "รายจ่าย" }, { value: "b", label: "รายรับ" }]} />
      <CardTitle action={<a href="/x">ดูทั้งหมด</a>}>รายการล่าสุด</CardTitle>
    </>);
    expect(screen.getByRole("radiogroup").classList.contains("flex-wrap")).toBe(true);
    for (const radio of screen.getAllByRole("radio")) expect(radio.classList.contains("whitespace-nowrap")).toBe(true);
    expect(screen.getByRole("heading").parentElement!.classList.contains("flex-wrap")).toBe(true);
  });
});
