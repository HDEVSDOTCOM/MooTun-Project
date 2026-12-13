import { describe, expect, it } from "vitest";
import { failureDetail } from "../session";

const LINE_UA = "Mozilla/5.0 (iPhone) AppleWebKit Line/14.20.0";

describe("failureDetail", () => {
  it("shows a LiffError's code, the start of its message, and that it ran in LINE", () => {
    const error = Object.assign(new Error("Invalid LIFF ID\n  for this channel"), { code: "INIT_FAILED" });
    expect(failureDetail(error, [], LINE_UA)).toBe("INIT_FAILED: Invalid LIFF ID for this channel · in LINE");
  });

  it("lists CSP-blocked origins and caps long messages", () => {
    const detail = failureDetail(new TypeError("x".repeat(200)), ["https://example.line.me"], "Chrome");
    expect(detail).toBe(`TypeError: ${"x".repeat(80)} · CSP https://example.line.me · browser`);
  });

  it("still says where it ran when the error carries nothing", () => {
    expect(failureDetail(undefined, [], "Chrome")).toBe("browser");
  });
});
