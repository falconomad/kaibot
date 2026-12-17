// S7-3 / S7-4 (#1643, #1644, audit 7): the charts draw in the box's own pixels. A chart whose viewBox is 760 wide and
// is shown 350 px wide scales its 13-unit labels to 6 px; measured, one chart unit is one CSS pixel, so a label is the
// size the stylesheet says at every width. The width is read before the first paint (useLayoutEffect), so the chart
// does not change height under the reader; without a layout engine (tests, the server) it stays at `fallback`.
import { useCallback, useLayoutEffect, useState } from "react";

export function useChartWidth<T extends HTMLElement>(fallback: number): [(el: T | null) => void, number] {
  const [el, setEl] = useState<T | null>(null);
  const [w, setW] = useState(fallback);
  const ref = useCallback((x: T | null) => setEl(x), []);
  useLayoutEffect(() => {
    if (!el) return;
    const read = () => { const x = Math.round(el.getBoundingClientRect().width); if (x > 0) setW(x); };
    read();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(read);
    ro.observe(el);
    return () => ro.disconnect();
  }, [el]);
  return [ref, w];
}

/** The index of the point under a pointer, from the pointer's x in the chart's box (left and right: the plot's margins). */
export function pointAt(clientX: number, box: DOMRect, width: number, left: number, right: number, n: number): number {
  const sx = ((clientX - box.left) / (box.width || 1)) * width;
  const i = Math.round(((sx - left) / Math.max(1, width - left - right)) * (n - 1));
  return Math.max(0, Math.min(n - 1, i));
}

/** Pointer handlers for press-and-drag on a chart (S7-3): a touch shows the point under the finger while it is down
 *  and goes back to "now" on release; a mouse shows it while over the chart. `touch-action: pan-y` (app.css .chart svg)
 *  leaves the page's vertical scroll to the browser: a vertical swipe cancels the pointer and clears the read-out. */
export function scrubHandlers(set: (i: number | null, touch: boolean) => void, at: (e: React.PointerEvent) => number) {
  return {
    onPointerDown: (e: React.PointerEvent) => set(at(e), e.pointerType !== "mouse"),
    onPointerMove: (e: React.PointerEvent) => {
      // a finger or pen counts only while pressed; a mouse also when it just hovers
      if (e.pointerType !== "mouse" && e.buttons === 0 && e.pressure === 0) return;
      set(at(e), e.pointerType !== "mouse");
    },
    onPointerUp: (e: React.PointerEvent) => { if (e.pointerType !== "mouse") set(null, false); },
    onPointerCancel: () => set(null, false),
    onPointerLeave: () => set(null, false),
  };
}
