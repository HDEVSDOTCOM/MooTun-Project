/** Whether anything may move now. False too where the browser (or a test) cannot say. */
export function motionAllowed(): boolean {
  return !document.hidden && window.matchMedia?.("(prefers-reduced-motion: no-preference)")?.matches === true;
}
