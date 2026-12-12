import {
  BarController,
  BarElement,
  CategoryScale,
  Chart,
  LinearScale,
  Tooltip,
} from "chart.js";
import type { MonthlySeries } from "./api";
import { baht, monthLabel } from "./money";

// Register only what the Analysis tab draws, keeping the lazy chunk small.
Chart.register(BarController, BarElement, CategoryScale, LinearScale, Tooltip);
Chart.defaults.font.family = '"IBM Plex Sans Thai", system-ui, sans-serif';
Chart.defaults.font.size = 12;
Chart.defaults.color = "#766b70";

// Canvas cannot read CSS variables; keep in step with @theme in index.css.
// Spending leads in the brand accent; income stays a quiet green beside it.
export const COLORS = { income: "#a9d6c2", expense: "#d81b72", line: "rgba(43, 34, 38, 0.1)" };

// Satang only sizes bars. Every label and tooltip uses the API's decimal strings.
export function barData(series: MonthlySeries) {
  return {
    labels: series.items.map((row) => monthLabel(row.month, row.year_be)),
    datasets: [
      { label: "รายจ่าย", data: series.items.map((row) => row.expense_satang), backgroundColor: COLORS.expense, borderRadius: 4 },
      { label: "รายรับ", data: series.items.map((row) => row.income_satang), backgroundColor: COLORS.income, borderRadius: 4 },
    ],
  };
}

export function barTooltip(series: MonthlySeries, datasetIndex: number, index: number): string {
  const row = series.items[index];
  return datasetIndex === 0 ? `รายจ่าย ${baht(row.expense_baht)}` : `รายรับ ${baht(row.income_baht)}`;
}
