// How tall the Google Sheets part of ตั้งค่า was the last time, so that its place is held at that
// height and the rows below it stay still when it is read. Only a number of rem is kept: nothing
// about the sheet itself.
import { previewMode } from "./dev/mode";

const STORAGE_KEY = "mootun:sheet-height";
const preview = import.meta.env.DEV && previewMode;
const REM = /^[0-9]{1,2}(?:\.[0-9]{1,2})?$/;

/** In rem. Null when it was never seen here, 0 when the server had no such part. */
export function sheetPlace(): number | null {
  try {
    const value = preview ? null : window.localStorage.getItem(STORAGE_KEY);
    return value !== null && REM.test(value) ? Number(value) : null;
  } catch {
    return null;
  }
}

/** Pass the part as it is drawn, or null when there is none to draw. */
export function rememberSheetPlace(part: HTMLElement | null): void {
  if (preview) return;
  const root = Number(getComputedStyle(document.documentElement).fontSize.replace("px", "")) || 16;
  const rem = part ? (part.offsetHeight / root).toFixed(2) : "0";
  if (!REM.test(rem) || (part && Number(rem) === 0)) return;
  try {
    window.localStorage.setItem(STORAGE_KEY, rem);
  } catch {
    // Storage may be blocked in a WebView; the place then has its usual height.
  }
}
