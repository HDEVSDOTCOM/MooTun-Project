// &scenario=worst: the longest and largest values the server accepts, all at once. Every one is
// something a person could type; the limits are those of repository.py and webapp_edit.py.
import type { AccountItem, CategoryItem, Savings, TransactionItem } from "../api";

const MAX_AMOUNT = "999999999.99";

// 40 characters, the longest name of a category or an account.
const full = (text: string) => text.slice(0, 40).trim();
const EXPENSE_NAMES = [
  "ค่าใช้จ่ายเบ็ดเตล็ดสำหรับงานกลุ่มวิชาสัมมนา", "Netflix/YouTubePremium/SpotifyFamilyPlan", "ก",
  "ค่าเดินทางไปฝึกงานต่างจังหวัดทุกสุดสัปดาห์", "กาแฟ", "ของฝากคุณตาคุณยายและญาติผู้ใหญ่ที่บ้านเกิด",
  "สัตว์เลี้ยง", "ค่าอุปกรณ์กีฬาแบดมินตันและค่าเช่าสนามรายชั่วโมง", "เกม", "ค่าสมัครสมาชิกฟิตเนสและครูฝึกส่วนตัว",
  "เครื่องสำอาง", "ดูแลรถจักรยานยนต์และเปลี่ยนถ่ายน้ำมันเครื่อง", "ทำบุญ", "คอนเสิร์ต", "ค่าทันตแพทย์จัดฟันรายเดือน",
  "ของใช้เข้าบ้าน", "ต้นไม้", "หนังสือการ์ตูน", "ค่าซักรีด", "ท่องเที่ยว", "ช่วยเหลือครอบครัว", "ค่าธรรมเนียมธนาคาร",
].map(full);
const INCOME_NAMES = [
  "ทุนการศึกษาจากมูลนิธิส่งเสริมนักศึกษาต่างจังหวัด", "ขายของมือสอง", "สอนพิเศษ", "ดอกเบี้ย", "เงินคืนบัตร",
  "รับจ้างถ่ายภาพงานรับปริญญาและงานแต่งงาน", "เงินรางวัล", "ค่าลิขสิทธิ์",
].map(full);
const ICONS = ["coffee", "pets", "gifts", "games", "clothes", "phone", "fitness", "travel", "music", "beauty", "groceries", "family"];
const HUES = ["orange", "blue", "teal", "slate", "indigo", "cyan", "violet", "amber", "grey", "green"];
const KEYWORDS = [
  "ค่าวัสดุอุปกรณ์สำหรับทำรายงานและนำเสนอผล", "Netflix", "ข", "ค่าถ่ายเอกสาร", "ค่าเข้าเล่ม", "ปากกาเน้นข้อความ",
  "SpotifyFamilyPlanAnnualSubscription2026", "กระดาษ", "แฟ้ม", "กาว", "เทป", "สี", "พู่กัน", "ไม้บรรทัด", "กรรไกร", "คัตเตอร์",
  "ลวดเย็บ", "คลิป", "ซอง", "สติกเกอร์",
].map(full);

// All 30 of a user's own categories.
export const worstCategories: CategoryItem[] = [
  ...EXPENSE_NAMES.map((name) => ({ name, transaction_type: "expense" as const })),
  ...INCOME_NAMES.map((name) => ({ name, transaction_type: "income" as const })),
].map((item, index) => ({
  ...item, id: index + 1, icon: ICONS[index % ICONS.length], hue: HUES[index % HUES.length],
  keywords: index === 0 ? KEYWORDS : index % 3 === 0 ? KEYWORDS.slice(index % 5, index % 5 + 4) : [], is_default: false,
}));

export const worstAccounts: Omit<AccountItem, "balance_baht">[] = [
  { id: 1, name: "บัญชีหลัก", kind: "cash", icon: "other", hue: "violet", opening_balance_baht: "-999999999.99", archived: false, is_main: true },
  { id: 2, name: full("บัญชีออมทรัพย์ร่วมกับครอบครัวสำหรับค่าเทอมน้อง"), kind: "savings", icon: "received", hue: "teal",
    opening_balance_baht: MAX_AMOUNT, archived: false, is_main: false },
  { id: 3, name: "KBankCreditCardPlatinumCashbackRewards26", kind: "debt", icon: "bills", hue: "slate",
    opening_balance_baht: "-999999999.99", archived: false, is_main: false },
  { id: 4, name: "ก", kind: "other", icon: "gifts", hue: "amber", opening_balance_baht: "0.00", archived: false, is_main: false },
  { id: 5, name: full("บัตรกดเงินสดใบเก่าที่ปิดไปแล้วเมื่อปีที่ผ่านมา"), kind: "debt", icon: "bills", hue: "grey",
    opening_balance_baht: "-125000.00", archived: true, is_main: false },
  { id: 6, name: "กระปุกหมู", kind: "savings", icon: "received", hue: "green", opening_balance_baht: "0.25", archived: true, is_main: false },
].map((item, sort) => ({ ...item, sort }) as Omit<AccountItem, "balance_baht">);

type Row = Pick<TransactionItem, "transaction_type" | "category" | "description" | "amount_baht" | "account_id" | "to_account_id"> & { day: number };
const LONG_NOTE = "ค่าวัสดุอุปกรณ์และค่าถ่ายเอกสารสำหรับทำรายงานกลุ่มวิชาสัมมนา รวมค่าเข้าเล่มและค่าเดินทางไปส่งงานที่คณะ ".repeat(5).slice(0, 500);
const rows: Row[] = [
  { day: 13, transaction_type: "expense", category: EXPENSE_NAMES[0], description: LONG_NOTE, amount_baht: MAX_AMOUNT, account_id: 3 },
  { day: 13, transaction_type: "income", category: INCOME_NAMES[0], description: "Scholarship/Semester2/AcademicYear2569/FinalPayment", amount_baht: MAX_AMOUNT, account_id: 2 },
  { day: 13, transaction_type: "transfer", category: "โอน", description: LONG_NOTE, amount_baht: MAX_AMOUNT, account_id: 2, to_account_id: 3 },
  { day: 13, transaction_type: "expense", category: "ก", description: null, amount_baht: "0.01", account_id: null },
  { day: 12, transaction_type: "expense", category: EXPENSE_NAMES[1], description: "ค่าสมาชิก", amount_baht: "123456789.50", account_id: 5 },
  ...EXPENSE_NAMES.slice(3).map((category, index): Row => ({
    day: 11 - (index % 10), transaction_type: "expense", category, description: null, amount_baht: `${(index + 1) * 7654321}.75`, account_id: null,
  })),
];
export const worstTransactions: TransactionItem[] = [...rows].sort((a, b) => b.day - a.day).map(({ day, ...row }, index) => {
  const date = `2026-12-${String(day).padStart(2, "0")}`;
  return { ...row, id: 501 + index, occurred_on: date, occurred_time: index % 2 ? null : "23:59", created_at: `${date}T08:00:00Z` };
});

export const worstGoal: NonNullable<Savings["goal"]> = {
  title: "เก็บเงินดาวน์คอนโดใกล้มหาวิทยาลัยและค่าตกแต่งห้องพร้อมเครื่องใช้ไฟฟ้าทั้งหมดก่อนเรียนจบปริญญาตรี ".repeat(3).slice(0, 200).trim(),
  target_baht: MAX_AMOUNT, saved_baht: "987654321.09", remaining_baht: "12345678.90", progress_percent: "98.76", deadline: "2027-05-15",
};
