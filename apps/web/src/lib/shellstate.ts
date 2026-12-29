// What the frame of every page works out from the server's answers, with no DOM: the engine chip, the limits in force
// (risk, red), the Safety tab's dot and what a page gets of it all (RunCtx). The web's components/Shell.tsx and the
// phone app's frame (apps/mobile/src/run.tsx) both call it, so the two can never disagree about a halt.
import { atClock } from "./fmt";
import type { Health, Overview, Run } from "./api";
import { curve } from "./model";
import { type Limits, etToday, riskStatus, runEndedRed } from "./derive";
import { type Close, bookOneStock, booksCleared } from "./accountread";
import { meterLimits, runEnd } from "./endline";
import { endedByRestart, haltCleared, pausedByStops } from "./haltend";
import { type Book, type SeriesPoint, bookChecks, heldBook, potNow } from "./book";
import { engineClock } from "./engineclock";
import { exitKinds } from "./engineevents";
import { engineDetail, multiDayFrom } from "./experiment";
import { type StopFacts, stopFacts } from "./stopfacts";
import { type HealthEvent, JOURNAL_REASON, journalDamaged } from "./journalstop";
import { EVERY, type Freshness, freshness } from "./freshness";
import { DB_ERROR, dbUnreachable, hostOf, lastSeenText } from "./ownernotes";
import { newestBeats, seenOff } from "./engineseen";
import { AHEAD_S, serverNow } from "./serverclock";
import { NAME } from "../brand/brand";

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
  /** R18-APP-1, R18-APP-3: the run's last comparison of a close; null until the book is read, and before the first close. */
  close?: Close | null;
  /** v4: pick another run (the picker lives in More on phones). */
  pickRun?: (id: number) => void;
  /** W-2: what the holdings have at the broker, from the book's own stop state (lib/stopfacts.ts). Absent or not
   *  `known`: the book has not been read, and no page says anything about stop orders. */
  stops?: StopFacts;
  /** The run's first answers (figures, book, engine) are on their way: what stands on them is still a placeholder. */
  filling?: boolean;
  /** P7-2 (#1633): the figures are the last visit's (lib/snapshot.ts), read at this time (ms); Home shows them with their
   *  time and an updating mark. Only Home is ever given such figures, and never the safety state (risk, red, meters). */
  asOf?: { at: number; book?: Book | null; series?: SeriesPoint[] | null } | null;
  /** Set when the overview failed and has no data to show; pages show an error with a retry instead of a skeleton. */
  overviewError?: unknown; retryOverview?: () => void;
}
/** The Safety tab's dot: red while a halt or breach is in force, amber while the engine is offline in market hours
 *  (asleep at night is no dot). */
export type EngineDot = "breach" | "offline" | null;

/** "14:05" on this device's clock, for "the figures are from 14:05". */
export const hm = atClock;

// `managing` is the heartbeat's word for "outside the retired intraday entry window" (engine/core.py _may_enter): it
// says nothing about the rule that runs, so it reads as "Running" too (third audit, W-3). What blocks buys is the
// trading-state line's to say (lib/tradingstate.ts, from trading_state and entry_block).
const STATE_TEXT: Record<string, string> = {
  trading: "Running", managing: "Running", market_closed: "Market closed", idle: "Idle",
  starting: "Starting", error: "Error, retrying", preparing: "Loading price history",
  sending: "Sending orders", flattening: "Selling",
};

/** M-2 (#1279): this page's own link: the device is offline, or the last read of the database failed.
 *  `answered`: it failed with an answer, an error of any code. `off`: kaibo's health still answers and saw no fresh
 *  check-in: it is off, not unknown. `since`: the time of the last good answer (ms), or null. */
