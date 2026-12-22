// #1443: the Safety page (Pause buying, Sell everything) stays a lazy route to keep the first load in its budget, but
// its chunk must never be what stands between the owner and the stop controls. So, once the first screen is drawn and
// the browser is idle, the chunk is fetched in the background: the module is then in memory (a later import() of it
// resolves at once, without the network) and, in a production build, in the service worker's store too. A failed
// warm-up tries again when the connection comes back, or after a short wait, a few times; the route's own import
// still retries on a click, and if the chunk cannot load at all the Safety route shows an inline "Pause buying"
// (components/SafetyFallback.tsx). Tests: prefetch.test.ts.
import { ROUTE_LOADERS } from "../routes";

type Idle = (cb: () => void, o?: { timeout: number }) => number;
export type WarmState = "idle" | "loading" | "ready" | "failed";

/** Waits between tries after a failure (ms); the "online" event cuts a wait short. */
export const RETRY_MS = [5_000, 20_000, 60_000] as const;
/** The latest the warm-up waits for an idle moment after the first screen (ms). */
export const IDLE_TIMEOUT_MS = 3_000;

let state: WarmState = "idle";
let scheduled = false;
export const safetyWarmState = (): WarmState => state;

interface Env {
  load?: () => Promise<unknown>;
  idle?: Idle;
  wait?: (ms: number, onOnline: () => void) => void;
}

function defaultWait(ms: number, go: () => void) {
  let fired = false;
  const once = () => { if (fired) return; fired = true; clearTimeout(t); globalThis.removeEventListener?.("online", once); go(); };
  const t = setTimeout(once, ms);
  globalThis.addEventListener?.("online", once);
}

/** Fetch the Safety chunk now; on failure try again (RETRY_MS). Resolves true once the module is loaded. */
export function warmSafety(env: Env = {}, attempt = 0): Promise<boolean> {
  const load = env.load ?? ROUTE_LOADERS["/safety"];
  if (state === "ready") return Promise.resolve(true);
  state = "loading";
  return load().then(() => { state = "ready"; return true; }, () => {
    state = "failed";
    if (attempt >= RETRY_MS.length) return false;
    return new Promise<boolean>((done) => (env.wait ?? defaultWait)(RETRY_MS[attempt], () => { void warmSafety(env, attempt + 1).then(done); }));
  });
}

/** Call once the first screen is on the page: the Safety chunk is fetched at the next idle moment. Once per page load. */
export function prefetchSafetyWhenIdle(env: Env = {}): boolean {
  if (scheduled || state !== "idle") return false;
  scheduled = true;
  const idle = env.idle ?? (globalThis as { requestIdleCallback?: Idle }).requestIdleCallback;
  const go = () => { void warmSafety(env); };
  if (idle) idle(go, { timeout: IDLE_TIMEOUT_MS }); else setTimeout(go, 1);
  return true;
}

/** The finger was on the screen this recently: the page it asked for comes first (ms). */
export const CALM_MS = 1_200;
let touched = -Infinity;
if (typeof window !== "undefined") window.addEventListener("pointerdown", () => { touched = performance.now(); }, { capture: true, passive: true });
/** Resolves at an idle moment with no touch in the last CALM_MS. The warm-up waits for it before every step: loading and
 *  starting the other pages' code while a tapped page is being drawn made that page wait for all of them. */
export async function calm(): Promise<void> {
  for (let left; (left = touched + CALM_MS - performance.now()) > 0;) await new Promise((r) => setTimeout(r, left));
  await new Promise<void>((r) => {
    const idle = (globalThis as { requestIdleCallback?: Idle }).requestIdleCallback; // not in Safari
    if (idle) idle(() => r(), { timeout: 1_000 }); else setTimeout(r, 30);
  });
  if (touched + CALM_MS > performance.now()) return calm();
}

/** A lazy route's import that tries once more after a short wait: one dropped request is not a failed page. */
export function importWithRetry<T>(load: () => Promise<T>, waitMs = 1_000): Promise<T> {
  return load().catch(() => new Promise<T>((ok, no) => setTimeout(() => { load().then(ok, no); }, waitMs)));
}

/** Tests only: forget the warm-up's state. */
export function resetSafetyWarm() { state = "idle"; scheduled = false; }
