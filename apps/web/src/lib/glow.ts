// The blue light behind sign-in and /register (app.css, body[data-glow="signin"]::before). Every other page is plain
// (owner, 23 Dec 2026: "only on login screen"); until then each page had it, at an anchor of its own.
import { useEffect } from "react";

/** The glow's centre, as an offset from the middle of the screen in viewport units. The web draws sign-in's only; the phone
 *  app still reads the others until it follows. */
export const ANCHORS = {
  signin: [-50, 50],      // bottom-left, as sign-in always had it
  home: [50, -50],        // top-right
  positions: [36, -50],
  activity: [50, -34],
  engine: [24, -50],
  more: [50, -20],
  start: [50, -50],
} as const satisfies Record<string, readonly [number, number]>;
export type Anchor = keyof typeof ANCHORS;

export const anchorFor = (path: string): Anchor =>
  path === "/" ? "home" : path.startsWith("/positions") ? "positions" : path.startsWith("/activity") ? "activity"
    : path.startsWith("/safety") || path.startsWith("/health") || path.startsWith("/gate") ? "engine" : path.startsWith("/start") ? "start" : "more";

/** Say which place is on screen; the stylesheet draws the light at sign-in only, with its entrance and its slow round. */
export function setGlow(anchor: Anchor, doc: Document | undefined = typeof document === "undefined" ? undefined : document) {
  if (doc?.body && doc.body.dataset.glow !== anchor) doc.body.dataset.glow = anchor;
}

export function useGlow(anchor: Anchor) {
  // gone with its page: a page that names no place (a member's, "not your account") is plain too
  useEffect(() => { setGlow(anchor); return () => { delete document.body.dataset.glow; }; }, [anchor]);
}

/** The emailed sign-in link returns to `/?from=signin` (SignIn.tsx): the marker says that this load is a sign-in's return,
 *  and leaves the address bar. Call once, before the first render. */
export const FROM_SIGNIN = "from=signin";
export function primeGlowFromUrl(loc: Pick<Location, "search" | "pathname" | "hash"> | undefined = typeof location === "undefined" ? undefined : location) {
  if (!loc || !new URLSearchParams(loc.search).has("from")) return false;
  if (new URLSearchParams(loc.search).get("from") !== "signin") return false;
  const rest = new URLSearchParams(loc.search); rest.delete("from");
  const q = rest.toString();
  history.replaceState(history.state, "", `${loc.pathname}${q ? `?${q}` : ""}${loc.hash}`);
  return true;
}

/** Sign-in's light is there from the first frame: decided before the first render, only when the URL is not a sign-in return
 *  or an auth error and no session is stored (the page will be sign-in or /register). It sweeps in from past the
 *  bottom-left corner in 600 ms (app.css kb-glow-arrive); the form is never animated, so it takes focus and clicks from
 *  frame 1. A re-render, a failed attempt or a new message never touches it. Reduced motion: it stands still. */
export function primeGlowArrival(loc: Pick<Location, "search" | "pathname" | "hash"> | undefined = typeof location === "undefined" ? undefined : location,
  doc: Document | undefined = typeof document === "undefined" ? undefined : document,
  store: Pick<Storage, "length" | "key"> | undefined = typeof localStorage === "undefined" ? undefined : localStorage) {
  if (!loc || !doc?.body || doc.body.dataset.glow) return false;
  const q = new URLSearchParams(loc.search);
  if (q.has("from") || q.has("error") || (q.has("code") && loc.pathname !== "/register")) return false;
  if (/(access_token|error)=/.test(loc.hash)) return false;
  if (hasStoredSession(store)) return false;
  setGlow("signin", doc);
  return true;
}

/** A session supabase-js keeps (`sb-<project ref>-auth-token`, lib/supa.ts). A store that throws counts as one, so
 *  nothing moves when we can't tell. */
export function hasStoredSession(store: Pick<Storage, "length" | "key"> | undefined) {
  if (!store) return true;
  try {
    for (let i = 0; i < store.length; i++) if (/^sb-.+-auth-token$/.test(store.key(i) ?? "")) return true;
    return false;
  } catch { return true; }
}
