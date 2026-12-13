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

// Satang only sizes bars. Every label and tooltip uses the API's decimal strings.
export function barData(series: MonthlySeries, colors = chartColors()) {
  return {
    labels: series.items.map((row) => monthLabel(row.month, row.year_be)),
    datasets: [
      { label: "รายจ่าย", data: series.items.map((row) => row.expense_satang), backgroundColor: colors.expense, borderRadius: 4 },
      { label: "รายรับ", data: series.items.map((row) => row.income_satang), backgroundColor: colors.income, borderRadius: 4 },
    ],
  };
}

export function barTooltip(series: MonthlySeries, datasetIndex: number, index: number): string {
  const row = series.items[index];
  return datasetIndex === 0 ? `รายจ่าย ${baht(row.expense_baht)}` : `รายรับ ${baht(row.income_baht)}`;
}
