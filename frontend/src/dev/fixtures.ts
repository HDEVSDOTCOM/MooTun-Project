import {
  ApiError,
  type AccountItem, type AiConsent, type Categories, type CategoryItem, type CategoryTotals, type DailyAnalytics, type DailyTotal, type Insights,
  type MonthlySeries, type Onboarding, type Savings, type SheetLink, type SheetState, type Summary, type TransactionItem,
} from "../api";
import { fromSatang, monthParam, toSatang } from "../money";
import { previewSheet, type PreviewScenario } from "./mode";

// messages.AI_FREE_TIER_NOTICE: the longest text the AI step can show.
const AI_FREE_TIER_NOTICE = "ตอนนี้เป็นบริการแบบฟรี ผู้ให้บริการอาจนำสิ่งที่ส่งไปพัฒนาบริการและให้คนเปิดอ่านได้ อย่าส่งข้อมูลส่วนตัวหรือข้อมูลลับ (สำหรับอายุ 18 ปีขึ้นไป)";
const as_of = "2026-12-13T09:00:00Z";
const today = "2026-12-13";
const currentMonth = today.slice(0, 7);
// Same shape as GET /api/me/categories: the 14 defaults (category_style.DEFAULT_STYLE), then
// two of the preview user's own categories so pickers and icons show both kinds.
const defaultStyles: [CategoryItem["transaction_type"], string, string, string][] = [
  ["expense", "อาหาร", "food", "orange"], ["expense", "เดินทาง", "transport", "blue"],
  ["expense", "ที่พัก", "housing", "teal"], ["expense", "บิลและบริการ", "bills", "slate"],
  ["expense", "การศึกษา", "education", "indigo"], ["expense", "สุขภาพ", "health", "cyan"],
  ["expense", "ชอปปิง", "shopping", "violet"], ["expense", "บันเทิง", "entertainment", "amber"],
  ["expense", "อื่นๆ", "other", "grey"], ["income", "เงินเดือน", "salary", "green"],
  ["income", "ขายของ", "sales", "teal"], ["income", "งานพิเศษ", "freelance", "blue"],
  ["income", "เงินได้รับ", "received", "green"], ["income", "รายรับอื่นๆ", "other-income", "grey"],
];
const userCategories: CategoryItem[] = [
  { id: 1, name: "กาแฟ", transaction_type: "expense", icon: "coffee", hue: "amber", keywords: ["กาแฟ", "ลาเต้"], is_default: false },
  { id: 2, name: "สัตว์เลี้ยง", transaction_type: "expense", icon: "pets", hue: "teal", keywords: ["อาหารแมว"], is_default: false },
];
const categoryItems: CategoryItem[] = [
  ...defaultStyles.map(([transaction_type, name, icon, hue]) => (
    { id: null, name, transaction_type, icon, hue, keywords: [], is_default: true, hidden: false })),
  ...userCategories,
];
const categories: Categories = {
  expense: categoryItems.filter((item) => item.transaction_type === "expense").map((item) => item.name),
  income: categoryItems.filter((item) => item.transaction_type === "income").map((item) => item.name),
  items: categoryItems,
};
type Entry = [day: number, type: TransactionItem["transaction_type"], category: string, description: string, amount: string, time?: string];
const december: Entry[] = [
  [13, "expense", "อาหาร", "ข้าวกะเพราไข่ดาว", "65.50", "12:30"],
  [13, "expense", "เดินทาง", "รถไฟฟ้าไปเรียน", "48.00", "08:15"],
  [13, "income", "งานพิเศษ", "รับค่าช่วยออกแบบ", "1000.00"],
  [12, "expense", "ชอปปิง", "อุปกรณ์วาดภาพ", "325.00"],
  [12, "expense", "บิลและบริการ", "ค่าโทรศัพท์", "399.00"],
  [11, "expense", "อาหาร", "ซื้อของทำกับข้าว", "460.00"],
  [9, "expense", "เดินทาง", "เติมบัตรรถไฟฟ้า", "480.00"],
  [9, "expense", "อาหาร", "ซื้อผลไม้และขนม", "405.00"],
  [9, "expense", "การศึกษา", "หนังสือเรียน", "1130.00"],
  [8, "expense", "อาหาร", "มื้อเย็นกับเพื่อน", "350.00"],
  [8, "expense", "ชอปปิง", "สมุดจด", "149.00"],
  [6, "expense", "อาหาร", "ของสดตลาดนัด", "380.00"],
  [5, "expense", "อาหาร", "ของกินประจำสัปดาห์", "410.00"],
  [4, "expense", "เดินทาง", "ค่ารถกลับบ้าน", "920.00"],
  [4, "expense", "อาหาร", "ข้าวกับครอบครัว", "320.00"],
  [2, "expense", "อาหาร", "ข้าวและกาแฟ", "265.00"],
  [1, "expense", "อาหาร", "มื้อกลางวัน", "210.00"],
  [1, "expense", "ที่พัก", "ค่าห้อง", "4800.00"],
  [1, "income", "เงินเดือน", "เงินเดือน", "27500.00"],
];
const november: Entry[] = [
  [29, "expense", "ชอปปิง", "รองเท้าไปเรียน", "690.00"],
  [26, "expense", "อาหาร", "ซื้อของทำกับข้าว", "550.50"],
  [22, "expense", "บิลและบริการ", "ค่าน้ำและค่าไฟ", "640.00"],
  [20, "income", "งานพิเศษ", "รับค่าช่วยจัดงาน", "750.00"],
  [17, "expense", "อาหาร", "มื้อเย็นกับเพื่อน", "340.00"],
  [13, "expense", "อาหาร", "ซื้อของทำกับข้าว", "520.25"],
  [11, "expense", "บิลและบริการ", "ค่าโทรศัพท์", "399.00"],
  [9, "expense", "เดินทาง", "ค่ารถกลับบ้าน", "870.00"],
  [7, "expense", "อาหาร", "ของสดตลาดนัด", "745.00"],
  [4, "expense", "การศึกษา", "อุปกรณ์ทำรายงาน", "910.00"],
  [2, "expense", "อาหาร", "ข้าวและกาแฟ", "180.00"],
  [1, "expense", "ที่พัก", "ค่าห้อง", "4800.00"],
  [1, "income", "เงินเดือน", "เงินเดือน", "27500.00"],
];

