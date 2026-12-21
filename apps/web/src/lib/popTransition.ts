// D7-1 (#1660, motion_loading_v5.md section 1): Back and Forward animate like a tap does.
// React renders an update made during a `popstate` event at once, with the sync lane, so that the browser can restore
// the scroll place; an update with the sync lane never starts a view transition. So the browser's Back (a position page
// to Home) showed the new page with no slide, while the same move by a tap slid. Here the popstate is held for one task
// and sent again: the router then updates outside the browser's event, as an ordinary transition, and Shell's
// <ViewTransition> runs with the direction lib/navDirection.ts wrote. Our own pages keep their scroll place
// (components/KeptPages.tsx), so nothing needs the sync render.
// Left alone: a browser without view transitions (nothing to gain), and a Back the browser animates itself (a swipe on a
// phone: `hasUAVisualTransition`), which must not get a second animation.

/** Hold each popstate for one task and send it again. Call once at start, before the router and watchNavDirection
 *  listen. Returns the undo. */
export function deferPopstate(win: Window = window): () => void {
  let replaying = false;
  const onPop = (e: PopStateEvent) => {
    if (replaying) return;
    if (typeof (win.document as { startViewTransition?: unknown }).startViewTransition !== "function") return;
    if ((e as PopStateEvent & { hasUAVisualTransition?: boolean }).hasUAVisualTransition) return;
    e.stopImmediatePropagation();
    win.setTimeout(() => {
      replaying = true;
      try { win.dispatchEvent(new PopStateEvent("popstate", { state: e.state })); } finally { replaying = false; }
    }, 0);
  };
  win.addEventListener("popstate", onPop, true);
  return () => win.removeEventListener("popstate", onPop, true);
}