export interface PageLink { offline: boolean; dbDown: boolean; answered?: boolean; off?: boolean; since: number | null }
export interface EngineChip { dot: string; text: string; sub: string; live: boolean;
  /** M-2: the page lost its connection; the engine's state is unknown, not "off" */
  lost?: boolean;
  /** Not live, outside market hours (lib/engineclock.ts): nothing would trade, so a calm, neutral state. Not on purpose. */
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
    const since = link.since !== null ? ` since ${hm(link.since)}` : "";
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
      return { dot: "var(--text-3)", text: "Not running", sub: "market closed",
        live: false, asleep: true, note: c.text };
    const fresh = freshness(Date.parse(beat.ts), EVERY.heartbeat, now.getTime());
    const host = hostOf(beat.detail) ?? undefined;
    return { dot: "var(--stale)", text: "Not running", sub: fresh.text ?? "", live: false, asleep: false,
      note: host ? `${c.text} · ${lastSeenText(host)}` : c.text, fresh, host };
  }
  return { dot: state === "error" ? "var(--warn)" : "var(--live)", text: STATE_TEXT[state] ?? state,
    sub: beat.detail?.host ?? "", live: true, asleep: false, note: "" };
}

/** Paper runs: the pot marked to market (lib/book.ts potNow): the multi-day book's close_equity (kb_book) with the
 *  intraday sleeve's change today; before the first ledger close, the worse of broker and shadow equity in today's
 *  intraday ledger row, else closed P&L. Stakeholder, 18 Nov 2026: never the sum of closed trades while stocks are held. */
export function livePot(run: Run, o: Overview | undefined, book?: Book | null, series?: SeriesPoint[] | null) {
  return potNow(run, o, book, series);
}

/** What the page knows of kaibo itself: enough for the engine's chip, the trading state and the halts. */
export type Known = Pick<Overview, "heartbeat" | "pending_commands" | "halts_today">;
/** The same from kaibo's health answer alone, for when the overview could not be read (audit 8, W11-7): the header and Safety
 *  both build their state on it, so that one never says "State unknown" while the other says "Running". */
export function fromHealth(h: Health, run: Pick<Run, "id">): Known {
  const list = <T,>(x: T[] | undefined) => (Array.isArray(x) ? x : []), today = etToday();
  return { heartbeat: list(h.heartbeat), pending_commands: list(h.pending_commands) as Overview["pending_commands"],
    halts_today: list(h.halts).filter((x) => x.session === today && (x.run_id == null || x.run_id === run.id)) };
}
/** `o` with what only the health answer lists: a sale or a halt that either of them names is there. Nothing is taken away, since
 *  a command that is gone from the newer list may have changed the run, which `o` does not know yet. */
export function withHealth<T extends Known>(o: T, h: Health, run: Pick<Run, "id">): T {
  const told = fromHealth(h, run), at = (x: { kind: string; ts: string }) => `${x.kind} ${Date.parse(x.ts)}`;
  const both = <X extends { kind: string; ts: string }>(a: X[] | undefined, b: X[]) => { const mine = Array.isArray(a) ? a : [], has = new Set(mine.map(at)), more = b.filter((x) => !has.has(at(x))); return more.length ? [...mine, ...more] : mine; };
  return { ...o, pending_commands: both(o.pending_commands, told.pending_commands), halts_today: both(o.halts_today, told.halts_today ?? []) };
}
/** The overview the pages get. While reading it fails, the health answer may bring a newer check-in (lib/engineseen.ts), and a
 *  sale, a pause or a halt that came after it. An older health answer adds nothing: its commands may be done. */
export function toldBoth(o: Overview | undefined, failed: boolean, readAt: number, h: Health | undefined, healthAt: number): Overview | undefined {
  if (!o || !failed || !h) return o;
  const beats = { ...o, heartbeat: newestBeats(o.heartbeat, h.heartbeat) };
  return healthAt >= readAt ? withHealth(beats, h, o.run) : beats;
}
/** What this page's own connection is worth. Without an overview the health answer stands in: only when that fails too is
 *  nothing new read. */
export function pageLink(x: { online: boolean; failed: boolean; error: unknown; since: number; read: boolean; health: { data?: Health; isError: boolean; error: unknown; dataUpdatedAt: number } }): PageLink {
  const h = x.health, dbDown = x.failed && (x.read || h.isError), error = x.read ? x.error : h.error;
  return { offline: !x.online, dbDown, answered: dbDown && !dbUnreachable(error), off: dbDown && seenOff(h.data, serverNow()), since: (x.read ? x.since : h.dataUpdatedAt) || null };
}

