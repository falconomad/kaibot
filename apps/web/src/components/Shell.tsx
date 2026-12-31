import { type EngineDot, type RunCtx, fromHealth, pageLink, shellFacts, toldBoth } from "../lib/shellstate";
import { useQuery } from "@tanstack/react-query";
import { Suspense, ViewTransition, lazy, memo, useEffect, useMemo, useRef, useState, type ComponentProps, type ReactNode } from "react";
import { Link, Navigate, useLocation, useOutletContext } from "react-router-dom";
import { RunSwitch } from "../profiles/RunSwitch";
import { api } from "../lib/api";
import { signOutHere } from "../lib/signout";
import { LEVELS } from "../lib/model";
import { defaultRun, liveRun, runAsked } from "../lib/derive";
import { PageSkeleton, skeletonFor } from "./PageSkeleton";
import { atClock } from "../lib/fmt";
import { SafetyFallback } from "./SafetyFallback";
import { useOnline } from "./online";
export { useOnline } from "./online";
import { pageHeading } from "../lib/pagetitle";
import { mainNav } from "../lib/navDirection";
import { useTabTapTop } from "./tabtop";
import { useTapped } from "./tapped";
import { ErrorState } from "./States";
import { STALE, overviewPollMs, poll } from "../lib/poll";
import { noteRead, useLiveRun } from "../lib/commandstore";
import { OFFLINE, figuresStand } from "../lib/writes";
import type { Snapshot } from "../lib/snapshot";
import { type Experiment, engineDetail, experimentTag, multiDayFrom, runExperiments } from "../lib/experiment";
import { ruleName } from "../lib/rulenames";
import { type StopFacts, holdingsLine } from "../lib/stopfacts";
import { Sheet } from "./SheetLater";
import { NavMenu } from "./NavMenu";
import { preloadRoute } from "../routes";
import { DEST, MORE_ICON, NAV, TABS, type Tab, navKind, tabOf, under } from "../lib/navmap";
export type { Tab } from "../lib/navmap";
import { anchorFor, useGlow } from "../lib/glow";
import { BRAND, NAME } from "../brand/brand";
import { Logo } from "./Logo";
import { CREDIT_URL } from "../lib/logos";
import { useDrawOnView } from "../lib/motion";
import { KeptPages, slotOf } from "./KeptPages";
import { FreshNote } from "./Fresh";
import { DB_DOWN, DB_DOWN_WHY, DB_ERROR, dbUnreachable, lastSeenText } from "../lib/ownernotes";
import { serverNow } from "../lib/serverclock";

/** Required attribution for the company logos (AllInvestView's free ticker-logo CDN, stakeholder 18 Nov 2026): one
 *  visible, plain link on every screen that shows logos, phones included. Never hidden, never rel nofollow, sponsored
 *  or ugc. The site sends no referrer (vercel.json), and this link follows that policy like every other link. */
export function LogoCredit() {
  return (
    <p className="credit">
      Logos by <a href={CREDIT_URL} target="_blank" rel="noopener">AllInvestView</a><span className="sr-only"> (opens in a new tab)</span>
    </p>
  );
}

/** Warm a lazy route's chunk when the pointer or keyboard focus reaches its nav link. */
const warm = (to: string) => ({ onPointerEnter: () => { preloadRoute(to); }, onFocus: () => { preloadRoute(to); } });

/** The header's own height as --hdr, so the sticky halt bar sits right under it whatever the header holds (one row, or
 *  the status strip under it) and whatever the text size: measured, never assumed. */
function headerHeight(el: HTMLElement | null) {
  if (!el) return;
  const root = document.documentElement.style;
  const set = () => root.setProperty("--hdr", `${Math.floor(el.getBoundingClientRect().height)}px`);
  set();
  const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(set);
  ro?.observe(el);
  return () => { ro?.disconnect(); root.removeProperty("--hdr"); };
}

export { engineChip, livePot } from "../lib/shellstate";
export type { EngineDot, RunCtx } from "../lib/shellstate";
export const useRunCtx = () => useOutletContext<RunCtx>();

