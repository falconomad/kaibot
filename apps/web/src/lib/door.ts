// Signing in and out as one movement (owner, 24 Dec 2026): the page on screen gives way to the next one instead of being
// swapped for it. The browser's own view transition draws it (navtransitions.css, by <html data-door>):
//   in    the sign-in card lifts away, its light fades and the dashboard comes up;
//   out   the dashboard steps back and the sign-in card rises on its light;
//   step  one card becomes the next (email, code, authenticator code).
// The change itself never waits for the motion: it is made on the next frame, or at once with reduced motion and in a
// browser without view transitions.
import { useEffect, useRef } from "react";
import { flushSync } from "react-dom";

export type Way = "in" | "out" | "step";
let running = 0;

export function through(way: Way, change: () => void): void {
  const doc = document;
  if (typeof doc.startViewTransition !== "function" || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) { change(); return; }
  const mine = ++running, root = doc.documentElement;
  root.dataset.door = way;
  const t = doc.startViewTransition(() => { flushSync(change); });
  const done = () => { if (mine === running) delete root.dataset.door; };
  t.ready.catch(() => undefined); // skipped (a hidden tab, a newer transition): the change is made all the same
  t.finished.then(done, done);
}

/** The title of a card that changes in place: it gets the focus when `card` changes, so a screen reader hears the new one. */
export function useCardTitle(card: unknown) {
  const title = useRef<HTMLHeadingElement>(null), was = useRef(card);
  useEffect(() => { if (was.current !== card) { was.current = card; title.current?.focus({ preventScroll: true }); } }, [card]);
  return { ref: title, tabIndex: -1 };
}