function monthEntries(month: string, entries: Entry[], startId: number): TransactionItem[] {
  return entries.map(([day, transaction_type, category, description, amount_baht, time], index) => {
    const date = `${month}-${String(day).padStart(2, "0")}`;
    return { id: startId + index, transaction_type, category, description, amount_baht,
      occurred_on: date, occurred_time: time ?? null, created_at: `${date}T08:00:00Z` };
  });
}

const fullTransactions = [...monthEntries(currentMonth, december, 1), ...monthEntries("2026-11", november, 101)];
const previewTransfer: TransactionItem = {
  id: 301, transaction_type: "transfer", amount_baht: "500.00", category: "โอน",
  description: null, occurred_on: today, occurred_time: "13:15", created_at: as_of,
  account_id: null, to_account_id: 2,
};

function accountsFor(transactions: TransactionItem[], scenario: PreviewScenario) {
  const full = scenario === "full";
  const main: AccountItem = {
    id: full ? 1 : null, name: "บัญชีหลัก", kind: "cash", icon: "other", hue: "violet",
    opening_balance_baht: "0.00",
    balance_baht: fromSatang(sum(transactions, "income") - sum(transactions, "expense") - sum(transactions, "transfer")),
    archived: false, is_main: true, sort: 0,
  };
  const custom: AccountItem[] = [
    { id: 2, name: "เงินเก็บ", kind: "savings", icon: "received", hue: "teal",
      opening_balance_baht: "2750.50", balance_baht: "3250.50", archived: false, is_main: false, sort: 1 },
    { id: 3, name: "บัตรเครดิต", kind: "debt", icon: "bills", hue: "slate",
      opening_balance_baht: "-840.00", balance_baht: "-840.00", archived: false, is_main: false, sort: 2 },
  ];
  return { items: full ? [main, ...custom] : [main] };
}
const goal: Savings["goal"] = {
  title: "เงินเก็บไปเที่ยวเชียงใหม่", target_baht: "12000.00", saved_baht: "4650.50",
  remaining_baht: "7349.50", progress_percent: "38.75", deadline: "2027-05-15",
};

function monthRows(transactions: TransactionItem[], month: string): TransactionItem[] {
  return transactions.filter(({ occurred_on }) => occurred_on.slice(0, 7) === month);
}