/** Tablets (page_map_v6.md section 3): the first four links show; Results folds into More ▾. */
const SHOWN = 4;
const GEAR_ICON = "M12 15 A3 3 0 1 0 12 9 A3 3 0 1 0 12 15 Z M19.4 15 a1.65 1.65 0 0 0 .33 1.82 l.06 .06 a2 2 0 1 1 -2.83 2.83 l-.06 -.06 a1.65 1.65 0 0 0 -1.82 -.33 a1.65 1.65 0 0 0 -1 1.51 V21 a2 2 0 1 1 -4 0 v-.09 A1.65 1.65 0 0 0 9 19.4 a1.65 1.65 0 0 0 -1.82 .33 l-.06 .06 a2 2 0 1 1 -2.83 -2.83 l.06 -.06 A1.65 1.65 0 0 0 4.68 15 a1.65 1.65 0 0 0 -1.51 -1 H3 a2 2 0 1 1 0 -4 h.09 A1.65 1.65 0 0 0 4.6 9 a1.65 1.65 0 0 0 -.33 -1.82 l-.06 -.06 a2 2 0 1 1 2.83 -2.83 l.06 .06 A1.65 1.65 0 0 0 9 4.68 a1.65 1.65 0 0 0 1 -1.51 V3 a2 2 0 1 1 4 0 v.09 a1.65 1.65 0 0 0 1 1.51 a1.65 1.65 0 0 0 1.82 -.33 l.06 -.06 a2 2 0 1 1 2.83 2.83 l-.06 .06 A1.65 1.65 0 0 0 19.4 9 a1.65 1.65 0 0 0 1.51 1 H21 a2 2 0 1 1 0 4 h-.09 a1.65 1.65 0 0 0 -1.51 1 Z";
/** Page titles (document.title) follow the page names (page_map_v6.md section 6). Home keeps the app's own title. */
const TITLES: [string, string][] = [["/positions", "Portfolio"], ["/activity", "Portfolio"], ["/results", "Results"], ["/report", "Results"],
  // N7-7 (#1606): each page under Rules has its own title
  ["/rule/rules/new", "New rule"], ["/rule/rules/", "Rule"], ["/rule/rules", "Rules"], ["/rule/lists", "My lists"], ["/profiles/custom/", "Rule"], ["/profiles/custom", "Rule builder"], ["/rule", "Current rule"], ["/gate", "Current rule"], ["/safety", "Safety"], ["/settings", "Settings"], ["/how", "Help"],
  ["/more", "More"]];
/** A detail page's own name for its address, set while the page knows it (usePageName): a position is "<TICKER> ·
 *  Portfolio" (D7-13, polish_p3_v5.md). Its address carries an id, so the name waits for the page's data. */
const PAGE_NAMES = new Map<string, string>();
export const pageTitle = (path: string) => {
  const t = PAGE_NAMES.get(path) ?? TITLES.find(([p]) => path === p || (p.endsWith("/") ? path.startsWith(p) : path.startsWith(p + "/")))?.[1];
  return t ? `${t} · ${BRAND} · paper` : `${BRAND} · paper`;
};

/** A page names its own title for `path` (null: not known yet, the section's title stays). Set before the shell's title
 *  effect on a first draw (a child's effect runs first), and on its own when the name arrives later. */
export function usePageName(path: string, name: string | null) {
  useEffect(() => {
    if (!name) return;
    PAGE_NAMES.set(path, name);
    if (window.location.pathname === path) document.title = pageTitle(path);
    return () => {
      PAGE_NAMES.delete(path);
      if (window.location.pathname === path) document.title = pageTitle(path);
    };
  }, [path, name]);
}

/** The last address seen under each tab, so a tab opens where its owner left it; a tap on the tab that is already
 *  open goes back to its first page (as on iOS). Kept for this page load only. */
const lastIn = new Map<Tab, string>();
/** Where a tab's link leads from `path` (with its query): its last page, or its first one when it is already open. */
export function tabHref(tab: Tab, path: string): string {
  if (tabOf(path) === tab) return tab;
  return lastIn.get(tab) ?? tab;
}

/** Memoised: the shell re-renders on every poll. The tapped tab lights up at once (components/tapped.ts). */
export const TabBar = memo(function TabBar({ dot }: { dot: EngineDot }) {
  const { pathname, search } = useLocation();
  const tapped = useTapped();
  useGlow(anchorFor(pathname));
  const here = tabOf(pathname);
  if (here !== "/") lastIn.set(here, pathname + search);
  return (
    <nav className="tabbar" aria-label="Main">
      {TABS.map((to) => {
        const n = NAV.find((x) => x.to === to);
        const label = n?.label ?? "More";
        const active = (tapped.on ?? here) === to;
        return (
          <Link key={to} to={tabHref(to, pathname)} {...warm(to)}
            onClick={(e) => tapped.tap(e, to)} className={active ? "active" : undefined} aria-current={active ? "page" : undefined}
            aria-label={to === "/safety" && dot ? `${label}, ${dotName(dot)}` : undefined}>
            <span className="tab-ico">
              <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={n?.icon ?? MORE_ICON} /></svg>
              {to === "/safety" && dot && <i className={`tab-dot ${dot}`} aria-hidden="true" />}
            </span>
            {label}
          </Link>
        );
      })}
    </nav>
  );
});

const dotName = (dot: EngineDot) => (dot === "breach" ? "halted" : dot === "offline" ? "not running" : "");

