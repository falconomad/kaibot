// P7-4 (#1635): the tab pages stay mounted once visited. Coming back to a page shows it as it was left: its rows, its
// chart (drawn once per app start, Product for the owner, 17 Dec 2026), its folds and its scroll place, with no fade
// and no new elements. A page that is not shown is inside React's <Activity mode="hidden">: its effects stop (polls,
// observers, timers) and restart when it is shown again; it keeps the address it was left at, so nothing in it reacts to
// another page's address. Detail pages (a position, a rule in the builder) are not kept: they open fresh each time.
// Coming back, the CSS entrance animations of the page are not replayed (`.page-keep.back`, app.css): display:none and
// back would restart them.
import { Activity, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { UNSAFE_LocationContext, useLocation, useNavigationType, useOutlet, type Location } from "react-router-dom";

/** The pages kept mounted, by path (a query belongs to its page: /positions?show=closed is Portfolio's Closed). */
export const KEPT = ["/", "/positions", "/activity", "/rule/rules", "/rule/lists", "/rule", "/safety", "/more", "/results", "/settings", "/how"];
/** The slot a page is shown in: a kept page by its own path; any other page (a detail: a position, a rule in the
 *  builder) by its tab's first segment, so an address change inside it (the builder's first save turns
 *  /rule/rules/new into /rule/rules/<id>) keeps the same page mounted, with its state and focus. */
export const slotOf = (path: string) => (KEPT.includes(path) ? path : `~${path.split("/")[1] ?? ""}`);
/** How long a page shown again keeps its animations at zero length: longer than any entrance (the chart's 2.5 s draw). */
export const BACK_MS = 3_000;

interface Kept { el: ReactNode; loc: Location; back: number }

export function KeptPages({ context }: { context: unknown }) {
  const outlet = useOutlet(context);
  const location = useLocation();
  const navType = useNavigationType();
  const key = KEPT.includes(location.pathname) ? location.pathname : null;
  const pages = useRef(new Map<string, Kept>());
  const shownKey = useRef<string | null>(null);
  if (key) {
    const had = pages.current.get(key);
    // a page shown again after another one: its entrance animations are not replayed
    const back = had && shownKey.current !== key ? Date.now() : had?.back ?? 0;
    pages.current.set(key, { el: outlet, loc: location, back });
  }
  // after BACK_MS, render once more so `.back` comes off
  const [, tick] = useState(0);
  const backAt = key ? pages.current.get(key)!.back : 0;
  useEffect(() => {
    if (!backAt) return;
    const t = setTimeout(() => tick((n) => n + 1), Math.max(0, backAt + BACK_MS - Date.now()));
    return () => clearTimeout(t);
  }, [backAt]);

  // Each page's own scroll place: kept while it is away, restored when it is shown again; a new page starts at the top.
  const scrolls = useRef(new Map<string, number>());
  const here = slotOf(location.pathname);
  useEffect(() => {
    const save = () => { if (shownKey.current) scrolls.current.set(shownKey.current, window.scrollY); };
    window.addEventListener("scroll", save, { passive: true });
    return () => window.removeEventListener("scroll", save);
  }, []);
  useLayoutEffect(() => {
    const first = shownKey.current === null; // the first screen keeps the browser's own place (a reload)
    shownKey.current = here;
    if (!first) window.scrollTo?.(0, key !== null ? scrolls.current.get(key) ?? 0 : 0);
  }, [here]); // eslint-disable-line react-hooks/exhaustive-deps

  const now = Date.now();
  return (
    <>
      {[...pages.current].map(([k, p]) => (
        <Activity key={k} mode={k === key ? "visible" : "hidden"}>
          <KeptPage loc={p.loc} navType={navType} back={k === key && p.back > 0 && now - p.back < BACK_MS}>{p.el}</KeptPage>
        </Activity>
      ))}
      {!key && <div key={here} className="page-keep">{outlet}</div>}
    </>
  );
}

/** One kept page: its own address (frozen while hidden), and its wrapper. */
function KeptPage({ loc, navType, back, children }: { loc: Location; navType: ReturnType<typeof useNavigationType>; back: boolean; children: ReactNode }) {
  const value = useMemo(() => ({ location: loc, navigationType: navType }), [loc]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <UNSAFE_LocationContext.Provider value={value}>
      <div className={back ? "page-keep back" : "page-keep"}>{children}</div>
    </UNSAFE_LocationContext.Provider>
  );
}
