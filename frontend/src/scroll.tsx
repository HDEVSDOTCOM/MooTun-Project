// Where the page is scrolled to (BrowserRouter keeps no positions of its own):
// - another tab opens at the top; a query-only change stays where it is
// - Back and Forward return to that entry's own position once its content is there
// - a linked day or section (?date=, ?section=) wins over both, also when its data is late
import {
  createContext, useContext, useEffect, useLayoutEffect, useMemo, useRef, type ReactNode,
} from "react";
import { useLocation, useNavigationType } from "react-router-dom";

export interface Visit {
  // New for a link, Back or Forward; unchanged while the page only tidies its own query.
  id: string;
  // Back or Forward to an entry with a remembered position, which wins over link targets.
  restoring: boolean;
  // Reached by a link or a tab inside the app, not by loading the page or coming back to it.
  switched: boolean;
}

// Without a provider (a screen rendered on its own) every target applies once.
const VisitContext = createContext<Visit>({ id: "", restoring: false, switched: false });

export function useVisit(): Visit {
  return useContext(VisitContext);
}

// Link state of the tab bar: land at the top, also on the tab that is already open.
export const TO_TOP = { top: true } as const;

// How long a late block may still move the wanted position.
const SETTLE_LIMIT_MS = 10_000;
const TAKEOVER = ["pointerdown", "touchstart", "wheel", "keydown"] as const;
let release: (() => void) | null = null;

export function releaseScroll(): void {
  release?.();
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
    TAKEOVER.forEach((type) => window.removeEventListener(type, stop, true));
    if (release === stop) release = null;
  };
  const timer = window.setTimeout(stop, SETTLE_LIMIT_MS);
  TAKEOVER.forEach((type) => window.addEventListener(type, stop, { capture: true, passive: true }));
  observer.observe(document.body);
  release = stop;
  return stop;
}

export function ScrollKeeper({ children }: { children: ReactNode }) {
  const location = useLocation();
  const type = useNavigationType();
  const positions = useRef(new Map<string, number>());
  const restore = useRef<(() => void) | null>(null);
  const shown = useRef({ location, visit: { id: location.key, restoring: false, switched: false } as Visit });

  // Worked out during render on purpose: the old page is still in the DOM, so its position
  // can be read before the new one changes the height.
  const visit = useMemo<Visit>(() => {
    const previous = shown.current;
    if (previous.location.key === location.key) return previous.visit;
    // A restore that has not arrived yet must not overwrite the position it is heading for.
    if (!restore.current || release !== restore.current) {
      positions.current.set(previous.location.key, window.scrollY);
    }
    const samePage = previous.location.pathname === location.pathname;
    if (type === "REPLACE" && samePage && previous.location.search !== location.search) return previous.visit;
    return {
      id: location.key,
      restoring: type === "POP" && positions.current.has(location.key),
      switched: type !== "POP",
    };
  }, [location, type]);

  useLayoutEffect(() => {
    const previous = shown.current;
    if (previous.location.key === location.key) return;
    shown.current = { location, visit };
    releaseScroll();
    const saved = positions.current.get(location.key);
    if (type === "POP" && saved !== undefined) restore.current = holdScroll(() => window.scrollTo?.(0, saved));
    else if (previous.location.pathname !== location.pathname
      // Scrolled here, not on tap, so the entry being left keeps the position it had.
      || (type !== "POP" && (location.state as { top?: boolean } | null)?.top)) window.scrollTo?.(0, 0);
  }, [location, type, visit]);

  useEffect(() => {
    const before = window.history.scrollRestoration;
    window.history.scrollRestoration = "manual";
    // Coming back to the app is like loading the page: screens may bring their own item into view.
    const hidden = () => {
      shown.current.visit.switched = false;
      shown.current.visit.restoring = false;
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
