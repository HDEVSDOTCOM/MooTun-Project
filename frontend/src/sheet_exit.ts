// How a bottom sheet leaves. Closing it is immediate: React takes the sheet out, and with it go the
// draft, the scroll lock and the focus, exactly once. What is seen sliding away is the element React
// has just dropped, put back for 180 ms as a picture (.sheet-leaving in index.css). Nothing waits for
// it and nothing can reach it, so a second tap, Escape or Back has no sheet left to close.

const EXIT_MS = 180;

let removePicture: (() => void) | null = null;

/** Takes the picture away at once, because another sheet is opening. */
export function endSheetExit(): void {
  removePicture?.();
}

/**
 * Call it from the layout cleanup of the sheet, while its element is still on the page. `lastTap` is
 * the time (performance.now) of the last tap on the sheet; `signal` is the session's, aborted when
 * the app is hidden or the sign-in is lost: every amount then leaves the screen, this one included.
 */
export function playSheetExit(sheet: HTMLElement, lastTap: number, signal?: AbortSignal | null): void {
  if (signal?.aborted) return;
  const doubleTap = performance.now() - lastTap < EXIT_MS;
  // A sheet closed while it was still rising leaves from where it was.
  const [backdrop, panel] = Array.from(sheet.children) as HTMLElement[];
  const opacity = getComputedStyle(backdrop).opacity;
  const transform = getComputedStyle(panel).transform;
  const scroller = panel.firstElementChild;
  const scrollTop = scroller?.scrollTop ?? 0;

  // After React's commit, and before the next frame is drawn.
  queueMicrotask(() => {
    // Not removed after all (StrictMode's rehearsal), or another sheet took its place.
    if (sheet.isConnected || signal?.aborted || document.querySelector('[aria-modal="true"]')) return;
    endSheetExit();
    backdrop.style.opacity = opacity;
    panel.style.transform = transform;
    sheet.classList.add("sheet-leaving");
    sheet.setAttribute("aria-hidden", "true");
    // The sheet, and the question it may have been discarded from.
    sheet.querySelectorAll("[aria-modal]").forEach((node) => node.removeAttribute("aria-modal"));
    backdrop.inert = true;
    panel.inert = true;
    // Taps go through to the page, except the second half of the double tap that closed the sheet.
    if (!doubleTap) sheet.style.pointerEvents = "none";
    document.body.append(sheet);

    // Reduced motion, or a browser (or a test) that animates nothing: there is nothing to see.
    if (!sheet.getAnimations?.({ subtree: true }).length) {
      sheet.remove();
      return;
    }
    if (scroller) scroller.scrollTop = scrollTop;

    const remove = () => {
      window.clearTimeout(timer);
      signal?.removeEventListener("abort", remove);
      sheet.remove();
      if (removePicture === remove) removePicture = null;
    };
    const timer = window.setTimeout(remove, 2 * EXIT_MS); // In case the animation never says that it ended.
    panel.addEventListener("animationend", remove);
    signal?.addEventListener("abort", remove);
    removePicture = remove;
  });
}
