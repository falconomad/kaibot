// P7-4 (#1635): the tab pages stay mounted once visited. Coming back to a page shows it as it was left: its rows, its
// chart (drawn once per app start, Product for the owner, 17 Dec 2026), its folds and its scroll place, with no fade
// and no new elements. A page that is not shown is inside React's <Activity mode="hidden">: its effects stop (polls,
// observers, timers) and restart when it is shown again; it keeps the address it was left at, so nothing in it reacts to
// another page's address. Detail pages (a position, a rule in the builder) are not kept: they open fresh each time.
// Coming back, the CSS entrance animations of the page are not replayed (`.page-keep.back`, app.css): display:none and
// back would restart them.
//
// A page shown again is drawn in two steps, so a tap never waits for a re-render of a whole page: first the page exactly
// as it was left (React has nothing to do but show it), then, right after that frame, the same page with today's
// figures. And the tab pages are built at an idle moment before their first visit (`tabs`, `ready`), hidden, their effects
// not started, so the first tap finds a page too. Safety is the exception (NOW): its controls and states are never shown from before, not for one frame.
import { Activity, startTransition, useEffect, useLayoutEffect, useContext, useMemo, useRef, useState, type ReactElement, type ReactNode, type Ref } from "react";
import { UNSAFE_LocationContext, UNSAFE_RouteContext, useLocation, useNavigationType, useOutlet, type Location } from "react-router-dom";
import { reducedMotion } from "../lib/a11y";

/** The pages kept mounted, by path (a query belongs to its page: /positions?show=closed is Portfolio's Closed). */
export const KEPT = ["/", "/positions", "/activity", "/rule/rules", "/rule/lists", "/rule", "/safety", "/more", "/results", "/settings", "/how"];
/** The slot a page is shown in: a kept page by its own path; any other page (a detail: a position, a rule in the
 *  builder) by its tab's first segment, so an address change inside it (the builder's first save turns
 *  /rule/rules/new into /rule/rules/<id>) keeps the same page mounted, with its state and focus. */
export const slotOf = (path: string) => (KEPT.includes(path) ? path : `~${path.split("/")[1] ?? ""}`);
/** How long a page shown again keeps its animations at zero length: longer than any entrance (the chart's 2.5 s draw). */
export const BACK_MS = 3_000;

/** Pages that are always drawn with the present state before they are shown. */
export const NOW = ["/safety"];
/** A change of tab: the new page is there from the first frame, more than half visible, and rises the last 4 px. A web
 *  animation, not CSS: `.back` stops the CSS ones of a page shown again. */
const RISE: Keyframe[] = [{ opacity: 0.6, transform: "translateY(4px)" }, { opacity: 1, transform: "none" }];
const RISE_MS = 200, RISE_EASE = "cubic-bezier(.2, .7, .2, 1)"; // --d-base, --ease

/** `ahead`: built before its first visit: its first showing is drawn with the present figures, and its entrance plays. */
interface Kept { el: ReactNode; loc: Location; back: number; ahead?: boolean }

/** A tab page's element inside the shell's outlet context, the same tree whether it is built ahead or opened. */
function TabPage({ page, context }: { page: ReactNode; context: unknown }) {
  const route = useContext(UNSAFE_RouteContext);
  const value = useMemo(() => ({ ...route, outlet: page as ReactElement }), [route, page]);
  return <UNSAFE_RouteContext.Provider value={value}><InOutlet context={context} /></UNSAFE_RouteContext.Provider>;
}
const InOutlet = ({ context }: { context: unknown }) => useOutlet(context);

type Tabs = Readonly<Record<string, ReactElement>>;
const NO_TABS: Tabs = {};

/** `tabs`: the tab pages' own elements, by path (main.tsx). `ready`: their code and first answers are here, so the ones
 *  not visited yet may be built, one per idle moment. */