/** Desktop and tablet navigation (page_map_v5.md sections 3 and 4). Every link is in the row; from 761 to 1099 px the
 *  links after the fourth are hidden by app.css and offered in the More ▾ menu instead, whose label names the current
 *  page when it is one of them. Safety carries the tab bar's dot, and so does More ▾ while Safety is folded into it. */
export function TopNav({ dot }: { dot: EngineDot }) {
  const { pathname } = useLocation();
  const folded = NAV.slice(SHOWN);
  const here = folded.find((n) => under(pathname, n.to) || (n.to === DEST.results && under(pathname, "/report")));
  const tab = tabOf(pathname);
  const isOn = (to: string) => (to === DEST.results ? !!here && here.to === to : tab === to);
  return (
    <nav className="topnav" aria-label="Main">
      {NAV.map((n, i) => (
        <Link key={n.to} to={n.to} {...warm(n.to)} className={[isOn(n.to) && "active", i >= SHOWN && "nav-fold"].filter(Boolean).join(" ") || undefined}
          aria-current={isOn(n.to) ? "page" : undefined}
          aria-label={n.to === "/safety" && dot ? `${n.label}, ${dotName(dot)}` : undefined}>
          {n.label}{n.to === "/safety" && dot && <i className={`tab-dot nav-dot ${dot}`} aria-hidden="true" />}
        </Link>
      ))}
      {/* Safety is no longer folded (page map v6), so More ▾ carries no dot */}
      <NavMenu className="nav-more" label={<>{here ? here.label : "More"} <span aria-hidden="true">▾</span></>} active={!!here}
        buttonLabel={here ? here.label : "More"} dot={null}
        items={folded.map((n) => ({ to: n.to, label: n.label, warm: warm(n.to), dot: null }))} />
    </nav>
  );
}

/** The way to kaibo-intel (Beta), in every header at every width (owner, 29 Dec 2026). A plain link: another app answers at
 *  that path (vercel.json), not a page of this one. It opens in a new tab (owner, 31 Dec 2026).
 *  The menu button's look, so it needs almost no style of its own. */
const IntelLink = () => <a className="navmenu-btn intel" href="/intel/" target="_blank" rel="noopener">Intel <span className="tag">Beta</span><span className="sr-only"> (opens in a new tab)</span></a>;

/** The account menu (⚙, page_map_v5.md section 3; the owner's choice 3A): Settings, Help and Sign out, from 761 px. */
export function AccountMenu() {
  const { pathname } = useLocation();
  return (
    <NavMenu className="account-menu end hide-sm" buttonLabel="Settings and help" active={pathname === "/settings" || pathname === "/how"}
      icon={<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={GEAR_ICON} /></svg>}
      label={null}
      items={[{ to: "/settings", label: "Settings", warm: warm("/settings") }, { to: "/how", label: "Help", warm: warm("/how") },
        { label: "Sign out", onSelect: () => { void signOutHere(); } }]} />
  );
}

/** Memoised (plain values): Home re-renders on every streamed price, a limit meter only when its own figures move. */
export const Meter = memo(function Meter({ label, value, frac }: { label: string; value: string; frac: number }) {
  // the bar grows to its value once the meter is in view (owner, 4 Dec 2026; lib/motion.ts useDrawOnView)
  const [viewRef, drawState] = useDrawOnView<HTMLDivElement>();
  return (
    <div className="meter" ref={viewRef} data-draw={drawState}>
      <div className="row"><span className="cap">{label}</span><span className="num" style={{ fontSize: "var(--t-cap)" }}>{value}</span></div>
      <div className="bar" role="meter" aria-label={label} aria-valuenow={Math.round(frac * 100)} aria-valuemin={0} aria-valuemax={100}>
        <i style={{ transform: `scaleX(${Math.min(1, Math.max(0, frac))})`, background: frac >= 0.8 ? "var(--fail)" : undefined }} />
      </div>
    </div>
  );
});

/** N1: the trading-state line is a lazy chunk (the first load has no room for it): the engine chip shows until it is
 *  here, then the line replaces it. Kept once loaded, so later renders (and tests that load it first) are synchronous. */
type TsMod = typeof import("./TradingState");
let tsMod: TsMod | null = null;
export const loadTradingState = () => import("./TradingState").then((m) => (tsMod = m));
function useTradingState(want: boolean): TsMod | null {
  const [, loaded] = useState(0);
  useEffect(() => { if (want && !tsMod) void loadTradingState().then(() => loaded(1)); }, [want]);
  return tsMod;
}

/** Phones (Product, 16 Nov 2026): a red halt or safety problem shows on every page as one slim line under the header
 *  (36 px to see, 44 px to tap). It opens the list in a sheet. Amber and info states keep the Engine dot and rows. */