/** Everything the frame shows about `run`. `o`: the live overview (undefined while only stored figures are on screen).
 *  `failed`: the overview's last read failed. `heard`: what the health answer tells while there is no overview (fromHealth). */
export function shellFacts({ run, o, heard, book, events, link, stored, failed }: { heard?: Known; run: Run; o: Overview | undefined; book: Book | null | undefined;
  events?: HealthEvent[]; link: PageLink; stored: boolean; failed: boolean }) {
  book = heldBook(book, o?.ledger);
  // #1326: no answer because the request failed is not "checking" either: the engine's state is unknown here
  const known = o ?? heard;
  const chip: EngineChip = !known && failed && !link.offline
    ? { dot: "var(--stale)", text: "State unknown", sub: "the dashboard got no answer", live: false, asleep: true, note: "" }
    : engineChip(known as Overview | undefined, run, events, serverNow(), link);
  const last = o?.daily.at(-1);
  const c = o ? curve(run.amount_usd, o.daily) : [];
  const live = run.kind === "paper" ? livePot(run, o, book) : null;
  const nowPot = live?.pot ?? c.at(-1)?.pot ?? run.amount_usd;
  // R4-APP-7: the pot can be a marked close, the rest is the realised line: a pot over them is itself the peak
  const peak = Math.max(run.amount_usd, run.peak_equity ?? 0, nowPot, ...c.map((p) => p.pot));
  const dd = ((peak - nowPot) / peak) * 100;
  const dayPct = live ? (live.today ? live.dayPct ?? 0 : 0) : last ? (last.pnl / (nowPot - last.pnl)) * 100 : 0;
  const active = !stored && run.kind === "paper" && ["scheduled", "running", "paused"].includes(run.status);
  // W4-04 (#1187): a halt the restarted engine no longer holds is not "in force" on the strip or the phone bar either
  const engineBeat = known?.heartbeat.find((h) => h.process === "engine") ?? null;
  const oRisk = known && { ...known, halts_today: (known.halts_today ?? []).filter((h) => !haltCleared(h, events) && !endedByRestart(h, events, engineBeat) && (h.kind !== "three_stops" || pausedByStops(run, [h], events) !== false)) };
  const md = multiDayFrom(engineDetail(known?.heartbeat));
  // W4-02 (#1185): the multi-day book is measured by the engine's book line (as Positions shows it), not by the
  // realised-only curve against the retired day profile's limits
  // S7-10 (#1650): without the engine's book line the meter measures against the same end line as the chart, Results
  // and Rule (lib/endline), never the retired day rules' run drawdown
  const limits = meterLimits(o, run, dd);
  const risk = active ? riskStatus(run, oRisk as Overview | undefined, dayPct, dd, serverNow(), limits, events) : { severity: "ok" as const, items: [] as string[], red: [] as string[] };
  const kinds = exitKinds(md);
  const checks = book?.session ? bookChecks(book, kinds) : null;
  // W-2: every sentence about stop orders is built from the book's own stop state, never written as a fixed fact
  const stops = stopFacts(run.kind === "paper" ? book : null, kinds, (md?.rules ?? []).filter((r) => !r.retired).map((r) => r.rule),
    runEnd(known, run)?.pct ?? null, md?.raw);
  const rec = checks?.reconciled, close: Close | null = !stored && rec ? { rec, stands: !rec.ok && !bookOneStock(rec, engineBeat?.detail) && !booksCleared(rec, engineBeat, events, serverNow(), run.id) } : null;
  const red = stored ? [] : [...risk.red, ...(run.kind === "paper" ? runEndedRed(run) : []),
    ...(checks?.missing.length ? [`${checks.missing.length} stock${checks.missing.length === 1 ? " has" : "s have"} no safety stop (${checks.missing.join(", ")})`] : []),
    ...(close?.stands ? [`${NAME}'s books and the broker disagree`] : []),
    ...(chip.journal ? [chip.note] : [])];
  const dot: EngineDot = risk.severity === "breach" ? "breach" : active && !chip.live && !chip.asleep && !chip.lost ? "offline" : null;
  return { known, chip, dd, dayPct, limits, risk, md, stops, red, close, dot, engineBeat };
}
