import { useEffect, useState, type ComponentProps } from "react";
import { motionAllowed } from "../motion";
import { Amount } from "./Amount";

const FADE_MS = 180; // As .fade-away in index.css.

/**
 * A hero's amount. When it changes while `month` stays the same, the old one fades out over the new
 * one, which is already there in full: fading both would let the hero's colour through half-way.
 * Another month, or the first amount, is simply there. Screen readers only ever meet the new one.
 * It stands alone in its query container, which is `relative` for the old one to lie over it.
 */
export function HeroAmount({ month, look, ...amount }: {
  month: string;
  // The classes that go with a value (its pill follows its sign), an opaque background among them.
  look: (value: string) => string;
} & Omit<ComponentProps<typeof Amount>, "className">) {
  const { value } = amount;
  const [shown, setShown] = useState({ month, value });
  const [old, setOld] = useState<string | null>(null);
  if (shown.month !== month || shown.value !== value) {
    setShown({ month, value });
    setOld(shown.month === month && motionAllowed() ? shown.value : null);
  }

  useEffect(() => {
    if (old === null) return;
    const timer = window.setTimeout(() => setOld(null), FADE_MS);
    return () => window.clearTimeout(timer);
  }, [old, value]);

  return (
    <>
      <Amount {...amount} className={look(value)} />
      {old !== null && (
        <span key={`${old} before ${value}`} aria-hidden="true" className="fade-away pointer-events-none absolute top-0 left-0">
          <Amount {...amount} value={old} className={look(old)} />
        </span>
      )}
    </>
  );
}
