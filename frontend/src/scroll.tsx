// Where the page is scrolled to (BrowserRouter keeps no positions of its own):
// - another tab opens at the top; a query-only change stays where it is
// - Back and Forward return to that entry's own position once its content is there
// - a return to the app (every page is taken down while it is hidden, session.tsx) puts back the
//   position and the choices made on the page
// - a linked day or section (?date=, ?section=) wins over all of them, also when its data is late
import {
  createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode,
} from "react";
import { useLocation, useNavigationType } from "react-router-dom";

export interface Visit {
  // New for a link, Back or Forward; unchanged while the page only tidies its own query.
  id: string;
  // Back or Forward to an entry with a remembered position, which wins over link targets.
  restoring: boolean;
  // Reached by a link or a tab inside the app, not by loading the page or coming back to it.
  switched: boolean;
  // Where the page was when the app was hidden, and what was chosen on it (a month, a filter, a
  // range; never amounts or typed text). In memory only, and gone with the visit.
  left: number | null;
  kept: Map<string, unknown>;
}

const newVisit = (id: string, restoring = false, switched = false): Visit =>
  ({ id, restoring, switched, left: null, kept: new Map() });

// Without a provider (a screen rendered on its own) every target applies once.
const VisitContext = createContext<Visit | null>(null);
const NO_VISIT = newVisit("");

export function useVisit(): Visit {
  return useContext(VisitContext) ?? NO_VISIT;
}

/** Page state that is still there after the app was hidden; another tab or visit starts afresh. */
export function useKept<T>(name: string, initial: T): [T, (next: T) => void] {
  const kept = useContext(VisitContext)?.kept;
  const [value, setValue] = useState<T>(() => (kept?.has(name) ? kept.get(name) as T : initial));
  useEffect(() => { kept?.set(name, value); }, [kept, name, value]);
  // Written at once as well: the component can be gone in the very render that the change asks for.
  const change = useCallback((next: T) => {
    kept?.set(name, next);
    setValue(() => next);
  }, [kept, name]);
  return [value, change];
}

// Link state of the tab bar: land at the top, also on the tab that is already open.
export const TO_TOP = { top: true } as const;

// How long a late block may still move the wanted position.
const SETTLE_LIMIT_MS = 10_000;
const TAKEOVER = ["pointerdown", "touchstart", "wheel", "keydown"] as const;
let release: (() => void) | null = null;
// The position being put back, while its hold lasts: the page may still be too short for it.
let goal: { y: number; hold: () => void } | null = null;

export function releaseScroll(): void {
  release?.();
}

function holdPosition(y: number): void {
  goal = { y, hold: holdScroll(() => window.scrollTo?.(0, y)) };
}

// Where the reader is, or is being taken to.
function position(): number {
  return goal && release === goal.hold ? goal.y : window.scrollY;
}

// Moves there now, then again whenever the page changes height under it, until the user
// takes over, another move replaces this one, or the time limit passes.
export function holdScroll(move: () => void, again: () => void = move): () => void {
  releaseScroll();
  move();
  if (typeof ResizeObserver === "undefined") return () => {};
  let height = document.documentElement.scrollHeight;
  const observer = new ResizeObserver(() => {
    const next = document.documentElement.scrollHeight;
    if (next === height) return;
    height = next;
    again();
  });
  const stop = () => {
    observer.disconnect();
    window.clearTimeout(timer);
    TAKEOVER.forEach((type) => window.removeEventListener(type, takeover, true));
    if (release === stop) release = null;
  };
  // An open sheet covers the page: using it does not move what is behind it.
  const takeover = () => {
    if (!document.querySelector('[aria-modal="true"]')) stop();
  };
  const timer = window.setTimeout(stop, SETTLE_LIMIT_MS);
  TAKEOVER.forEach((type) => window.addEventListener(type, takeover, { capture: true, passive: true }));
  observer.observe(document.body);
  release = stop;
  return stop;
}

export function ScrollKeeper({ children }: { children: ReactNode }) {
  const location = useLocation();
  const type = useNavigationType();
  const positions = useRef(new Map<string, number>());
  const shown = useRef<{ location: typeof location; visit: Visit } | null>(null);
  shown.current ??= { location, visit: newVisit(location.key) };

  // Worked out during render on purpose: the old page is still in the DOM, so its position
  // can be read before the new one changes the height.
  const visit = useMemo<Visit>(() => {
    const previous = shown.current!;
    if (previous.location.key === location.key) return previous.visit;
    positions.current.set(previous.location.key, position());
    const samePage = previous.location.pathname === location.pathname;
    if (type === "REPLACE" && samePage && previous.location.search !== location.search) return previous.visit;
    return newVisit(location.key, type === "POP" && positions.current.has(location.key), type !== "POP");
  }, [location, type]);

  useLayoutEffect(() => {
    const previous = shown.current!;
    if (previous.location.key === location.key) return;
    shown.current = { location, visit };
    releaseScroll();
    const saved = positions.current.get(location.key);
    if (type === "POP" && saved !== undefined) holdPosition(saved);
    else if (previous.location.pathname !== location.pathname
      // Scrolled here, not on tap, so the entry being left keeps the position it had.
      || (type !== "POP" && (location.state as { top?: boolean } | null)?.top)) window.scrollTo?.(0, 0);
  }, [location, type, visit]);

  useEffect(() => {
    const before = window.history.scrollRestoration;
    window.history.scrollRestoration = "manual";
    // Coming back to the app is like loading the page: screens may bring their own item into view.
    const hidden = () => {
      const { visit } = shown.current!;
      visit.switched = false;
      visit.restoring = false;
    };
    document.addEventListener("visibilitychange", hidden);
    return () => {
      window.history.scrollRestoration = before;
      document.removeEventListener("visibilitychange", hidden);
    };
  }, []);

  return <VisitContext.Provider value={visit}>{children}</VisitContext.Provider>;
}

/**
 * Remembers where the pages were when the app was hidden and goes back there once they are shown
 * again. For the component that shows them, so that a link's own target, which runs later, wins.
 */
export function useReturnToPlace(ready: boolean): void {
  const visit = useContext(VisitContext);
  // Layout effects: the listener has to be gone by the time the hidden page has become short.
  useLayoutEffect(() => {
    if (!visit || !ready) return;
    if (visit.left !== null) {
      holdPosition(visit.left);
      visit.left = null;
    }
    const leave = () => { visit.left = position(); };
    const visibility = () => { if (document.hidden) leave(); };
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("pagehide", leave);
    return () => {
      document.removeEventListener("visibilitychange", visibility);
      window.removeEventListener("pagehide", leave);
    };
  }, [visit, ready]);
}

/**
 * Brings a linked day or section into view once per visit, as soon as `ready`, and keeps it
 * there while late data above it arrives. `move(true)` is that first arrival.
 */
export function useScrollTarget(target: string | null, ready: boolean, move: (first: boolean) => void): void {
  const { id, restoring } = useVisit();
  const done = useRef<string | null>(null);
  const latest = useRef(move);
  latest.current = move;

  useEffect(() => {
    if (!target) {
      done.current = null;
      return;
    }
    const key = `${id} ${target}`;
    if (!ready || restoring || done.current === key) return;
    done.current = key;
    holdScroll(() => latest.current(true), () => latest.current(false));
  }, [target, ready, restoring, id]);
}
