// Shared client-side baht normalization matching webapp_edit.py::normalize_amount_baht.
// Never convert money through binary floating-point numbers.

const THAI_DIGITS = "๐๑๒๓๔๕๖๗๘๙";
const PLAIN_AMOUNT = /^[0-9]+(?:\.[0-9]{1,2})?$/;
const GROUPED_AMOUNT = /^[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]{1,2})?$/;
const TOO_MANY_DECIMALS = /^(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)\.[0-9]{3,}$/;
const MAX_INTEGER_DIGITS = 9;
const NON_ZERO_DIGIT = /[1-9]/;

export type AmountResult =
  | { ok: true; value: string }
  | { ok: false; error: string };

function translateThaiDigits(raw: string): string {
  let out = "";
  for (let i = 0; i < raw.length; i += 1) {
    const ch = raw[i];
    const index = THAI_DIGITS.indexOf(ch);
    out += index >= 0 ? String(index) : ch;
  }
  return out;
}

export function normalizeAmount(raw: string, signed = false): AmountResult {
  const value = translateThaiDigits(raw.trim());
  const negative = signed && /^[-−]/.test(value);
  const trimmed = negative ? value.slice(1) : value;
  if (!trimmed) {
    return { ok: false, error: "กรุณากรอกจำนวนเงิน" };
  }
  if (TOO_MANY_DECIMALS.test(trimmed)) {
    return { ok: false, error: "กรุณาระบุทศนิยมไม่เกิน 2 ตำแหน่ง" };
  }
  if (!PLAIN_AMOUNT.test(trimmed) && !GROUPED_AMOUNT.test(trimmed)) {
    if (trimmed.includes(",")) {
      return { ok: false, error: "คั่นหลักพันด้วยลูกน้ำไม่ถูกต้อง เช่น 1,200.50" };
    }
    return { ok: false, error: "รูปแบบจำนวนเงินไม่ถูกต้อง เช่น 120 หรือ 1,200.50" };
  }
  const normalized = trimmed.replaceAll(",", "");
  const integerPart = normalized.split(".", 1)[0];
  if (integerPart.length > MAX_INTEGER_DIGITS) {
    return { ok: false, error: "จำนวนเงินมากเกินไป (ไม่เกิน 999,999,999.99 บาท)" };
  }
  if (!signed && !NON_ZERO_DIGIT.test(normalized)) {
    return { ok: false, error: "จำนวนเงินต้องมากกว่า 0 บาท" };
  }
  return { ok: true, value: negative ? `-${normalized}` : normalized };
}