function sum(rows: TransactionItem[], kind: TransactionItem["transaction_type"]): number {
  return rows.reduce((total, row) => row.transaction_type === kind ? total + toSatang(row.amount_baht) : total, 0);
}

function totals(rows: TransactionItem[]): Pick<DailyTotal, "income_baht" | "expense_baht" | "income_satang" | "expense_satang"> {
  const income_satang = sum(rows, "income");
  const expense_satang = sum(rows, "expense");
  return { income_satang, expense_satang, income_baht: fromSatang(income_satang), expense_baht: fromSatang(expense_satang) };
}

function summary(rows: TransactionItem[]): Summary {
  const { income_baht, expense_baht, income_satang, expense_satang } = totals(rows);
  return {
    year_ce: 2026, year_be: 2569, month: 12, as_of, income_baht, expense_baht,
    balance_baht: fromSatang(income_satang - expense_satang), transaction_count: rows.filter((row) => row.transaction_type !== "transfer").length,
  };
}

function categoryTotals(rows: TransactionItem[], type: CategoryTotals["type"]): CategoryTotals {
  const total_satang = sum(rows, type);
  const total = BigInt(total_satang);
  const items = categories[type].flatMap((category) => {
    const matches = rows.filter((row) => row.transaction_type === type && row.category === category);
    if (!matches.length) return [];
    const amount_satang = sum(matches, type);
    const share = (BigInt(amount_satang) * 10000n + total / 2n) / total;
    return [{ category, amount_satang, amount_baht: fromSatang(amount_satang), transaction_count: matches.length,
      share_percent: fromSatang(Number(share)) }];
  }).sort((a, b) => b.amount_satang - a.amount_satang);
  return { type, total_baht: fromSatang(total_satang), total_satang, as_of, items };
}

function monthlyHistory(transactions: TransactionItem[], months: number): MonthlySeries {
  return {
    months, as_of,
    items: Array.from({ length: months }, (_, index) => {
      const month = 13 - months + index;
      return { year_ce: 2026, year_be: 2569, month, ...totals(monthRows(transactions, monthParam(2026, month))) };
    }),
  };
}

function monthDays(transactions: TransactionItem[], month: string): DailyTotal[] {
  const [year, monthNumber] = month.split("-").map(Number);
  const length = new Date(Date.UTC(year, monthNumber, 0)).getUTCDate();
  const rows = monthRows(transactions, month);
  return Array.from({ length }, (_, index) => {
    const date = `${month}-${String(index + 1).padStart(2, "0")}`;
    return { date, ...totals(rows.filter((item) => item.occurred_on === date)) };
  });
}

function dailyAnalytics(transactions: TransactionItem[], month: string): DailyAnalytics {
  if (month.length !== 7 || !/^(?:19|20)[0-9]{2}-(?:0[1-9]|1[0-2])$/.test(month)) {
    throw new ApiError(422, "INVALID_FIELD", "month", "กรุณาระบุเดือนในรูปแบบ YYYY-MM ให้ถูกต้อง");
  }
  const [year, monthNumber] = month.split("-").map(Number);
  const previous_month = monthNumber === 1 ? monthParam(year - 1, 12) : monthParam(year, monthNumber - 1);
  const days = monthDays(transactions, month);
  const previous_days = monthDays(transactions, previous_month);
  const as_of_day = month === currentMonth ? Number(today.slice(-2)) : days.length;
  const expense = (rows: DailyTotal[]) => rows.slice(0, as_of_day).reduce((total, row) => total + row.expense_satang, 0);
  const current = expense(days);
  const previous = expense(previous_days);
  return {
    currency: "THB", timezone: "Asia/Bangkok", month, previous_month, today, days, previous_days, as_of,
    comparison: {
      as_of_day, current_expense_baht: fromSatang(current), previous_expense_baht: fromSatang(previous),
      difference_baht: fromSatang(Math.abs(current - previous)),
      direction: current > previous ? "more" : current < previous ? "less" : "same",
    },
  };
}

