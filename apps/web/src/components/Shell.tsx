import { useQuery } from "@tanstack/react-query";
import { Suspense, ViewTransition, lazy, memo, useEffect, useMemo, useRef, useState, type ComponentProps, type ReactNode } from "react";
import { Link, Navigate, useLocation, useOutletContext } from "react-router-dom";
import { RunSwitch } from "../profiles/RunSwitch";
import { api, type Overview, type Run } from "../lib/api";
import { signOutHere } from "../lib/signout";
import { LEVELS, curve } from "../lib/model";
import { type Limits, defaultRun, liveRun, riskStatus, runEndedRed } from "../lib/derive";
import { meterLimits } from "../lib/endline";
import { endedByRestart } from "../lib/haltend";
import { PageSkeleton, skeletonFor } from "./PageSkeleton";
import { SafetyFallback } from "./SafetyFallback";
import { atClock } from "../lib/fmt";
import { pageHeading } from "../lib/pagetitle";
import { mainNav } from "../lib/navDirection";
import { useTabTapTop } from "./tabtop";
import { useTapped } from "./tapped";
import { ErrorState } from "./States";
import { STALE, overviewPollMs, poll } from "../lib/poll";
import { noteRead } from "../lib/commandstore";
import { type Book, type SeriesPoint, bookChecks, potNow } from "../lib/book";
import type { Snapshot } from "../lib/snapshot";
import { engineClock } from "../lib/engineclock";
import { exitKinds } from "../lib/engineevents";
import { type Experiment, experimentTag, experimentsFrom, multiDayFrom } from "../lib/experiment";
import { ExperimentSheetBody, engineDetail } from "./Experiment";
import { ruleName } from "../lib/rulenames";
import { type StopFacts, holdingsLine, stopFacts } from "../lib/stopfacts";
import { Sheet } from "./SheetLater";
import { NavMenu } from "./NavMenu";
import { DEST, preloadRoute } from "../routes";
import { anchorFor, useGlow } from "../lib/glow";
import { BRAND, NAME } from "../brand/brand";
import { Logo } from "./Logo";
import { CREDIT_URL } from "../lib/logos";
import { useDrawOnView } from "../lib/motion";
import { KeptPages, slotOf } from "./KeptPages";
import { type HealthEvent, JOURNAL_REASON, journalDamaged } from "../lib/journalstop";
import { EVERY, type Freshness, freshness } from "../lib/freshness";
import { FreshNote } from "./Fresh";
import { newestBeats, seenOff } from "../lib/engineseen";
import { DB_DOWN, DB_DOWN_WHY, DB_ERROR, dbUnreachable, hostOf, lastSeenText } from "../lib/ownernotes";
import { AHEAD_S, serverNow } from "../lib/serverclock";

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

export interface RunCtx {
  run: Run; runs: Run[]; overview: Overview | undefined;
  /** Safety only (W10-1): `run` is the run in progress there; this is the one the other pages show, when it is another. */
  viewed?: Run | null;
  /** The list of runs is from before: reading it again failed. */
  runsUnread?: boolean;
  /** v4: the header's "Day vs stop" and "Run drawdown" meters, for pages that show them on phones (Home, More). */
  meters?: { dayPct: number; dd: number; replay: boolean; limits?: Limits | null };
  /** M-2 (#1279): the page's own connection, for engineChip on Home. */
  link?: PageLink;
  /** v4: the risk strip's state; Home shows it as its own status row instead of the strip. */
  risk?: { severity: "ok" | "warn" | "breach"; items: string[]; red?: string[] };
  /** v4: the red kinds in force (halts, the run ended, the daily stop, watchdog or dead-man, book problems). */
  red?: string[];
  /** v4: pick another run (the picker lives in More on phones). */
  pickRun?: (id: number) => void;
  /** W-2: what the holdings have at the broker, from the book's own stop state (lib/stopfacts.ts). Absent or not
   *  `known`: the book has not been read, and no page says anything about stop orders. */
  stops?: StopFacts;
  /** P7-2 (#1633): the figures are the last visit's (lib/snapshot.ts), read at this time (ms); Home shows them with their
   *  time and an updating mark. Only Home is ever given such figures, and never the safety state (risk, red, meters). */
  asOf?: { at: number; book?: Book | null; series?: SeriesPoint[] | null } | null;
  /** Set when the overview failed and has no data to show; pages show an error with a retry instead of a skeleton. */
  overviewError?: unknown; retryOverview?: () => void;
}
export const useRunCtx = () => useOutletContext<RunCtx>();

