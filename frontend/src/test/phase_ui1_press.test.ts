import { expect, it } from "vitest";

const sources = import.meta.glob<string>("../{components,routes}/*.tsx", { query: "?raw", import: "default", eager: true });
const lines = Object.entries(sources).flatMap(([file, text]) => text.split("\n").map((line) => ({ file, line })));

// Tailwind 4 writes active:scale-* to `scale`, not `transform`: a transition list without it snaps.
it("names `scale` in the transition wherever a press scales", () => {
  const pressed = lines.filter(({ line }) => line.includes("active:scale-"));
  expect(pressed.map(({ file }) => file.split("/").pop()).sort())
    .toEqual(["MonthPicker.tsx", "Settings.tsx", "Shortcuts.tsx", "TabBar.tsx", "ui.tsx"]);
  for (const { file, line } of pressed) expect(line, file).toContain("transition-[scale,");
});

it("changes colour, not size, on a pressed tab, checklist row and account row", () => {
  for (const file of ["TabBar.tsx", "Checklist.tsx", "AccountsSheet.tsx"]) {
    const rows = lines.filter((row) => row.file.endsWith(`/${file}`) && row.line.includes("active:bg-track"));
    expect(rows, file).toHaveLength(1);
    expect(rows[0].line).toContain("transition-colors duration-100");
    expect(rows[0].line).not.toContain("active:scale-");
  }
});