function PhoneHaltBar({ items, stops }: { items: string[]; stops: StopFacts }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="haltbar-wrap" role="alert">
      <button type="button" className="haltbar" aria-haspopup="dialog" onClick={() => setOpen(true)}>
        <span className="haltbar-in"><svg width="17" height="17" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 4 L21 20 H3 Z M12 10 V14.5 M12 17.2 H12.01" /></svg><span className="haltbar-text">{items[0]}</span>
          {items.length > 1 && <span className="haltbar-more">+{items.length - 1}</span>}<svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true"><path d="M9 5 L16 12 L9 19" /></svg></span>
      </button>
      <Sheet open={open} onClose={() => setOpen(false)} title="Limit or safety halt in force">
        <ul className="sheet-list">{items.map((t) => <li key={t}>{t}</li>)}</ul>
        <p className="muted">{NAME} applies its limits by itself. {holdingsLine(stops)}</p>
        <p><Link to="/safety" onClick={() => setOpen(false)}>Safety: pause buying or sell everything</Link></p>
      </Sheet>
    </div>
  );
}

/** #886 (W-12): re-read the clock every `ms`, so the line changes when a heartbeat ages past its limit even while no
 *  answer arrives (an offline device, a paused poll). */
function useTick(ms: number): void {
  const [, tick] = useState(0);
  useEffect(() => {
    const id = setInterval(() => tick((n) => n + 1), ms);
    return () => clearInterval(id);
  }, [ms]);
}

/** The words of the PAPER pill's sheet: not in the first load. If they cannot be fetched, the one sentence stands there. */
const ExperimentSheetBody = lazy(() => import("./Experiment").then((m) => ({ default: m.ExperimentSheetBody }), () => ({ default: ({ e }: { e: Experiment; md?: ReturnType<typeof multiDayFrom> }) => <p>{experimentTag(e)}. It never trades real money.</p> })));

/** S7-8 (#1648): the header's PAPER pill. While a rule runs as an experiment the pill is a button that opens the
 *  experiment's sheet: Home and Rule keep the full row, the other pages no longer repeat it above their content. It reads
 *  PAPER alone at every width (owner, 23 Dec 2026); its spoken name says the rest. */
function PaperPill({ title, exp, md }: { title: string; exp: Experiment | null; md: ReturnType<typeof multiDayFrom> }) {
  const [open, setOpen] = useState(false);
  if (!exp) return <span className="pill" title={title}>PAPER</span>;
  return (
    <>
      <button type="button" className="pill-btn" aria-haspopup="dialog" title={`${title} · ${experimentTag(exp)}`} onClick={() => setOpen(true)}>
        <span className="pill">PAPER</span>
        <span className="sr-only">: {experimentTag(exp)}</span>
      </button>
      <Sheet open={open} onClose={() => setOpen(false)} title={ruleName(exp.strategy)}><Suspense fallback={null}><ExperimentSheetBody e={exp} md={md} /></Suspense></Sheet>
    </>
  );
}

/** Whether the red bar stood on the page last time, on this device. */
let redBefore = (() => { try { return !!localStorage.getItem("kb.red"); } catch { return false; } })();
function keepRed(on: boolean) { redBefore = on; try { localStorage.setItem("kb.red", on ? "1" : ""); } catch { /* storage blocked: this visit */ } }

/** S7-7: pull to refresh is a chunk of its own, loaded only on a touch screen (not in the first load). */
const PullToRefresh = lazy(() => import("./PullRefresh").then((m) => ({ default: m.PullToRefresh })));
/** R7-APP-1: draws nothing, so not in the first load; without it a page keeps each figure's own time. */
const NewClose = lazy(() => import("../lib/useNewClose").then((m) => ({ default: m.NewClose }), () => ({ default: () => null })));
const coarse = typeof window !== "undefined" && !!window.matchMedia?.("(pointer: coarse)").matches;
/** S7-7: the pages with pull to refresh. */
export const PULL_PAGES = ["/", "/positions", "/activity"];

/** The logo and the PAPER pill while no run is known. */
const Lockup = () => <div className="brand-lockup"><Link to="/" className="brand" aria-label={`${BRAND} home`}><Logo animate idle /></Link><span className="pill" title="Paper trading only">PAPER</span></div>;

/** S7-6: the shell before the run list has answered: the logo, the PAPER pill, the navigation (no dot: nothing is known
 *  yet), a neutral "Checking…" chip and the tab bar, with the page's skeleton. The same places as the loaded shell, so
 *  nothing moves when it arrives. */