// Page map v6 (docs/design/page_map_v6.md; #1600, the owner's decision of 17 Dec 2026). Five places: Home, Portfolio
// (open and closed positions, and Activity), Rules (the current rule, the rules library, stock lists and themes),
// Safety, and More (Results, Settings, Help, Sign out). Desktop: Home, Portfolio, Rules, Safety and Results as links,
// Settings, Help and Sign out under the account menu (⚙). Tablets (761-1099 px): the first four, Results under More ▾.
// Phones: the tab bar Home · Portfolio · Rules · Safety · More.
const NAV: { to: string; label: string; icon: string }[] = [
  { to: "/", label: "Home", icon: "M3 11 L12 4 L21 11 V20 H14 V14 H10 V20 H3 Z" },
  { to: "/positions", label: "Portfolio", icon: "M4 7 H20 M4 12 H20 M4 17 H14" },
  { to: DEST.rules, label: "Rules", icon: "M4 7 H14 M18 7 H20 M4 17 H8 M12 17 H20 M16 5 A2 2 0 1 0 16 9 A2 2 0 1 0 16 5 M10 15 A2 2 0 1 0 10 19 A2 2 0 1 0 10 15" },
  { to: "/safety", label: "Safety", icon: "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z" },
  { to: DEST.results, label: "Results", icon: "M5 20 V12 M12 20 V5 M19 20 V9" },
];
/** Tablets (page_map_v6.md section 3): the first four links show; Results folds into More ▾. */
const SHOWN = 4;
const MORE_ICON = "M5 11 a1 1 0 1 0 .01 0 Z M12 11 a1 1 0 1 0 .01 0 Z M19 11 a1 1 0 1 0 .01 0 Z";
const GEAR_ICON = "M12 15 A3 3 0 1 0 12 9 A3 3 0 1 0 12 15 Z M19.4 15 a1.65 1.65 0 0 0 .33 1.82 l.06 .06 a2 2 0 1 1 -2.83 2.83 l-.06 -.06 a1.65 1.65 0 0 0 -1.82 -.33 a1.65 1.65 0 0 0 -1 1.51 V21 a2 2 0 1 1 -4 0 v-.09 A1.65 1.65 0 0 0 9 19.4 a1.65 1.65 0 0 0 -1.82 .33 l-.06 .06 a2 2 0 1 1 -2.83 -2.83 l.06 -.06 A1.65 1.65 0 0 0 4.68 15 a1.65 1.65 0 0 0 -1.51 -1 H3 a2 2 0 1 1 0 -4 h.09 A1.65 1.65 0 0 0 4.6 9 a1.65 1.65 0 0 0 -.33 -1.82 l-.06 -.06 a2 2 0 1 1 2.83 -2.83 l.06 .06 A1.65 1.65 0 0 0 9 4.68 a1.65 1.65 0 0 0 1 -1.51 V3 a2 2 0 1 1 4 0 v.09 a1.65 1.65 0 0 0 1 1.51 a1.65 1.65 0 0 0 1.82 -.33 l.06 -.06 a2 2 0 1 1 2.83 2.83 l-.06 .06 A1.65 1.65 0 0 0 19.4 9 a1.65 1.65 0 0 0 1.51 1 H21 a2 2 0 1 1 0 4 h-.09 a1.65 1.65 0 0 0 -1.51 1 Z";
/** The phone's tabs, by the address each one opens first. */
export const TABS = ["/", "/positions", DEST.rules, "/safety", "/more"] as const;
export type Tab = (typeof TABS)[number];
/** The addresses under each tab other than Home: the tab is the active one on all of them. Anything else is under More
 *  (Results, Settings, Help and the old addresses that redirect there). */
export const UNDER: Record<Exclude<Tab, "/" | "/more">, string[]> = {
  "/positions": ["/positions", "/activity", "/portfolio", "/trades", "/tape", "/holdings"],
  [DEST.rules]: ["/rule", "/rules", "/strategy", "/gate", "/profiles"],
  "/safety": ["/safety", "/health"],
};
const under = (path: string, p: string) => path === p || path.startsWith(p + "/");
/** Which tab a page belongs to. */
export function tabOf(path: string): Tab {
  if (path === "/") return "/";
  for (const [tab, ps] of Object.entries(UNDER)) if (ps.some((p) => under(path, p))) return tab as Tab;
  return "/more";
}
/** Pages reached from More: the More tab is the active one on them (Results, Settings, Help). */
export const UNDER_MORE = ["/more", "/results", "/report", "/settings", "/how"];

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

