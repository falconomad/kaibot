// P7-15 (#1678): which of a page's two layouts to draw: the phone's rows (up to 760 px) or the wide table (from 761 px,
// the same break as app.css). Drawing both and hiding one with CSS doubled the DOM and the logo images on Positions.
// "both" when the browser cannot tell (no matchMedia, a server render, or an answer where neither width matches): then
// both are drawn and the stylesheet decides, as before.
import { useSyncExternalStore } from "react";

export type Layout = "phone" | "wide" | "both";
const PHONE = "(max-width: 760px)", WIDE = "(min-width: 761px)";

type MM = (q: string) => { matches: boolean; addEventListener?: (t: "change", f: () => void) => void; removeEventListener?: (t: "change", f: () => void) => void };
const mm = (): MM | undefined => (typeof window !== "undefined" && typeof window.matchMedia === "function" ? (window.matchMedia.bind(window) as MM) : undefined);

export function layoutNow(m: MM | undefined = mm()): Layout {
  if (!m) return "both";
  const phone = m(PHONE).matches, wide = m(WIDE).matches;
  return phone === wide ? "both" : phone ? "phone" : "wide";
}

function subscribe(on: () => void): () => void {
  const m = mm();
  if (!m) return () => {};
  const q = m(WIDE);
  q.addEventListener?.("change", on);
  return () => q.removeEventListener?.("change", on);
}

export const useLayout = (): Layout => useSyncExternalStore(subscribe, () => layoutNow(), () => "both");