function insights(scenario: PreviewScenario): Insights {
  const hasTransaction = scenario !== "empty";
  const full = scenario === "full";
  return {
    greeting: "สวัสดีตอนบ่าย",
    advice: full ? ["บันทึกต่อเนื่องครบ 3 วันแล้ว", "ควรออมเดือนละ 1,469.9 บาท เพื่อให้ถึงเป้าหมายทันกำหนด"] : [],
    streak: { days: full ? 3 : hasTransaction ? 1 : 0, last_recorded_on: hasTransaction ? today : null },
    checklist: {
      items: [
        { key: "first_transaction", done: hasTransaction },
        { key: "savings_goal", done: full },
        { key: "three_day_streak", done: full },
      ],
      done_count: full ? 3 : hasTransaction ? 1 : 0, total: 3, complete: full,
    },
    as_of,
  };
}

export function previewSheetState(name: string): SheetState {
  const base = { enabled: true, service_account_email: "mootun-sheets@mootun-example.iam.gserviceaccount.com" };
  const link: SheetLink = {
    status: "active", sheet_url: "https://docs.google.com/spreadsheets/d/example/edit", nickname: "น้องหมู",
    linked_at: as_of, error: null, queued: 0, challenge: null,
  };
  switch (name) {
    case "pending":
      return { ...base, link: {
        ...link, status: "pending", nickname: null, linked_at: null,
        challenge: { tab: "MooTun-verify", code: "KTRWMB", expires_at: as_of, tries_left: 6 },
      } };
    case "active": return { ...base, link };
    case "error":
      return { ...base, link: {
        ...link, status: "error", queued: 3,
        error: "ระบบไม่มีสิทธิ์แก้ไขชีตนี้แล้ว กรุณาแชร์ชีตให้อีเมลของระบบในบทบาทผู้แก้ไข (Editor) อีกครั้ง",
      } };
    default: return { ...base, link: null };
  }
}

export function previewRead(path: string, scenario: PreviewScenario = "full"): unknown {
  const [url, query] = path.split("?");
  const params = new URLSearchParams(query);
  const month = params.get("month") ?? currentMonth;
  const kind = params.get("type");
  const type = kind === "income" || kind === "expense" || kind === "transfer" ? kind : null;
  const transactions = scenario === "empty" ? [] : scenario === "new" ? fullTransactions.slice(0, 1) : [previewTransfer, ...fullTransactions];
  switch (url) {
    case "/api/me/summary": return {
      ...summary(monthRows(transactions, currentMonth)), ...(previewSheet === "error" ? { sheet_stopped: true } : {}),
    } satisfies Summary;
    case "/api/me/categories": return categories;
    case "/api/me/accounts": return accountsFor(transactions, scenario);
    // The start page: a new user has answered nothing, the full history has answered everything.
    case "/api/me/onboarding":
      return { completed: scenario === "full", source: scenario === "full" ? "friend" : null, ai_available: true } satisfies Onboarding;
    case "/api/me/ai-consent":
      return {
        enabled: true, provider: "generativelanguage.googleapis.com", notice: AI_FREE_TIER_NOTICE,
        consented: scenario === "full" ? true : null, decided_at: scenario === "full" ? as_of : null,
      } satisfies AiConsent;
    case "/api/me/sheet": return previewSheetState(previewSheet);
    case "/api/me/savings": return { goal: scenario === "full" ? goal : null, as_of } satisfies Savings;
    case "/api/me/analytics/monthly": return monthlyHistory(transactions, Number(params.get("months") ?? 6));
    case "/api/me/analytics/categories": return categoryTotals(monthRows(transactions, month), type === "income" ? "income" : "expense");
    case "/api/me/analytics/daily":
      if ([...params.keys()].some((key) => key !== "month") || params.getAll("month").length > 1) {
        throw new ApiError(400, "INVALID_REQUEST");
      }
      return dailyAnalytics(transactions, month);
    case "/api/me/insights":
      if (params.size) throw new ApiError(400, "INVALID_REQUEST");
      return insights(scenario);
    case "/api/me/transactions/recent": return { items: transactions.slice(0, 5), as_of };
    case "/api/me/transactions": {
      const [year_ce, monthNumber] = month.split("-").map(Number);
      const items = monthRows(transactions, month).filter((item) => !type || item.transaction_type === type);
      return { year_ce, year_be: year_ce + 543, month: monthNumber, items, as_of, type, limit: 100, truncated: false };
    }
    default: {
      const item = transactions.find(({ id }) => url === `/api/me/transactions/${id}`);
      if (!item) throw new ApiError(404, "NOT_FOUND");
      return item;
    }
  }
}