function PendingShell({ path, search, children }: { path: string; search: string; /** instead of the skeleton */ children?: ReactNode }) {
  return (
    <div className="shell shell-pending">
      <header className="top">
        <Lockup />
        <TopNav dot={null} />
        <IntelLink />
        <div className="spacer" />
        {/* the run switcher's place: on a phone the status then stands under the bar from the start */}
        <span className="kb-runsw sk" aria-hidden="true" />
        <span className="chip engine-chip checking" role="status">
          <span aria-hidden="true" style={{ width: 8, height: 8, borderRadius: "var(--r-pill)", display: "inline-block", background: "var(--text-3)", flex: "none" }} />
          <b>Checking…</b>
        </span>
        <AccountMenu />
      </header>
      <div className="body body-pending" aria-busy={!children}><main id="main" tabIndex={-1}>{children ?? <PageSkeleton page={skeletonFor(path, search)} title={pageHeading(path)} delay={0} />}</main></div>
      <TabBar dot={null} />
    </div>
  );
}

/** True once `on` has lasted `ms`. */
function useLasting(on: boolean, ms: number): boolean {
  const [long, setLong] = useState(false);
  useEffect(() => {
    if (!on) return;
    const id = setTimeout(() => setLong(true), ms);
    return () => { clearTimeout(id); setLong(false); };
  }, [on, ms]);
  return on && long;
}

/** Which navigations the browser's page transition animates: only a push or a Back (a detail page). It takes a picture of
 *  the page and holds the whole screen still until the next page is drawn, so a change of tab does without it: the new
 *  page is there at once and rises by itself (components/KeptPages.tsx). Later updates of the same visit never use it. */
function usePageTransition(visit: string): "kb-nav" | "none" {
  const drawn = useRef(visit);
  const [, again] = useState(0);
  const d = typeof document === "undefined" ? undefined : document.documentElement.dataset.nav;
  const vt = drawn.current !== visit && (d === "forward" || d === "back") ? "kb-nav" : "none";
  useEffect(() => {
    drawn.current = visit;
    if (vt === "kb-nav") again((n) => n + 1); // switched off again, or the page's own refresh after a Back would slide twice
  }, [visit]); // eslint-disable-line react-hooks/exhaustive-deps
  return vt;
}

