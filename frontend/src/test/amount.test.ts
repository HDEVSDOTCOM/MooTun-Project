import { describe, expect, it } from "vitest";
import { normalizeAmount } from "../amount";

describe("normalizeAmount", () => {
  it("accepts plain, grouped, decimal, padded, and Thai-digit amounts", () => {
    expect(normalizeAmount("50")).toEqual({ ok: true, value: "50" });
    expect(normalizeAmount(" 75.5 ")).toEqual({ ok: true, value: "75.5" });
    expect(normalizeAmount("1,200")).toEqual({ ok: true, value: "1200" });
    expect(normalizeAmount("1,200.50")).toEqual({ ok: true, value: "1200.50" });
    expect(normalizeAmount("999,999,999.99")).toEqual({ ok: true, value: "999999999.99" });
    expect(normalizeAmount("๑,๒๐๐.๕๐")).toEqual({ ok: true, value: "1200.50" });
    expect(normalizeAmount("  ๐.๐๑  ")).toEqual({ ok: true, value: "0.01" });
    expect(normalizeAmount("123456789.99")).toEqual({ ok: true, value: "123456789.99" });
  });

  it("rejects blank input with a specific Thai message", () => {
    expect(normalizeAmount("")).toEqual({ ok: false, error: "กรุณากรอกจำนวนเงิน" });
    expect(normalizeAmount("   ")).toEqual({ ok: false, error: "กรุณากรอกจำนวนเงิน" });
  });

  it("rejects more than 2 decimal places", () => {
    expect(normalizeAmount("12.345")).toEqual({ ok: false, error: "กรุณาระบุทศนิยมไม่เกิน 2 ตำแหน่ง" });
    expect(normalizeAmount("1,200.500")).toEqual({ ok: false, error: "กรุณาระบุทศนิยมไม่เกิน 2 ตำแหน่ง" });
    expect(normalizeAmount("๑๒.๓๔๕")).toEqual({ ok: false, error: "กรุณาระบุทศนิยมไม่เกิน 2 ตำแหน่ง" });
  });

  it("rejects malformed comma grouping", () => {
    for (const bad of ["12,34", "1,23", ",100", "1,2345", "1,,000", "1,000,"]) {
      expect(normalizeAmount(bad)).toEqual({
        ok: false,
        error: "คั่นหลักพันด้วยลูกน้ำไม่ถูกต้อง เช่น 1,200.50",
      });
    }
  });

  it("rejects invalid characters, signs, exponents, and non-Thai unicode digits", () => {
    for (const bad of ["-50", "+50", "1e3", "abc", "50.", ".50", "฿50", "50 บาท", "١٢٣", "１２３"]) {
      expect(normalizeAmount(bad)).toEqual({
        ok: false,
        error: "รูปแบบจำนวนเงินไม่ถูกต้อง เช่น 120 หรือ 1,200.50",
      });
    }
  });

  it("rejects values over 9 integer digits", () => {
    expect(normalizeAmount("1000000000")).toEqual({
      ok: false,
      error: "จำนวนเงินมากเกินไป (ไม่เกิน 999,999,999.99 บาท)",
    });
    expect(normalizeAmount("1,000,000,000.00")).toEqual({
      ok: false,
      error: "จำนวนเงินมากเกินไป (ไม่เกิน 999,999,999.99 บาท)",
    });
  });

  it("rejects zero values", () => {
    for (const zero of ["0", "0.0", "0.00", "000", "๐", "๐.๐๐"]) {
      expect(normalizeAmount(zero)).toEqual({
        ok: false,
        error: "จำนวนเงินต้องมากกว่า 0 บาท",
      });
    }
  });
});