/** The Safety tab's dot: red while a halt or breach is in force, amber while the engine is offline in market hours
 *  (asleep at night is no dot). */
export type EngineDot = "breach" | "offline" | null;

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

// `managing` is the heartbeat's word for "outside the retired intraday entry window" (engine/core.py _may_enter): it
// says nothing about the rule that runs, so it reads as "Running" too (third audit, W-3). What blocks buys is the
// trading-state line's to say (lib/tradingstate.ts, from trading_state and entry_block).
const STATE_TEXT: Record<string, string> = {
  trading: "Running", managing: "Running", market_closed: "Market closed", idle: "Idle",
  starting: "Starting", error: "Error, retrying", preparing: "Loading price history",
};

/** M-2 (#1279): this page's own link: the device is offline, or the last read of the database failed.
 *  `answered`: it failed with an answer, an error of any code. `off`: kaibo's health still answers and saw no fresh
 *  check-in: it is off, not unknown. `since`: the time of the last good answer (ms), or null. */
export interface PageLink { offline: boolean; dbDown: boolean; answered?: boolean; off?: boolean; since: number | null }
export interface EngineChip { dot: string; text: string; sub: string; live: boolean;
  /** M-2: the page lost its connection; the engine's state is unknown, not "off" */
  lost?: boolean;
  /** Not live, but on purpose: outside market hours (the Mac's night, lib/engineclock.ts). A calm, neutral state. */
  asleep: boolean;
  /** The Home row's words for an engine that is not live. */
  note: string;
  /** N2 (ui_after_engine_v3): stopped by a damaged journal. Never "asleep": red, needs the owner at the Mac. */
  journal?: boolean;
  /** #604: how old the heartbeat is (lib/freshness.ts), while the engine should be beating: absent when it is live, or
   *  asleep or off on purpose. */
  fresh?: Freshness;
  /** N6 (#724): the machine it was last seen on, while it is offline in market hours (the owner's screens only). */
  host?: string;
  /** #886 (W-11): not seen since the Mac's wake time, before the open (amber). */
  late?: boolean;
  /** #1326 (UI-08): the first answer has not come yet: neutral "Checking…", never "offline" or "Off". */
  checking?: boolean }

/** `events`: kb_health's events when the page has them (a damaged-journal stop is only visible there). `nowMs`: the
 *  server's clock (lib/serverclock.ts, #886 W-12), so a device clock set wrong never makes a live engine "offline". */
