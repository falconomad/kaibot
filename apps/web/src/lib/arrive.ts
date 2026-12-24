// What was on its way fades in where its grey block stood (owner, 24 Dec 2026: "right now it's a sudden shift"). One place
// for every page: whatever takes the place of a skeleton (.sk, .psk) is seen here before it is painted, so no page or card
// has to ask for it. Opacity only: nothing moves, nothing waits, a tap works from the first frame. Off with reduced motion.
import { reducedMotion } from "./a11y";

const FADE_MS = 320, EASE = "cubic-bezier(.2, .7, .2, 1)"; // --d-slow, --ease
const isEl = (n: Node): n is HTMLElement => n.nodeType === 1;
const grey = (n: Node) => isEl(n) && (n.matches(".sk, .psk") || !!n.querySelector(".sk, .psk"));

/** What these changes brought in place of something grey. */
export function arrivals(changes: readonly MutationRecord[]): Set<HTMLElement> {
  const out = new Set<HTMLElement>(), left = new Set<Node>();
  for (const c of changes) for (const n of c.removedNodes) if (grey(n)) left.add(c.target);
  for (const c of changes) {
    const to = c.target as HTMLElement;
    // a part whose turn it is (components/Reserve.tsx InOrder): it was there, hidden
    if (c.type === "attributes") { if (!to.hidden && to.matches(".in-order")) for (const n of to.children) out.add(n as HTMLElement); continue; }
    if (left.has(to) || to.matches(".reserve-in")) for (const n of c.addedNodes) out.add(isEl(n) ? n : to);
  }
  // not what is gone again, and not one skeleton after another
  for (const n of out) if (!n.isConnected || n.matches(".sk, .psk") || n.querySelector(".psk")) out.delete(n);
  return out;
}

export function watchArrivals(root: Node = document.body): () => void {
  if (typeof MutationObserver === "undefined") return () => {};
  const seen = new MutationObserver((changes) => {
    const came = arrivals(changes);
    if (came.size && !reducedMotion()) for (const n of came) n.animate?.([{ opacity: 0 }, { opacity: 1 }], { duration: FADE_MS, easing: EASE });
  });
  seen.observe(root, { childList: true, subtree: true, attributes: true, attributeFilter: ["hidden"] });
  return () => seen.disconnect();
}
