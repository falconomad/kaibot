// "Pause animations" (audit, WCAG 2.2.2 Pause, Stop, Hide): the logo's idle hop and arm loop for as long as the page is
// open, so Settings has a switch that stops them. Default: they play (stakeholder). The choice is kept in this
// browser's localStorage; a browser that refuses storage (private mode, blocked) keeps the default and nothing breaks.
// Reduced motion stops them too, whatever the switch says, and a change of either takes effect at once.
// Unit-tested in motion.dom.test.tsx.
import { useCallback, useEffect, useState, useSyncExternalStore } from "react";

export const PAUSE_KEY = "kb-pause-animations";
const listeners = new Set<() => void>();
/** The switch as this page last read or set it (also when storage refuses it). */
let memo: boolean | null = null;

/** True when this browser was asked to pause the animations. */
export function animationsPaused(): boolean {
  try { return localStorage.getItem(PAUSE_KEY) === "1"; } catch { return false; }
}

export function setAnimationsPaused(paused: boolean): void {
  try { if (paused) localStorage.setItem(PAUSE_KEY, "1"); else localStorage.removeItem(PAUSE_KEY); } catch { /* kept for this page only */ }
  memo = paused;
  for (const f of [...listeners]) f();
}

const pausedNow = () => (memo ??= animationsPaused());
const reduceQuery = () => (typeof window !== "undefined" ? window.matchMedia?.("(prefers-reduced-motion: reduce)") : undefined);

function subscribe(f: () => void): () => void {
  listeners.add(f);
  const q = reduceQuery();
  q?.addEventListener?.("change", f);
  // another tab of this browser flips the switch
  const storage = (e: StorageEvent) => { if (e.key === PAUSE_KEY) { memo = null; f(); } };
  window.addEventListener("storage", storage);
  return () => { listeners.delete(f); q?.removeEventListener?.("change", f); window.removeEventListener("storage", storage); };
}

const still = () => pausedNow() || !!reduceQuery()?.matches;
// The app renders on the client only (no hydration), so a server render (tests) reads the same snapshot.
/** The switch's own state, for Settings. */
export const useAnimationsPaused = () => useSyncExternalStore(subscribe, pausedNow, pausedNow);

/** True when the looping motion must not run: the switch is on, or the system asks for reduced motion. */
export const useMotionStill = () => useSyncExternalStore(subscribe, still, still);

/** The page's light (app.css, body::before) follows the same switch: it stands still while the logo does. Call once at start. */
export function watchStill(body: HTMLElement = document.body): () => void {
  const set = () => { if (still()) body.dataset.still = "1"; else delete body.dataset.still; };
  set();
  return subscribe(set);
}

const reduced = () => !!reduceQuery()?.matches;
/** True when the system asks for reduced motion (the switch above is for looping motion only). The charts read it: their
 *  draw-in on mount is not rendered at all then, besides the global CSS rule that stops every animation. */
export const useReducedMotion = () => useSyncExternalStore(subscribe, reduced, reduced);

/** A chart's draw-in (owner, 4 Dec 2026): "wait" until it has been partly in view for 300 ms (drawVisible: 15% of
 *  it, or 15% of the screen; owner, 4 Dec 2026), then "go" (the CSS draws it, once),
 *  then "done" when `finish` is called (the PotChart's clip comes off). "still" with reduced motion or without
 *  IntersectionObserver: drawn at once. Within one mount it never replays (scrolling away and back, a poll, a live
 *  price). The ref is a callback, so an element that mounts later (a chart whose data arrives after the page) is
 *  observed when it appears.
 *  `once` (D7-11, #1670; Product, 17 Dec 2026: "the pot chart draws once per app start"): a chart kind that has started
 *  its draw once since the app started is drawn at once ("still") on every later mount: going to Results, a rule's
 *  test, Home after a sign-in. A reload is a new app start. Charts mounted together before the first draw all draw.
 *  Without `once` every mount waits and draws again (the ladder of each trade, the meters). */
export type DrawState = "still" | "wait" | "go" | "done";
/** The chart kinds that have drawn since this app started (module state: a reload clears it). */
const drawnKinds = new Set<string>();
/** Seen enough to start (owner, 4 Dec 2026, after 35% of the chart kept it waiting on a phone, where only its top 17%
 *  showed above Safari's toolbar): at least 15% of the chart is visible, or its visible part fills at least 15% of the
 *  screen (a chart taller than the screen), whichever comes first. */
export const DRAW_MIN = 0.15;
export function drawVisible(e: Pick<IntersectionObserverEntry, "isIntersecting" | "intersectionRatio" | "intersectionRect" | "rootBounds">,
  viewportH = typeof window === "undefined" ? 0 : window.innerHeight): boolean {
  if (!e.isIntersecting) return false;
  const screen = e.rootBounds?.height || viewportH;
  return e.intersectionRatio >= DRAW_MIN - 0.005 || (screen > 0 && e.intersectionRect.height / screen >= DRAW_MIN);
}
/** Called back at every 5% of the chart, so both rules are seen as the page scrolls. */
export const DRAW_STEPS = Array.from({ length: 21 }, (_, i) => i / 20);
/** It must stay in view this long: a chart that is in view only while the cards above it are still arriving (and then
 *  pushed below the fold) must not draw where nobody sees it. */
export const DRAW_DWELL_MS = 300;
export function useDrawOnView<T extends Element>(once?: string): [(el: T | null) => void, DrawState, () => void] {
  const reduce = useReducedMotion();
  // read at mount only: a chart mounted before the first draw keeps its own draw
  const [seenBefore] = useState(() => once !== undefined && drawnKinds.has(once));
  const can = !reduce && !seenBefore && typeof IntersectionObserver !== "undefined";
  const [el, setEl] = useState<T | null>(null);
  const [phase, setPhase] = useState<"wait" | "go" | "done">("wait");
  useEffect(() => { if (once !== undefined && phase === "go") drawnKinds.add(once); }, [once, phase]);
  useEffect(() => {
    if (!can || phase !== "wait" || !el) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const io = new IntersectionObserver((entries) => {
      const seen = entries.at(-1);
      if (seen && drawVisible(seen)) {
        timer ??= setTimeout(() => { io.disconnect(); setPhase("go"); }, DRAW_DWELL_MS);
      } else if (timer !== undefined) { clearTimeout(timer); timer = undefined; }
    }, { threshold: DRAW_STEPS });
    io.observe(el);
    return () => { io.disconnect(); if (timer !== undefined) clearTimeout(timer); };
  }, [can, phase, el]);
  const finish = useCallback(() => setPhase((p) => (p === "go" ? "done" : p)), []);
  return [setEl, can ? phase : "still", finish];
}

/** Tests only. */
export const resetMotionMemo = () => { memo = null; drawnKinds.clear(); };
