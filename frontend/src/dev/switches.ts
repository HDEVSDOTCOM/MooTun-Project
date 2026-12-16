// Extra preview switches for looking at loading, saving and failing states. Development builds
// only, and read once like the ones in mode.ts so in-app navigation keeps them. Kept apart from
// mode.ts so tests that replace that module still get the real defaults here.
const params = import.meta.env.DEV && typeof window !== "undefined"
  ? new URLSearchParams(window.location.search) : null;
const preview = import.meta.env.DEV && params?.get("preview") === "1" ? params : null;

const MAX_DELAY_MS = 5000;

// &delay=<0-5000>: wait this long before each preview read and each enabled write.
export const previewDelay = import.meta.env.DEV
  ? Math.min(MAX_DELAY_MS, Math.max(0, Math.trunc(Number(preview?.get("delay"))) || 0)) : 0;
// &write=ok: add, edit, delete, savings progress, accounts and categories succeed against data held in memory.
export const previewWriteOk = import.meta.env.DEV && preview?.get("write") === "ok";
// &write=lost: every write waits &delay and then fails like one whose answer never came.
export const previewWriteLost = import.meta.env.DEV && preview?.get("write") === "lost";
// &fail=read: every preview read fails.
export const previewFailRead = import.meta.env.DEV && preview?.get("fail") === "read";
// &screen=connecting|auth|error|down|hidden: stays on that screen instead of opening the app.
export const previewScreen = import.meta.env.DEV ? preview?.get("screen") ?? "" : "";
// &tripfund=1: the header link of a server that has TripFund linked.
export const previewTripFund = import.meta.env.DEV && preview?.get("tripfund") === "1";

// The &delay wait. A read passes its signal, so leaving the page ends the wait like a fetch.
export function previewWait(signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(signal.reason);
      return;
    }
    if (!previewDelay) {
      resolve();
      return;
    }
    const abort = () => {
      window.clearTimeout(timer);
      reject(signal?.reason);
    };
    const timer = window.setTimeout(() => {
      signal?.removeEventListener("abort", abort);
      resolve();
    }, previewDelay);
    signal?.addEventListener("abort", abort, { once: true });
  });
}
