import { useLayoutEffect, useRef, type RefObject } from "react";
import type { SavingsGoal } from "./api";
import { motionAllowed } from "./motion";
import { toSatang } from "./money";

const BAR_MS = 500;
const easeOut = (share: number) => 1 - (1 - share) ** 3;

function grew(before: SavingsGoal, after: SavingsGoal): boolean {
  return before.title === after.title && before.target_baht === after.target_baht && before.deadline === after.deadline
    && toSatang(after.saved_baht) > toSatang(before.saved_baht);
}

/**
 * The savings bar going from the old value to the new one. It does so only with the read that follows
 * an amount saved here (`justSaved`), never on a first load, a plain refresh or an edited goal. The bar is moved by hand, not through React state: one render
 * says where it ends, and `progress` (out of 10,000) is always that end.
 */
export function useGoalGrowth(goal: SavingsGoal, progress: number, justSaved: RefObject<boolean>) {
  const bar = useRef<HTMLProgressElement>(null);
  // `at`: what the bar shows now, so that a second amount carries on from there.
  const last = useRef({ goal, at: progress });

  useLayoutEffect(() => {
    const { goal: before, at: from } = last.current;
    const moves = before !== goal && justSaved.current && grew(before, goal) && motionAllowed();
    justSaved.current = false;
    if (before === goal) return;
    last.current = { goal, at: progress };
    const show = (value: number) => {
      last.current.at = value;
      if (bar.current) bar.current.value = value;
    };
    if (!moves) {
      show(progress);
      return;
    }
    show(from);
    const start = performance.now();
    let frame = requestAnimationFrame(function step(now) {
      const share = Math.min(1, Math.max(0, now - start) / BAR_MS);
      show(from + (progress - from) * easeOut(share));
      if (share < 1) frame = requestAnimationFrame(step);
    });
    return () => cancelAnimationFrame(frame);
  }, [goal, progress, justSaved]);

  return bar;
}
