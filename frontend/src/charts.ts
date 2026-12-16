import {
  BarController,
  BarElement,
  CategoryScale,
  Chart,
  LinearScale,
  LineController,
  LineElement,
  PointElement,
  Tooltip,
} from "chart.js";
import type { MonthlySeries } from "./api";
import { baht, monthLabel } from "./money";

// Register only what the Analysis tab draws, keeping the lazy chunk small.
Chart.register(BarController, BarElement, LineController, LineElement, PointElement, CategoryScale, LinearScale, Tooltip);
Chart.defaults.font.family = '"IBM Plex Sans Thai", system-ui, sans-serif';
Chart.defaults.font.size = 12;

// Canvas needs the computed value. Read it again when the resolved theme changes.
export function chartColors() {
  const styles = getComputedStyle(document.documentElement);
  const token = (name: string) => styles.getPropertyValue(`--color-${name}`).trim();
  return {
    income: token("income"), expense: token("expense"),
    incomeInk: token("income-ink"), expenseInk: token("expense-ink"),
    line: token("line"), ink: token("ink"), muted: token("muted"), card: token("card"),
  };
}

// The canvas has its own text: it follows the phone's font size, up to what 12 months leave room for.
export function chartFontSize(): number {
  const root = Number(getComputedStyle(document.documentElement).fontSize.replace("px", "")) || 16;
  return Math.min(18, Math.max(12, root * 0.75));
}

// Satang only sizes bars. Every label and tooltip uses the API's decimal strings.
export function barData(series: MonthlySeries, colors = chartColors()) {
  return {
    labels: series.items.map((row) => monthLabel(row.month, row.year_be)),
    datasets: [
      // Solid against outlined: the red and the green are equally dark, so colour alone does not tell
      // them apart for everyone. The legend in Analysis.tsx draws the same two marks.
      { label: "รายจ่าย", data: series.items.map((row) => row.expense_satang), backgroundColor: colors.expense, borderRadius: 4 },
      { label: "รายรับ", data: series.items.map((row) => row.income_satang), backgroundColor: colors.card,
        borderColor: colors.income, borderWidth: 2, borderSkipped: false as const, borderRadius: 4 },
    ],
  };
}

export function barTooltip(series: MonthlySeries, datasetIndex: number, index: number): string {
  const row = series.items[index];
  return datasetIndex === 0 ? `รายจ่าย ${baht(row.expense_baht)}` : `รายรับ ${baht(row.income_baht)}`;
}