export function engineChip(o: Overview | undefined, run: Run, events?: HealthEvent[], nowMs = serverNow(), link?: PageLink): EngineChip {
  const beat = o?.heartbeat.find((h) => h.process === "engine");
  if (run.kind === "replay") return { dot: "var(--ai)", text: "Replay", sub: "past data", live: false, asleep: false, note: "" };
  // M-2 (#1279): with no connection (the device's, or to the database) a heartbeat this page holds only ages: past its
  // limit it says nothing about the engine. "Connection lost", amber, never "off" or "needs you".
  if (link && (link.offline || (link.dbDown && !link.off)) && (!beat || (nowMs - new Date(beat.ts).getTime()) / 1000 > 90)) {
    const since = link.since !== null ? ` since ${atClock(link.since)}` : "";
    const what = link.offline ? "this device is offline" : link.answered ? DB_ERROR : `no answer from ${NAME}'s database`, text = link.answered && !link.offline ? "State unknown" : "Connection lost";
    return { dot: "var(--stale)", text, sub: `${what}${since}`, live: false, asleep: false, lost: true,
      note: `${text}: ${what}${since}. Whether ${NAME} is running is unknown here, not off; it does not depend on this device.` };
  }
  if (journalDamaged(events, beat))
    return { dot: "var(--fail)", text: "Stopped — journal damaged", sub: "needs you at the Mac", live: false, asleep: false,
      note: `Stopped — ${JOURNAL_REASON}`, journal: true };
  const offline = `${NAME} is not running · no new trades until it is back`;
  if (!beat) {
    // #1326 (UI-08): no answer yet: nothing is known about the engine, so the chip says so, neutral, with no dot on the tab
    if (!o) return { dot: "var(--text-3)", text: "Checking…", sub: "waiting for the first answer", live: false, asleep: true, note: "", checking: true };
    const c = engineClock(new Date(nowMs), null);
    if (c.kind === "late") return { dot: "var(--stale)", text: `${NAME} late`, sub: `expected since ${c.wake}`, live: false, asleep: false, note: c.text, late: true };
    return { dot: "var(--stale)", text: "Not running", sub: "never connected", live: false, asleep: false, note: offline };
  }
  const now = new Date(nowMs);
  const age = (now.getTime() - new Date(beat.ts).getTime()) / 1000;
  const state = beat.detail?.state ?? "unknown";
  // #886 (W-12): stamped ahead of the database's clock: not called live, since its age proves nothing
  if (state !== "stopped" && age < -AHEAD_S)
    return { dot: "var(--warn)", text: `${NAME}'s clock ahead`, sub: "its last check-in is dated in the future", live: false, asleep: false,
      note: `${NAME}'s clock is ahead of the database's, so this page cannot tell whether it is running` };
  if (state === "stopped" || age > 90) {
    const c = engineClock(now, beat);
    // W-11: late before the open is amber, like offline in market hours
    if (c.kind === "late") return { dot: "var(--stale)", text: `${NAME} late`, sub: `expected since ${c.wake}`, live: false, asleep: false, note: c.text, late: true };
    if (c.kind !== "offline")
      return { dot: "var(--text-3)", text: c.kind === "asleep" ? `${NAME} asleep` : "Not running", sub: c.wake ? `starts ${c.wake}` : "market closed",
        live: false, asleep: true, note: c.text };
    const fresh = freshness(Date.parse(beat.ts), EVERY.heartbeat, now.getTime());
    const host = hostOf(beat.detail) ?? undefined;
    return { dot: "var(--stale)", text: "Not running", sub: fresh.text ?? "", live: false, asleep: false,
      note: host ? `${c.text} · ${lastSeenText(host)}` : c.text, fresh, host };
  }
  return { dot: state === "error" ? "var(--warn)" : "var(--live)", text: STATE_TEXT[state] ?? state,
    sub: beat.detail?.host ?? "", live: true, asleep: false, note: "" };
}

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

/** Paper runs: the pot marked to market (lib/book.ts potNow): the multi-day book's close_equity (kb_book) with the
 *  intraday sleeve's change today; before the first ledger close, the worse of broker and shadow equity in today's
 *  intraday ledger row, else closed P&L. Stakeholder, 18 Nov 2026: never the sum of closed trades while stocks are held. */