export function Shell({ snapshot = null, tabs, ready }: { snapshot?: Snapshot | null; tabs?: ComponentProps<typeof KeptPages>["tabs"]; ready?: boolean } = {}) {
  // P7-2 (#1633): the last visit's run list and overview stand in (placeholderData: never in the cache) until the live
  // answers land; see `stored` below for what may use them.
  const runs = useQuery({ queryKey: ["runs"], queryFn: api.runs, placeholderData: snapshot?.runs, ...poll(60_000) });
  const [picked, setPicked] = useState<number | null>(() => { try { return Number(localStorage.getItem("kb.run")) || null; } catch { return null; } }); // W6-11: storage may be blocked
  const all = runs.data ?? [];
  const { pathname, search, key: visit } = useLocation();
  // W10-1: Safety is about the run in progress, the one its two controls act on, whatever run was picked for the other pages
  // R8-APP-2: a notification's address names the run it is about; it is shown once, and not kept as the device's own pick
  const [took, setTook] = useState(""), asked = runAsked(search, all);
  if (asked && asked.said !== took && !runs.isPlaceholderData) {
    setTook(asked.said); setPicked(asked.id);
    if (!asked.id) try { localStorage.removeItem("kb.run"); } catch { /* storage blocked */ }
  }
  const viewed = all.find((r) => r.id === picked) ?? defaultRun(all), shown = (pathname === "/safety" ? liveRun(all) : null) ?? viewed;
  // the pages start anew with another run; on Safety only on the way out, so that a question the new run closed says so
  const pagesOf = useRef(viewed?.id);
  if (pathname !== "/safety" || pagesOf.current === undefined) pagesOf.current = viewed?.id;
  const pickRun = (id: number) => { if (id === viewed?.id) return; setPicked(id); try { localStorage.setItem("kb.run", String(id)); } catch { /* storage blocked: the pick lasts this visit */ } };
  const vt = usePageTransition(visit);
  // 5 s only while the engine is live in a session, and only on Home and Safety (P7-12: 15 s on other pages); slower
  // when the market is closed or the engine is off (lib/poll.ts).
  const overview = useQuery({ queryKey: ["overview", shown?.id], queryFn: () => noteRead(shown!.id, () => api.overview(shown!.id)), enabled: !!shown,
    placeholderData: shown?.id === snapshot?.runId ? snapshot?.overview : undefined, refetchInterval: (q) => overviewPollMs(shown, q.state.data, undefined, pathname) });
  // v4 (Product, 16 Nov 2026): the multi-day book's safety problems are red kinds too (an unprotected stock, books
  // that disagree with the broker), so the phone bar can show them on every page.
  const bookQ = useQuery({ queryKey: ["book", shown?.id], queryFn: () => api.book(shown!.id), enabled: !!shown && shown.kind === "paper",
    staleTime: STALE.daily, ...poll(300_000) });
  // N2 (ui_after_engine_v3): kb_health's events, so a damaged-journal stop never reads "asleep"; the cache is the one
  // Engine and Activity use, so Home reads the same answer. #886 (W-12): asked for every paper run now, not only while
  // the engine is not live: its `now` is the database's clock that every heartbeat age is measured on.
  const healthQ = useQuery({ queryKey: ["health"], queryFn: api.health, enabled: !!shown && shown.kind === "paper", retry: false, ...poll(60_000) });
  const told = useMemo(() => toldBoth(overview.data, overview.isError, overview.dataUpdatedAt, healthQ.data, healthQ.dataUpdatedAt), [overview.data, overview.isError, overview.dataUpdatedAt, healthQ.data, healthQ.dataUpdatedAt]);
  // P7-2: stored figures. While any of them is on screen: only Home gets them (with their time); the chip, the halt bar,
  // the risk strip and the meters are worked out from live answers only (they wait, as before the first answer); every
  // other page, Safety's Pause and Sell everything among them, waits for the live answers.
  const stored = !!snapshot && (runs.isPlaceholderData || overview.isPlaceholderData), o = stored ? undefined : told;
  // while they stand in, a read without a connection is asked again and again; NewClose asks once more for what failed all the same
  useEffect(() => { figuresStand(stored); return () => figuresStand(false); }, [stored]);
  const [list, run] = useLiveRun(all, shown, o, overview.dataUpdatedAt);
  const online = useOnline();
  useTick(15_000);
  useTabTapTop();
  const tsm = useTradingState(run?.kind === "paper");
  // Focus order: after a navigation, move focus to the page so keyboard and screen-reader users start at the content.
  const mainRef = useRef<HTMLElement>(null);
  const [held, setHeld] = useState(false), unread = !runs.data || runs.isPlaceholderData;
  const slow = useLasting(pathname === "/safety" && unread, 1_500);
  const standIn = pathname === "/safety" && (held || (unread && (slow || runs.isError)));
  const first = useRef(true);
  useEffect(() => { document.title = pageTitle(pathname); }, [pathname]);
  useEffect(() => {
    if (first.current) { first.current = false; return; }
    // the page's scroll place is KeptPages' (P7-4: a tab page comes back where it was left; a new page at its top)
    mainRef.current?.focus({ preventScroll: true });
  }, [slotOf(pathname)]); // eslint-disable-line react-hooks/exhaustive-deps

  // S7-6 (#1646): the header and the tab bar are drawn before the run list answers; only the page area waits
  // W8-1: a list that is in memory stays when asking again fails. W8-6: on Safety the two controls stand in for a run that
  // is not known yet, and stay while a question is open or a command is on its way.
  if (standIn) return <PendingShell path={pathname} search={search}><h1 className="page-title">Safety</h1>
    <SafetyFallback text={!online ? OFFLINE.title : runs.isError ? "Your runs couldn't load." : "Your run is still loading."} retry={() => { void runs.refetch(); }} onHeld={setHeld} /></PendingShell>;
  if (runs.isPending) return <PendingShell path={pathname} search={search} />;
  if (!runs.data) return <div className="center"><ErrorState what="Your runs" error={runs.error} retry={() => runs.refetch()} /></div>;
  // Profiles v1 section 4 (F1, #1911): with no run yet the profile picker is the first screen ("Start your first paper run")
  // The Custom set-up is on the way to that run (R22-APP-1): the start page's plain header and no run behind the page.
  if (!run) return !pathname.startsWith("/profiles/") ? <Navigate to="/start" replace /> : (
    <div className="shell">
      <header className="top"><Lockup /></header>
      <div className="body"><main id="main" ref={mainRef} tabIndex={-1}><Suspense fallback={<PageSkeleton page={skeletonFor(pathname, search)} title={pageHeading(pathname)} delay={0} />}><KeptPages context={null} /></Suspense></main></div>
      <TabBar dot={null} />
      <footer className="site-foot"><LogoCredit /></footer>
    </div>);

  const lv = run.level ? LEVELS[run.level] : null;
  const events = healthQ.data?.events;
  // M-2 (#1279): the page's own connection, so a lost link never reads as the engine being off
  const dbDown = !!o && overview.isError, answered = dbDown && !dbUnreachable(overview.error);
  // W8-1: a list of runs that could not be read again is kept, and said to be old
  const gone = dbDown ? overview.error : runs.error;
  const link = pageLink({ online, failed: overview.isError, error: overview.error, since: overview.dataUpdatedAt, read: !!o, health: healthQ });
  const heard = !o && overview.isError && healthQ.data ? fromHealth(healthQ.data, run) : undefined;
  const { known, chip, dd, dayPct, limits, risk, md, stops, red, close, dot, engineBeat } = shellFacts({ run, o, heard, book: bookQ.data, events, link, stored, failed: overview.isError });
  // a halt bar that stood here on the last visit keeps its place until the answers say whether it still does
  const redKnown = overview.isError || (!!o && !bookQ.isLoading);
  if (redKnown && !overview.isError && redBefore !== red.length > 0) keepRed(red.length > 0);
  // #1326: until the first answer the trading line is not computed (it would read "Off"); the chip says "Checking…"
  const ts = run.kind === "paper" && tsm && (known || !online) ? tsm.tradingState(run, known, events, serverNow(), online, link.dbDown && !link.off ? link.since ?? NaN : null, link.answered) : null;

  return (
    <div className="shell">
      <a className="skip" href="#main">Skip to content</a>
      <header className="top" ref={headerHeight}>
        <div className="brand-lockup">
          <Link to="/" className="brand" aria-label={`${BRAND} home`}><Logo animate idle /></Link>
          <PaperPill title={lv ? `Paper trading only · ${lv.name} level` : "Paper trading only"}
            exp={run.kind === "paper" ? runExperiments(run, o?.heartbeat).find((e) => e.experiment) ?? null : null} md={md} />
        </div>
        <TopNav dot={red.length ? "breach" : dot} />
        <IntelLink />
        <div className="spacer" />
        {/* F5 (#1915): the run switcher, every paper run with its profile chip; "Add a profile" at its foot */}
        {run.kind === "paper" && <RunSwitch run={run} runs={list} pickRun={pickRun} overview={o} />}
        {ts && tsm ? (
          // The accessible name is the chip's own text: "Trading: " and the whole line (its reason kept for screen readers
          // on phones, app.css), never an aria-label, which the phones' compact words ("Sell only · Open") could not
          // match (axe label-content-name-mismatch; the nightly check:a11y, #887)
          <Link key="ts" to="/safety" className={`chip engine-chip ts-chip ${ts.tone}${ts.kind !== "offline" && (red.length || pathname === "/safety") ? " quiet" : ""}`} title={`${tsm.tradingLine(ts)}${tsm.stateDetail(ts) ? `. ${tsm.stateDetail(ts)}` : ""} · ${chip.text} · ${chip.sub}${chip.host ? ` · ${lastSeenText(chip.host)}` : ""}`}>
            <span className="sr-only">Trading: </span><tsm.TradingLine s={ts} market={tsm.marketSession(serverNow(), engineBeat)}
              next={(ts.tone === "ok" || ts.tone === "calm") && !tsm.noDecision(run, known?.pending_commands) ? tsm.nextDecision(engineDetail(known?.heartbeat), serverNow(), run.standard) : null} />
            <FreshNote f={chip.fresh} what={NAME} inline className="hide-sm" />
            {chip.host && <span className="num hide-sm chip-host">· {lastSeenText(chip.host)}</span>}
            {!!overview.dataUpdatedAt && !stored && <span className="num strip-asof"><span className="sr-only"> · </span>as of {atClock(overview.dataUpdatedAt)}</span>}
          </Link>
        ) : (
          <Link to="/safety" className={`chip engine-chip${run.kind === "paper" && online && !overview.isError ? " checking" : ""}`} title={chip.sub}>
            <span className="sr-only">{NAME}: </span>
            <span className={chip.live ? "live-dot" : undefined} aria-hidden="true"
              style={{ width: 8, height: 8, borderRadius: "var(--r-pill)", display: "inline-block", background: chip.dot, flex: "none" }} />
            <b>{chip.text}</b> {chip.fresh ? <FreshNote f={chip.fresh} what={NAME} inline className="hide-sm" /> : <span className="num hide-sm">{chip.sub}</span>}
            {chip.host && <span className="num hide-sm chip-host">· {lastSeenText(chip.host)}</span>}
          </Link>
        )}
        <AccountMenu />
      </header>
      {/* S7-7 (#1647): pull to refresh where the figures change during the day */}
      <Suspense fallback={null}><NewClose run={shown} book={bookQ.data} overview={o} /></Suspense>
      {coarse && PULL_PAGES.includes(pathname) && <Suspense fallback={null}><PullToRefresh on /></Suspense>}
      {red.length > 0 ? <PhoneHaltBar items={red} stops={stops} />
        : redBefore && !redKnown && <div className="haltbar-wrap" aria-hidden="true"><div className="haltbar"><span className="haltbar-in sk" /></div></div>}
      {/* #886 (W-12): the device has no connection. The figures stay, dated; nothing below is live until it is back. */}
      {!online && (
        <div className="riskstrip warn offline-strip" role="status">
          <b>This device is offline:</b> the figures below are from {stored ? atClock(snapshot.at) : overview.dataUpdatedAt ? atClock(overview.dataUpdatedAt) : "the last answer"} and
          do not update until the connection is back. The engine does not depend on this device.
        </div>
      )}
      {/* N9 (#724): the overview failed at the connection while older figures stay on screen: the database, not the engine */}
      {gone && (
        <div className="riskstrip warn db-down" role="status">
          <b>{answered ? DB_ERROR : dbUnreachable(gone) ? DB_DOWN : "Your runs couldn't be read again"}:</b> the figures below may be behind. {answered || dbUnreachable(gone) ? DB_DOWN_WHY : null} {holdingsLine(stops, NAME)}
          {" "}<button type="button" className="link-btn" onClick={() => { void overview.refetch(); if (runs.isError) void runs.refetch(); }}>Try again</button>
        </div>
      )}
      {risk.severity !== "ok" && pathname !== "/" && pathname !== "/safety" && (
        <div className={`riskstrip ${risk.severity}`} role={risk.severity === "breach" ? "alert" : "status"}>
          <b>{risk.severity === "breach" ? "Limit or safety halt in force:" : "Heads up:"}</b> {risk.items.join(" · ")}
          {" "}<Link to="/safety">Safety</Link>
        </div>
      )}
      {/* v4 PR 1 (audit #9): the halt strip above depends on the overview. Until its first answer the page shows a
          placeholder block of its own (one screen tall, so the footer stays below the fold); the real page is then
          inserted once, with the strip, instead of being pushed down by it. */}
      {/* W8-6: Safety is drawn without the overview: its controls need no figures */}
      {(pathname === "/safety" ? unread : overview.isPending || (stored && pathname !== "/")) ? (
        <div className="body body-pending" aria-busy="true"><main id="main" tabIndex={-1}>
          {stored && (!online || runs.failureCount > 1 || overview.failureCount > 1) ? <div className="card" role="status"><b>Offline · as of {atClock(snapshot.at)}</b>
            <span className="muted">This page needs a connection. <Link to="/">Home</Link> shows the figures from {atClock(snapshot.at)}.</span></div>
            : <PageSkeleton page={skeletonFor(pathname, search)} title={pageHeading(pathname)} delay={0} />}
        </main></div>
      ) : (
        <div className="body" key="ready">
          <main key={pagesOf.current} id="main" ref={mainRef} tabIndex={-1} data-nav={mainNav(pathname, navKind)}>
            {/* P7-3 (#1634): one Suspense for the page area. A navigation is a transition, so while a page's chunk loads the
                page on screen stays; the skeleton shows only when nothing is there yet. P7-4 (#1635): the tab pages stay
                mounted (components/KeptPages.tsx), and a chart draws once per app start, not on every visit. */}
            {/* D7-1 (#1660, motion_loading_v5.md section 1): the page area is the one part that moves on a navigation
                (view-transition class kb-nav; the direction is <html data-nav>, lib/navDirection.ts). D7-10 (#1669): while
                a page's chunk loads with nothing on screen yet, that page's own skeleton, at once: it stood there while the shell waited. */}
            <ViewTransition default={vt}>
            <Suspense fallback={<PageSkeleton page={skeletonFor(pathname, search)} title={pageHeading(pathname)} delay={0} />}>
              <KeptPages tabs={tabs} ready={ready} context={{ run, viewed: viewed?.id === run.id ? null : viewed, runsUnread: runs.isError, runs: list, overview: stored && pathname === "/" ? overview.data : o, overviewError: !overview.data && overview.isError ? overview.error : undefined,
                retryOverview: () => { void overview.refetch(); }, link, meters: stored ? undefined : { dayPct, dd: limits?.dd ?? dd, replay: run.kind === "replay", limits },
                pickRun, risk, red, close, stops: stored ? undefined : stops, filling: stored || (overview.isLoading || bookQ.isLoading || healthQ.isLoading),
                asOf: stored ? { at: snapshot.at, book: snapshot.runId === run.id ? snapshot.book : null, series: snapshot.runId === run.id ? snapshot.series : null } : null } satisfies RunCtx} />
            </Suspense>
            </ViewTransition>
          </main>
        </div>
      )}
      <TabBar dot={red.length ? "breach" : dot} />
      {/* W4-15 (#1267): the credit and the footer line sit in one footer landmark, so no content is outside a landmark.
          page_map_v5.md section 3: New run (now Settings › Runs › Start over…) and Sign out (the account menu) leave it */}
      <footer className="site-foot">
        <LogoCredit />
        <div className="foot">Paper trading only · simulated money · <Link to="/how">Help</Link></div>
      </footer>
    </div>
  );
}