export function KeptPages({ context, tabs = NO_TABS, ready = false }: { context: unknown; tabs?: Tabs; ready?: boolean }) {
  const location = useLocation();
  const routed = useOutlet(context);
  const own = tabs[location.pathname];
  const outlet = own ? <TabPage page={own} context={context} /> : routed;
  const navType = useNavigationType();
  const key = KEPT.includes(location.pathname) ? location.pathname : null;
  const pages = useRef(new Map<string, Kept>());
  const shownKey = useRef<string | null>(null);
  const [, tick] = useState(0);
  const [drawn, setDrawn] = useState(location.key); // the visit whose figures the page on screen has
  const kept = key ? pages.current.get(key) : undefined;
  const asLeft = drawn !== location.key && !!kept && !kept.ahead && !NOW.includes(location.pathname) && kept.loc.search === location.search && kept.loc.hash === location.hash;
  useEffect(() => {
    if (drawn === location.key) return;
    if (!asLeft) { setDrawn(location.key); return; }
    let t: ReturnType<typeof setTimeout> | undefined;
    const go = () => { t = setTimeout(() => startTransition(() => setDrawn(location.key)), 0); };
    const f = typeof requestAnimationFrame === "undefined" ? (go(), 0) : requestAnimationFrame(go);
    return () => { if (f) cancelAnimationFrame(f); clearTimeout(t); };
  }, [drawn, asLeft, location.key]);
  if (key && asLeft) {
    if (shownKey.current !== key) kept!.back = Date.now();
  } else if (key) {
    const had = kept;
    // a page shown again after another one: its entrance animations are not replayed
    const back = had && !had.ahead && shownKey.current !== key ? Date.now() : had?.back ?? 0;
    pages.current.set(key, { el: outlet, loc: location, back });
  }
  const next = ready ? Object.keys(tabs).find((p) => !pages.current.has(p) && !NOW.includes(p)) : undefined;
  const latest = useRef(context);
  useEffect(() => { latest.current = context; });
  useEffect(() => {
    if (!next) return;
    const idle = (globalThis as { requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number }).requestIdleCallback;
    let on = true;
    const build = () => {
      if (!on || pages.current.has(next)) return;
      pages.current.set(next, { el: <TabPage page={tabs[next]} context={latest.current} />, back: 0, ahead: true,
        loc: { pathname: next, search: "", hash: "", state: null, key: "ahead" } });
      startTransition(() => tick((n) => n + 1));
    };
    const t = setTimeout(() => { if (idle) idle(build, { timeout: 2_000 }); else build(); }, 250);
    return () => { on = false; clearTimeout(t); };
  }, [next, tabs]);
  // after BACK_MS, render once more so `.back` comes off
  const backAt = key ? pages.current.get(key)!.back : 0;
  useEffect(() => {
    if (!backAt) return;
    const t = setTimeout(() => tick((n) => n + 1), Math.max(0, backAt + BACK_MS - Date.now()));
    return () => clearTimeout(t);
  }, [backAt]);

  // Each page's own scroll place: kept while it is away, restored when it is shown again; a new page starts at the top.
  const scrolls = useRef(new Map<string, number>());
  const here = slotOf(location.pathname);
  const shownEl = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const save = () => { if (shownKey.current) scrolls.current.set(shownKey.current, window.scrollY); };
    window.addEventListener("scroll", save, { passive: true });
    return () => window.removeEventListener("scroll", save);
  }, []);
  useLayoutEffect(() => {
    const first = shownKey.current === null; // the first screen keeps the browser's own place (a reload)
    shownKey.current = here;
    if (!first) window.scrollTo?.(0, key !== null ? scrolls.current.get(key) ?? 0 : 0);
    if (!first && document.documentElement.dataset.nav === "tab" && !reducedMotion()) shownEl.current?.animate?.(RISE, { duration: RISE_MS, easing: RISE_EASE });
  }, [here]); // eslint-disable-line react-hooks/exhaustive-deps
  // A link to a part of a page (/rule#evidence) goes there, also when the page has yet to load (audit 8, round 13)
  useEffect(() => {
    const id = location.hash.slice(1);
    // Back shows the page at the place it was left
    if (!id || (navType === "POP" && key !== null && scrolls.current.has(key))) return;
    // until the reader moves the page
    let left = 30, t: ReturnType<typeof setTimeout> | undefined;
    const stop = () => clearTimeout(t);
    const look = () => {
      const el = document.getElementById(id);
      if (el && shownEl.current?.contains(el)) el.scrollIntoView?.(); else if (left--) t = setTimeout(look, 100);
    };
    window.addEventListener("wheel", stop, { passive: true });
    window.addEventListener("touchmove", stop, { passive: true });
    look();
    return () => { stop(); window.removeEventListener("wheel", stop); window.removeEventListener("touchmove", stop); };
  }, [location.key, location.hash]); // eslint-disable-line react-hooks/exhaustive-deps

  const now = Date.now();
  return (
    <>
      {[...pages.current].map(([k, p]) => (
        <Activity key={k} mode={k === key ? "visible" : "hidden"}>
          <KeptPage elRef={k === key ? shownEl : undefined} loc={p.loc} navType={navType} back={k === key && p.back > 0 && now - p.back < BACK_MS}>{p.el}</KeptPage>
        </Activity>
      ))}
      {!key && <div key={here} className="page-keep">{outlet}</div>}
    </>
  );
}

/** One kept page: its own address (frozen while hidden), and its wrapper. */
function KeptPage({ elRef, loc, navType, back, children }: { elRef?: Ref<HTMLDivElement>; loc: Location; navType: ReturnType<typeof useNavigationType>; back: boolean; children: ReactNode }) {
  const value = useMemo(() => ({ location: loc, navigationType: navType }), [loc]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <UNSAFE_LocationContext.Provider value={value}>
      <div ref={elRef} className={back ? "page-keep back" : "page-keep"}>{children}</div>
    </UNSAFE_LocationContext.Provider>
  );
}