export function livePot(run: Run, o: Overview | undefined, book?: Book | null, series?: SeriesPoint[] | null) {
  return potNow(run, o, book, series);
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

/** #886: whether this device has a connection (navigator.onLine and its events). */
export function useOnline(): boolean {
  const [on, set] = useState(() => (typeof navigator === "undefined" ? true : navigator.onLine !== false));
  useEffect(() => {
    const up = () => set(true), down = () => set(false);
    window.addEventListener("online", up);
    window.addEventListener("offline", down);
    return () => { window.removeEventListener("online", up); window.removeEventListener("offline", down); };
  }, []);
  return on;
}

/** "14:05" on this device's clock, for "the figures are from 14:05". */

/** The pages a tab or a segment opens: a fade, never a push, whatever their depth (page map v6). */
export const TAB_PAGES = ["/", "/positions", "/activity", DEST.rules, DEST.lists, "/rule", "/safety", "/more", "/results", "/settings", "/how"];
/** v4 PR 7: a detail page (two path segments: /positions/12, /rule/rules/new) is a push; a tab is a fade. */
export const navKind = (path: string) => (!TAB_PAGES.includes(path) && path.split("/").filter(Boolean).length >= 2 ? "push" : "tab");

/** S7-8 (#1648): the header's PAPER pill. While a rule runs as an experiment the pill is a button that opens the
 *  experiment's sheet: Home and Rule keep the full row, the other pages no longer repeat it above their content. */
function PaperPill({ title, exp, md }: { title: string; exp: Experiment | null; md: ReturnType<typeof multiDayFrom> }) {
  const [open, setOpen] = useState(false);
  if (!exp) return <span className="pill" title={title}>PAPER</span>;
  return (
    <>
      <button type="button" className="pill-btn" aria-haspopup="dialog" title={`${title} · ${experimentTag(exp)}`} onClick={() => setOpen(true)}>
        <span className="pill">PAPER<span className="pill-exp" aria-hidden="true"> · EXP</span></span>
        <span className="sr-only">: {experimentTag(exp)}</span>
      </button>
      <Sheet open={open} onClose={() => setOpen(false)} title={ruleName(exp.strategy)}><ExperimentSheetBody e={exp} md={md} /></Sheet>
    </>
  );
}

/** S7-7: pull to refresh is a chunk of its own, loaded only on a touch screen (not in the first load). */
const PullToRefresh = lazy(() => import("./PullRefresh").then((m) => ({ default: m.PullToRefresh })));
const coarse = typeof window !== "undefined" && !!window.matchMedia?.("(pointer: coarse)").matches;
/** S7-7: the pages with pull to refresh. */
export const PULL_PAGES = ["/", "/positions", "/activity"];

/** S7-6: the shell before the run list has answered: the logo, the PAPER pill, the navigation (no dot: nothing is known
 *  yet), a neutral "Checking…" chip and the tab bar, with the page's skeleton. The same places as the loaded shell, so
 *  nothing moves when it arrives. */
function PendingShell({ path, search, children }: { path: string; search: string; /** instead of the skeleton */ children?: ReactNode }) {
  return (
    <div className="shell shell-pending">
      <header className="top">
        <div className="brand-lockup">
          <Link to="/" className="brand" aria-label={`${BRAND} home`}><Logo animate idle /></Link>
          <span className="pill" title="Paper trading only">PAPER</span>
        </div>
        <TopNav dot={null} />
        <div className="spacer" />
        <span className="chip engine-chip" role="status">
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
  const list = runs.data ?? [];
  const { pathname, search, key: visit } = useLocation();
  // W10-1: Safety is about the run in progress, the one its two controls act on, whatever run was picked for the other pages
  const viewed = list.find((r) => r.id === picked) ?? defaultRun(list), run = (pathname === "/safety" ? liveRun(list) : null) ?? viewed;
  // the pages start anew with another run; on Safety only on the way out, so that a question the new run closed says so
  const pagesOf = useRef(viewed?.id);
  if (pathname !== "/safety" || pagesOf.current === undefined) pagesOf.current = viewed?.id;
  const pickRun = (id: number) => { if (id === viewed?.id) return; setPicked(id); try { localStorage.setItem("kb.run", String(id)); } catch { /* storage blocked: the pick lasts this visit */ } };
  const vt = usePageTransition(visit);
  // 5 s only while the engine is live in a session, and only on Home and Safety (P7-12: 15 s on other pages); slower
  // when the market is closed or the engine is off (lib/poll.ts).
  const overview = useQuery({ queryKey: ["overview", run?.id], queryFn: () => noteRead(run!.id, () => api.overview(run!.id)), enabled: !!run,
    placeholderData: snapshot && run?.id === snapshot.runId ? snapshot.overview : undefined, refetchInterval: (q) => overviewPollMs(run, q.state.data, undefined, pathname), refetchIntervalInBackground: false });
  // v4 (Product, 16 Nov 2026): the multi-day book's safety problems are red kinds too (an unprotected stock, books
  // that disagree with the broker), so the phone bar can show them on every page.
  const bookQ = useQuery({ queryKey: ["book", run?.id], queryFn: () => api.book(run!.id), enabled: !!run && run.kind === "paper",
    staleTime: STALE.daily, ...poll(300_000) });
  // N2 (ui_after_engine_v3): kb_health's events, so a damaged-journal stop never reads "asleep"; the cache is the one
  // Engine and Activity use, so Home reads the same answer. #886 (W-12): asked for every paper run now, not only while
  // the engine is not live: its `now` is the database's clock that every heartbeat age is measured on.
  const healthQ = useQuery({ queryKey: ["health"], queryFn: api.health, enabled: !!run && run.kind === "paper", retry: false, ...poll(60_000) });
  // while the overview fails, the health answer may still bring a newer check-in (lib/engineseen.ts)
  const told = useMemo(() => overview.data && overview.isError && healthQ.data ? { ...overview.data, heartbeat: newestBeats(overview.data.heartbeat, healthQ.data.heartbeat) } : overview.data, [overview.data, overview.isError, healthQ.data]);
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
    <SafetyFallback text={runs.isError ? "Your runs couldn't load." : "Your run is still loading."} retry={() => { void runs.refetch(); }} onHeld={setHeld} /></PendingShell>;
  if (runs.isPending) return <PendingShell path={pathname} search={search} />;
  if (!runs.data) return <div className="center"><ErrorState what="Your runs" error={runs.error} retry={() => runs.refetch()} /></div>;
  // Profiles v1 section 4 (F1, #1911): with no run yet the profile picker is the first screen ("Start your first paper run")
  if (!run) return <Navigate to="/start" replace />;

  const lv = run.level ? LEVELS[run.level] : null;
  // P7-2: stored figures. While any of them is on screen: only Home gets them (with their time); the chip, the halt bar,
  // the risk strip and the meters are worked out from live answers only (they wait, as before the first answer); every
  // other page, Safety's Pause and Sell everything among them, waits for the live answers.
  const stored = !!snapshot && (runs.isPlaceholderData || overview.isPlaceholderData);
  const o = stored ? undefined : told;
  const events = healthQ.data?.events;
  // M-2 (#1279): the page's own connection, so a lost link never reads as the engine being off
  const dbDown = !!o && overview.isError, answered = dbDown && !dbUnreachable(overview.error);
  // W8-1: a list of runs that could not be read again is kept, and said to be old
  const gone = dbDown ? overview.error : runs.isError ? runs.error : null;
  const link: PageLink = { offline: !online, dbDown, answered, off: dbDown && seenOff(healthQ.data, serverNow()), since: overview.dataUpdatedAt || null };
  // #1326: no answer because the request failed is not "checking" either: the engine's state is unknown here
  const chip: EngineChip = !o && overview.isError && online
    ? { dot: "var(--stale)", text: "State unknown", sub: "the dashboard got no answer", live: false, asleep: true, note: "" }
    : engineChip(o, run, events, serverNow(), link);
  // #1326: until the first answer the trading line is not computed (it would read "Off"); the chip says "Checking…"
  const ts = run.kind === "paper" && tsm && (o || !online) ? tsm.tradingState(run, o, events, serverNow(), online, dbDown && !link.off ? link.since ?? NaN : null, answered) : null;
  const last = o?.daily.at(-1);
  const c = o ? curve(run.amount_usd, o.daily) : [];
  const live = run.kind === "paper" ? livePot(run, o, bookQ.data) : null;
  const nowPot = live?.pot ?? c.at(-1)?.pot ?? run.amount_usd;
  const peak = Math.max(run.amount_usd, run.peak_equity ?? 0, ...c.map((p) => p.pot));
  const dd = ((peak - nowPot) / peak) * 100;
  const dayPct = live ? (live.today ? live.dayPct : 0) : last ? (last.pnl / (nowPot - last.pnl)) * 100 : 0;
  const active = !stored && run.kind === "paper" && ["scheduled", "running", "paused"].includes(run.status);
  // W4-04 (#1187): a halt the restarted engine no longer holds is not "in force" on the strip or the phone bar either
  const engineBeat = o?.heartbeat.find((h) => h.process === "engine") ?? null;
  const oRisk = o && { ...o, halts_today: (o.halts_today ?? []).filter((h) => !endedByRestart(h, events, engineBeat)) };
  const md = multiDayFrom(engineDetail(o?.heartbeat));
  // W4-02 (#1185): the multi-day book is measured by the engine's book line (as Positions shows it), not by the
  // realised-only curve against the retired day profile's limits
  // S7-10 (#1650): without the engine's book line the meter measures against the same end line as the chart, Results
  // and Rule (lib/endline), never the retired day rules' run drawdown
  const limits = meterLimits(o, run, dd);
  const risk = active ? riskStatus(run, oRisk, dayPct, dd, serverNow(), limits) : { severity: "ok" as const, items: [] as string[], red: [] as string[] };
  const kinds = exitKinds(md);
  const checks = bookQ.data?.session ? bookChecks(bookQ.data, kinds) : null;
  // W-2: every sentence about stop orders is built from the book's own stop state, never written as a fixed fact
  const stops = stopFacts(run.kind === "paper" ? bookQ.data : null, kinds, (md?.rules ?? []).filter((r) => !r.retired).map((r) => r.rule),
    experimentsFrom(engineDetail(o?.heartbeat)).find((e) => e.retirePct !== null)?.retirePct ?? null);
  const red = stored ? [] : [...risk.red, ...(run.kind === "paper" ? runEndedRed(run) : []),
    ...(checks?.missing.length ? [`${checks.missing.length} stock${checks.missing.length === 1 ? " has" : "s have"} no safety stop (${checks.missing.join(", ")})`] : []),
    ...(checks?.reconciled && !checks.reconciled.ok ? [`${NAME}'s books and the broker disagree`] : []),
    ...(chip.journal ? [chip.note] : [])];
  const dot: EngineDot = risk.severity === "breach" ? "breach" : active && !chip.live && !chip.asleep && !chip.lost ? "offline" : null;

  return (
    <div className="shell">
      <a className="skip" href="#main">Skip to content</a>
      <header className="top" ref={headerHeight}>
        <div className="brand-lockup">
          <Link to="/" className="brand" aria-label={`${BRAND} home`}><Logo animate idle /></Link>
          <PaperPill title={lv ? `Paper trading only · ${lv.name} level` : "Paper trading only"}
            exp={run.kind === "paper" ? experimentsFrom(engineDetail(o?.heartbeat)).find((e) => e.experiment) ?? null : null} md={md} />
        </div>
        <TopNav dot={red.length ? "breach" : dot} />
        <div className="spacer" />
        {/* F5 (#1915): the run switcher, every paper run with its profile chip; "Add a profile" at its foot */}
        {run.kind === "paper" && <RunSwitch run={run} runs={list} pickRun={pickRun} overview={o} />}
        {ts && tsm ? (
          // The accessible name is the chip's own text: "Trading: " and the whole line (its reason kept for screen readers
          // on phones, app.css), never an aria-label, which the phones' compact words ("Sell only · Open") could not
          // match (axe label-content-name-mismatch; the nightly check:a11y, #887)
          <Link to="/safety" className={`chip engine-chip ts-chip ${ts.tone}${ts.kind !== "offline" && (red.length || pathname === "/safety") ? " quiet" : ""}`} title={`${tsm.tradingLine(ts)}${ts.detail ? `. ${ts.detail}` : ""} · ${chip.text} · ${chip.sub}${chip.host ? ` · ${lastSeenText(chip.host)}` : ""}`}>
            <span className="sr-only">Trading: </span><tsm.TradingLine s={ts} market={tsm.marketSession(serverNow(), engineBeat)}
              next={ts.tone === "ok" || ts.tone === "calm" ? tsm.nextDecision(engineDetail(o?.heartbeat), serverNow()) : null} />
            <FreshNote f={chip.fresh} what={NAME} inline className="hide-sm" />
            {chip.host && <span className="num hide-sm chip-host">· {lastSeenText(chip.host)}</span>}
            {!!overview.dataUpdatedAt && !stored && <span className="num strip-asof"><span className="sr-only"> · </span>as of {atClock(overview.dataUpdatedAt)}</span>}
          </Link>
        ) : (
          <Link to="/safety" className="chip engine-chip" title={chip.sub}>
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
      {coarse && PULL_PAGES.includes(pathname) && <Suspense fallback={null}><PullToRefresh on /></Suspense>}
      {red.length > 0 && <PhoneHaltBar items={red} stops={stops} />}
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
          {stored && !online ? <div className="card" role="status"><b>Offline · as of {atClock(snapshot.at)}</b>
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
                a page's chunk loads with nothing on screen yet, that page's own skeleton, after 300 ms. */}
            <ViewTransition default={vt}>
            <Suspense fallback={<PageSkeleton page={skeletonFor(pathname, search)} title={pageHeading(pathname)} />}>
              <KeptPages tabs={tabs} ready={ready} context={{ run, viewed: viewed?.id === run.id ? null : viewed, runsUnread: runs.isError, runs: list, overview: stored && pathname === "/" ? overview.data : o, overviewError: !overview.data && overview.isError ? overview.error : undefined,
                retryOverview: () => { void overview.refetch(); }, link, meters: stored ? undefined : { dayPct, dd: limits?.dd ?? dd, replay: run.kind === "replay", limits },
                pickRun, risk, red, stops: stored ? undefined : stops,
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
