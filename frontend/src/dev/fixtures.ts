import {
  ApiError,
  type Categories, type CategoryTotals, type MonthlySeries, type Savings, type Summary, type TransactionItem,
} from "../api";
import { fromSatang, toSatang } from "../money";

const as_of = "2026-12-13T09:00:00Z";
const period = { year_ce: 2026, year_be: 2569, month: 12 };
const summary: Summary = {
  ...period, as_of, income_baht: "28500.00", expense_baht: "11116.50",
  balance_baht: "17383.50", transaction_count: 18,
};
const categories: Categories = {
  expense: ["อาหาร", "เดินทาง", "ที่พัก", "บิลและบริการ", "การศึกษา", "สุขภาพ", "ชอปปิง", "บันเทิง", "อื่นๆ"],
  income: ["เงินเดือน", "ขายของ", "งานพิเศษ", "เงินได้รับ", "รายรับอื่นๆ"],
};
const entries: [TransactionItem["transaction_type"], string, string, string, string][] = [
  ["expense", "อาหาร", "ข้าวกะเพราไข่ดาว", "65.50", "13"],
  ["expense", "เดินทาง", "รถไฟฟ้าไปเรียน", "48.00", "13"],
  ["income", "งานพิเศษ", "รับค่าช่วยออกแบบ", "1000.00", "13"],
  ["expense", "ชอปปิง", "อุปกรณ์วาดภาพ", "325.00", "12"],
  ["expense", "บิลและบริการ", "ค่าโทรศัพท์", "399.00", "12"],
  ["income", "เงินเดือน", "เงินเดือน", "27500.00", "01"],
];
const transactions: TransactionItem[] = entries.map(([transaction_type, category, description, amount_baht, day], index) => ({
  id: index + 1, transaction_type, category, description, amount_baht,
  occurred_on: `2026-12-${day}`, created_at: as_of,
}));
const savings: Savings = {
  as_of,
  goal: {
    title: "เงินเก็บไปเที่ยวเชียงใหม่", target_baht: "12000.00", saved_baht: "4650.50",
    remaining_baht: "7349.50", progress_percent: "38.75", deadline: "2027-05-15",
  },
};
const breakdown = {
  expense: [
    ["ที่พัก", "4800.00", "43.18", 1], ["อาหาร", "2865.50", "25.78", 9],
    ["เดินทาง", "1448.00", "13.03", 3], ["การศึกษา", "1130.00", "10.17", 1],
    ["ชอปปิง", "474.00", "4.26", 1], ["บิลและบริการ", "399.00", "3.59", 1],
  ],
  income: [["เงินเดือน", "27500.00", "96.49", 1], ["งานพิเศษ", "1000.00", "3.51", 1]],
} satisfies Record<CategoryTotals["type"], [string, string, string, number][]>;

function categoryTotals(type: CategoryTotals["type"], current: boolean): CategoryTotals {
  const total_baht = current ? (type === "expense" ? summary.expense_baht : summary.income_baht) : "0.00";
  return {
    type, total_baht, total_satang: toSatang(total_baht), as_of,
    items: current ? breakdown[type].map(([category, amount_baht, share_percent, transaction_count]) => ({
      category, amount_baht, share_percent, transaction_count, amount_satang: toSatang(amount_baht),
    })) : [],
  };
}

function monthlyHistory(months: number): MonthlySeries {
  return {
    months, as_of,
    items: Array.from({ length: months }, (_, index) => {
      const month = 13 - months + index;
      const expense_satang = month === 12 ? toSatang(summary.expense_baht) : (8500 + month * 200) * 100;
      return {
        ...period, month, income_baht: summary.income_baht, income_satang: toSatang(summary.income_baht),
        expense_satang, expense_baht: fromSatang(expense_satang),
      };
    }),
  };
}

export function previewRead(path: string): unknown {
  const [url, query] = path.split("?");
  const params = new URLSearchParams(query);
  const current = params.get("month") === "2026-12";
  const kind = params.get("type");
  const type = kind === "income" || kind === "expense" ? kind : null;
  switch (url) {
    case "/api/me/summary": return summary;
    case "/api/me/categories": return categories;
    case "/api/me/savings": return savings;
    case "/api/me/analytics/monthly": return monthlyHistory(Number(params.get("months") ?? 6));
    case "/api/me/analytics/categories": return categoryTotals(type ?? "expense", current);
    case "/api/me/transactions/recent": return { items: transactions.slice(0, 5), as_of };
    case "/api/me/transactions": {
      const [year_ce, month] = (params.get("month") ?? "2026-12").split("-").map(Number);
      const items = current ? transactions.filter((item) => !type || item.transaction_type === type) : [];
      return { year_ce, year_be: year_ce + 543, month, items, as_of, type, limit: 100, truncated: false };
    }
    default: {
      const item = transactions.find(({ id }) => url === `/api/me/transactions/${id}`);
      if (!item) throw new ApiError(404, "NOT_FOUND");
      return item;
    }
  }
}
