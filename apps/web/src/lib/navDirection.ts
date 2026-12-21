// D7-1 (#1660, docs/design/motion_loading_v5.md section 1): which way a navigation goes, from the history, not from
// the address's depth. Back from /rule/rules/x to /rule/rules is "back" (it used to slide in from the right like a push).
//   - a replace (a redirect, a segment that rewrites the query) does not animate: "none";
//   - between two kept tab pages: "tab", whatever the index says;
//   - a lower history index: "back"; a higher one: "forward" to a detail page; to a tab page "tab", or "back" when it
//     is the tab the detail page belongs to (a tab tapped while on its own detail page).
// The answer is written on <html data-nav> before React draws the new page, so the page transition's CSS
// (app.css, ::view-transition-*(.kb-nav)) and the older browsers' entrance (main[data-nav]) both read it.

export type NavDirection = "tab" | "forward" | "back" | "none";

export function navDirection(from: string, to: string, fromIdx: number | null, toIdx: number | null, replace: boolean,
  isTab: (path: string) => boolean): NavDirection {
  if (replace) return "none";
  if (from === to) return "none";
  if (isTab(from) && isTab(to)) return "tab";
  if (fromIdx !== null && toIdx !== null && toIdx < fromIdx) return "back";
  // a tab tapped while on a detail page: back if the detail is that tab's own (/positions/137 → /positions), else a tab
  if (isTab(to)) return to !== "/" && from.startsWith(`${to}/`) ? "back" : "tab";
  return "forward";
}

const idxOf = (state: unknown): number | null => {
  const i = (state as { idx?: unknown } | null)?.idx;
  return typeof i === "number" ? i : null;
};

/** Watch the history and write each navigation's direction on <html data-nav>. Returns the undo. Called once at start. */
export function watchNavDirection(isTab: (path: string) => boolean, win: Window = window): () => void {
  const h = win.history, root = win.document.documentElement;
  let path = win.location.pathname, idx = idxOf(h.state);
  const set = (to: string, toIdx: number | null, replace: boolean) => {
    root.dataset.nav = navDirection(path, to, idx, toIdx, replace, isTab);
    path = to; idx = toIdx;
  };
  const push = h.pushState, replace = h.replaceState;
  const pathOf = (url: string | URL | null | undefined) => (url == null ? win.location.pathname : new URL(String(url), win.location.href).pathname);
  h.pushState = function (state, unused, url) { set(pathOf(url), idxOf(state), false); return push.call(this, state, unused, url); };
  h.replaceState = function (state, unused, url) {
    // a replace keeps the direction of the navigation it belongs to only when the page stays the same
    const to = pathOf(url);
    if (to !== path) set(to, idxOf(state), true); else idx = idxOf(state);
    return replace.call(this, state, unused, url);
  };
  const pop = () => set(win.location.pathname, idxOf(h.state), false);
  win.addEventListener("popstate", pop, true);
  return () => { h.pushState = push; h.replaceState = replace; win.removeEventListener("popstate", pop, true); delete root.dataset.nav; };
}

/** The page area's data-nav for browsers without same-document View Transitions (app.css: "push" slides in from the
 *  right, "back" from the left, "tab" rises, "none" does not move): taken from <html data-nav>, so Back no longer slides
 *  in like a push. Before the first navigation (a cold start) it falls back to the address rule `byPath`. */
export function mainNav(path: string, byPath: (path: string) => "tab" | "push", doc: Document | undefined = typeof document === "undefined" ? undefined : document): "tab" | "push" | "back" | "none" {
  const d = doc?.documentElement.dataset.nav as NavDirection | undefined;
  if (d === "forward") return "push";
  if (d === "back" || d === "tab" || d === "none") return d;
  return byPath(path);
}
