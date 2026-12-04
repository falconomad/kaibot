// "Pause animations" (audit, WCAG 2.2.2 Pause, Stop, Hide): the logo's idle hop and arm loop for as long as the page is
// open, so Settings has a switch that stops them. Default: they play (stakeholder). The choice is kept in this
// browser's localStorage; a browser that refuses storage (private mode, blocked) keeps the default and nothing breaks.
// Reduced motion stops them too, whatever the switch says, and a change of either takes effect at once.
// Unit-tested in motion.dom.test.tsx.
import { createContext, useCallback, useContext, useEffect, useState, useSyncExternalStore } from "react";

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

const reduced = () => !!reduceQuery()?.matches;
/** True when the system asks for reduced motion (the switch above is for looping motion only). The charts read it: their
 *  draw-in on mount is not rendered at all then, besides the global CSS rule that stops every animation. */
export const useReducedMotion = () => useSyncExternalStore(subscribe, reduced, reduced);

/** A chart's draw-in (owner, 4 Dec 2026): "wait" until it has been at least 35% in view for 300 ms, then "go" (the CSS draws it, once),
 *  then "done" when `finish` is called (the PotChart's clip comes off). "still" with reduced motion or without
 *  IntersectionObserver: drawn at once. Per mount: a new mount waits and draws again; within one mount it never replays
 *  (scrolling away and back, a poll, a live price). The ref is a callback, so an element that mounts later (a chart
 *  whose data arrives after the page) is observed when it appears. */
export type DrawState = "still" | "wait" | "go" | "done";
/** The visit of the page a chart is on: Shell gives every navigation (each tap on a tab, the top nav or a link) a new
 *  value, the router's location key. A new visit sends the chart back to "wait", so it draws again when it is in view,
 *  whether or not React remounted it (a page kept mounted, a draw state held above the route). Scrolling, polls and live
 *  prices do not change it. Outside the Shell (tests, sign-in) it is "" and never changes. */
export const VisitContext = createContext("");
export const DRAW_THRESHOLD = 0.35;
/** It must stay in view this long: a chart that is in view only while the cards above it are still arriving (and then
 *  pushed below the fold) must not draw where nobody sees it. */
export const DRAW_DWELL_MS = 300;
export function useDrawOnView<T extends Element>(): [(el: T | null) => void, DrawState, () => void] {
  const reduce = useReducedMotion();
  const can = !reduce && typeof IntersectionObserver !== "undefined";
  const [el, setEl] = useState<T | null>(null);
  const [phase, setPhase] = useState<"wait" | "go" | "done">("wait");
  // a new visit of the page: wait again (a state update during render, React's pattern for state derived from a prop)
  const visit = useContext(VisitContext);
  const [visitSeen, setVisitSeen] = useState(visit);
  if (visit !== visitSeen) { setVisitSeen(visit); setPhase("wait"); }
  useEffect(() => {
    if (!can || phase !== "wait" || !el) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const io = new IntersectionObserver((entries) => {
      const seen = entries.at(-1);
      if (seen?.isIntersecting && seen.intersectionRatio >= DRAW_THRESHOLD - 0.01) {
        timer ??= setTimeout(() => { io.disconnect(); setPhase("go"); }, DRAW_DWELL_MS);
      } else if (timer !== undefined) { clearTimeout(timer); timer = undefined; }
    }, { threshold: DRAW_THRESHOLD });
    io.observe(el);
    return () => { io.disconnect(); if (timer !== undefined) clearTimeout(timer); };
  }, [can, phase, el]);
  const finish = useCallback(() => setPhase((p) => (p === "go" ? "done" : p)), []);
  return [setEl, can ? phase : "still", finish];
}

/** Tests only. */
export const resetMotionMemo = () => { memo = null; };
