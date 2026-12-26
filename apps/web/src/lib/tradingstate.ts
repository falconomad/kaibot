// One trading-state line (docs/design/ui_after_engine_v3.md, N1 and N2): Buying / Holding / Selling only / Stopped /
// Not running, with the reason in plain words. Pure: unit-tested in tradingstate.test.ts.
//
// Only data the dashboard already gets: the engine's heartbeat row from kb_overview (`state`, `lease`, `halted`,
// `account_clean`, `reconcile`, `multi_day`, and the engine's own `trading_state`, `entry_block` and
// `entry_block_why`, #446), today's halt rows, the unapplied commands, the run's status and, when a page has them,
// kb_health's events (`engine_error` with "JournalCorrupt: ...", `engine_start`, `halt_cleared`, `clock_skew`).
// Where a reason cannot be read from these, the line says "reason not reported" instead of guessing.
//
// Third audit, W-3 (28 Nov 2026): the line said "Buying — nothing blocks new buys" from the heartbeat's `state` alone.
// `state: trading` only means "inside the retired intraday entry window" (engine/core.py _may_enter): it does not know
// the daily-data checks, the market filter or unread positions, which the engine reports as `trading_state` and
// `entry_block`. So `state` no longer decides Buying or Holding:
// - "nothing blocks new buys" is said only when the engine says so (`trading_state: active`, `entry_block: null`);
// - a block the engine names is shown in plain words, never as its code (lib/entryblock.ts), whatever `state` says;
// - "Buying" is shown while a multi-day rule's orders are due and today's send window is open (15:50-15:57 ET), not
//   all day: the rule that runs sends orders only then.
//
// Rules, first match wins:
//  0. this device is offline (#886) -> Offline, amber: nothing on screen updates, so no engine state is claimed
//  1. journal damaged: the latest `engine_error` says JournalCorrupt and no `engine_start` came after it (and no
//     fresh live heartbeat after it) -> Stopped, red, "needs you at the Mac", in or out of market hours
//  2. the run ended -> Stopped (by you / the run's end reason)
//  2b. a heartbeat stamped more than 30 s ahead of the database's clock (#886, W-12) -> State unknown, amber
//  3. no engine heartbeat, a stale one, or `state: stopped` -> Not running: in market hours amber with "reason not
//     reported"; before the open, once the Mac's wake time is 10 minutes past with no heartbeat since, amber
//     "expected since 13:45, not seen yet" (#886, W-11); otherwise calm, and it says that it must run before the next open.
//     Ages are on the database's clock (lib/serverclock.ts), so a device clock set wrong changes nothing.
//  3b. the engine itself says `trading_state: halted` -> Stopped, red: it may send no order at all, not even a sale
//  4. lease `degraded` -> Selling only, database unreachable at start; lease `unverified` / `lost` / missing on a
//     live engine -> Selling only, lease not verified
//  5. a halt today that is not cleared (or `halted`) -> Selling only, the halt in words (a `three_stops` halt on a
//     paused run is rule 9's own reason, not this one; a row that holds nothing, R15-APP-2, is none)
//  6. `account_clean: false` -> Selling only, account holds positions or orders kaibo didn't place
//  7. `reconcile.ok: false` -> Selling only, books and broker disagree
//     6 and 7 only where something wrong was found. When the account just could not be read (R15-APP-1), 8b says so in
//     amber, with nothing for the owner to do: kaibo reads it again by itself
//  8. the latest `clock_skew` event is not `ok` -> Selling only, clocks disagree
//  9. run paused -> Selling only: paused by you, or by kaibo after three daily stops (a `three_stops` halt today);
//     Not known yet, amber, while a resume may have ended the pause (#2119, lib/commandstate.ts rule g)
// 10. a pending "Flatten and stop" / new run -> Selling only, selling the book
// Rules 5-8 (red, and the amber clock skew) come before the calm reasons 9-10: a pause or a pending flatten must
// never hide a halt or a broker problem behind a calm line (#607 QA; false reassurance, ui_after_engine_v3 section 4).
// 10b. `state: flattening` -> Selling only: everything, or (the daily stop, the end of the day) only what the retired day rules hold
// 11. the multi-day book ended, or every rule is retired -> Selling only, the book reached its end
// 12. the engine names a block (`entry_block`), or says `reducing_only` -> its plain words (lib/entryblock.ts):
//     Holding for the market filter (carried buys wait, nothing else is blocked) and for an engine without a run;
//     Selling only for every other block, an unknown one included
// 13. `error` -> Holding, amber, an error the engine is retrying; `starting` / `preparing` -> Holding, starting up;
//     `idle` -> Holding, no run trading; `market_closed` -> Holding, market closed; a state that is neither
//     `trading` nor `managing` -> Holding, state not reported
// 14. in a session (`trading` or `managing`), and only when the engine reports `active` with `entry_block: null`:
//     a rule's orders due in today's send window -> Buying, orders are going out now; a rule's note says the market
//     filter is off -> Holding, market filter off; otherwise Holding, nothing blocks new buys (calm, as every Holding:
//     ui_after_engine_v3 N1, "outside the window, nothing blocks: calm"). An engine without the multi-day block keeps
//     `state`'s meaning (its entry window is the truth there): `trading` -> Buying.
//     Not reported (no `trading_state`, or no `entry_block` key) -> Holding, amber, the engine did not report it
// Last: any calm state while the daily prices are late or held -> Heads up, amber (W9-2).
import type { Halt, Overview, Run } from "./api";
import { engineClock } from "./engineclock";
import { AHEAD_S, serverNow } from "./serverclock";
import { CLOSE_MIN, HOLIDAYS, OPEN_MIN, closeMin, isTradingDay, sendFromMin, sendUntilMin } from "./nyse";
import { blockDetail, blockWords, engineBlock } from "./entryblock";
import { accountUnread, booksUnread } from "./accountread";
import { atClock } from "./fmt";
import { dataLate, decisionAhead } from "./nextaction";
import { DB_ERROR } from "./ownernotes";
import { haltText } from "./derive";
import { MAYBE_PAUSED } from "./pausewords";
import { endedByRestart } from "./haltend";
import { holdsNothing } from "./experiment";
import { NAME } from "../brand/brand";
import { type HealthEvent, JOURNAL_REASON, journalDamaged } from "./journalstop";

export { JOURNAL_REASON, journalDamaged };

export type TradingKind = "buying" | "running" | "holding" | "selling_only" | "stopped" | "not_running" | "heads_up" | "offline" | "unknown" | "unsure";
export type TradingTone = "ok" | "calm" | "warn" | "red";

export interface TradingState {
  kind: TradingKind;
  /** "Buying", "Holding", "Selling only", "Stopped", "Not running" */
  label: string;
  /** the reason in plain words; "reason not reported" when the data does not say */
  reason: string;
  tone: TradingTone;
  /** the owner has to act (red states, an engine down in market hours) */
  needsYou: boolean;
  /** rule 1: the stop that needs the owner at the Mac */
  journal?: boolean;
  /** rule 5: the halt in force, so a page can open its reason with a tap (components/HaltChip, #724) */
  halt?: Halt;
  /** rule 12: a sentence or two more about the block, for the chip's tooltip and the Engine page */
  detail?: string;
  /** "Heads up": what waits */
  waits?: string;
}

export const LABEL: Record<TradingKind, string> = {
  buying: "Buying", running: "Running", holding: "Holding", selling_only: "Selling only", stopped: "Stopped", not_running: "Not running",
  heads_up: "Heads up", offline: "Offline", unknown: "State unknown", unsure: "Not known yet",
};
export const UNKNOWN = "reason not reported";
const SENDING = "orders are going out now";
export const NOTHING_BLOCKS = "nothing blocks new buys";
/** The heartbeat has no `trading_state`, or no `entry_block` key: the engine could not read it (engine/core.py
 *  trading_detail leaves an unreadable part out). Never read as "nothing blocks". */
export const NOT_REPORTED = "the engine did not report whether buys are blocked";

const FRESH_S = 90; // the engine chip's limit (Shell.engineChip, startstate.ENGINE_FRESH_S)
const t = (iso: unknown) => (typeof iso === "string" ? Date.parse(iso) : NaN);
const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : null);
/** A later `halt_cleared` of the halt's kind ended it (lib/healthwords.clearedAt says the same of a row there). */
export const haltCleared = (h: Halt, events: HealthEvent[] | null | undefined) =>
  (events ?? []).some((e) => e.type === "halt_cleared" && obj(e.payload)?.kind === h.kind && t(e.ts) > t(h.ts));
const make = (kind: TradingKind, reason: string, tone: TradingTone, needsYou = false): TradingState =>
  ({ kind, label: LABEL[kind], reason, tone, needsYou });

/** W9-2 (audit 8): the daily prices are late or held for the owner's check. Selling and buying go on, so it is no block;
 *  but the next decision will not come, so a calm state is an amber "Heads up" and never "nothing blocks new buys". */
export function tradingState(...a: Parameters<typeof stateNow>): TradingState {
  const s = stateNow(...a), [run, o, events] = a;
  if (run.status !== "running" || (s.tone !== "ok" && s.tone !== "calm") || !["buying", "running", "holding", "not_running"].includes(s.kind)) return s;
  const md = obj((o?.heartbeat.find((h) => h.process === "engine")?.detail as Record<string, unknown> | null | undefined)?.multi_day);
  if (!md || md.book === "ended" || !Object.values(obj(md.rules) ?? {}).some((r) => obj(r)?.retired !== true)) return s;
  const late = dataLate(md, s.kind === "not_running" ? events : null)[0];
  if (!late) return s;
  const waits = !decisionAhead(md, a[3] ?? serverNow()) ? `the next decision waits for ${late.held ? "your check of " : ""}the daily prices` : late.held ? "the daily prices wait for your check" : "the daily prices are late";
  return { ...make("heads_up", s.reason === NOTHING_BLOCKS || s.reason === "market closed" ? waits : `${s.kind === "not_running" ? "not running · " : ""}${s.reason}; ${waits}`, "warn"), waits };
}

/** R5-APP-2: a long reason for one line: whole sentences or parts of one, never cut in the middle. */
const cut = (s: string) => (s.length > 80 ? /^.{0,79}(?=[;.,] )/.exec(s)?.[0] ?? `${s.slice(0, 79)}…` : s);

/** `now`: the server's clock (lib/serverclock.ts, W-12), never the device's alone. `online`: the device has a
 *  connection (navigator.onLine); without one every figure on screen is the last answer, so the line says so first. */
function stateNow(run: Run, o: Pick<Overview, "heartbeat" | "pending_commands" | "halts_today"> | undefined,
  events?: HealthEvent[], now = serverNow(), online = true, dbDownSince: number | null = null, answered = false): TradingState {
  const beat = o?.heartbeat.find((h) => h.process === "engine") ?? null;
  const d = (beat?.detail ?? {}) as Record<string, unknown>;
  // rule 0 (W-12, #886): this device is offline. Nothing on screen updates, so no state of the engine is claimed.
  if (!online) {
    const seen = t(beat?.ts), mins = Number.isFinite(seen) ? Math.max(0, Math.round((now - seen) / 60_000)) : null;
    return make("offline", `this device has no connection${mins === null ? "" : ` · engine last heard from ${mins < 1 ? "under a minute" : `${mins} min`} ago`}`, "warn");
  }
  // rule 0b (M-2, #1279): the database did not answer this page. A heartbeat held past its limit is the page's last
  // answer ageing, not the engine stopping: say the connection is lost and since when, never "off" or "needs you".
  // `answered` (W9-5): it answered with an error, of any code; as little is known then.
  // `dbDownSince`: the last good answer (ms; NaN when unknown), null while the database answers.
  if (dbDownSince !== null && (!beat || !((now - t(beat.ts)) / 1000 <= FRESH_S))) {
    const at = Number.isFinite(dbDownSince) ? ` since ${atClock(dbDownSince)}` : "";
    if (answered) return make("unknown", `${DB_ERROR}${at} · whether the engine runs is not known here`, "warn");
    return make("offline", `connection lost: no answer from ${NAME}'s database${at} · the engine's state is unknown here, not off`, "warn");
  }
  if (journalDamaged(events, beat)) return { ...make("stopped", JOURNAL_REASON, "red", true), journal: true };

  if (!["scheduled", "running", "paused"].includes(run.status)) {
    const why = run.end_reason?.trim();
    return make("stopped", !why ? "the run has ended" : /by user/i.test(why) ? "stopped by you" : cut(why), "calm");
  }

  const age = (now - t(beat?.ts)) / 1000;
  // W-12: a heartbeat stamped ahead of the database's clock: its age cannot say whether the engine is alive
  if (beat && Number.isFinite(age) && age < -AHEAD_S && d.state !== "stopped")
    return make("unknown", `the engine's clock is ${Math.round(-age / 60) || 1} min ahead of the database's`, "warn", true);
  if (!beat || !Number.isFinite(age) || age > FRESH_S || d.state === "stopped") {
    const c = engineClock(new Date(now), beat);
    if (c.kind === "offline") return make("not_running", beat ? `${UNKNOWN} · market open` : "never connected · market open", "warn", true);
    // W-11 (#886): the Mac's wake time has passed before the open without a heartbeat
    if (c.kind === "late") return make("not_running", `expected since ${c.wake}, not seen yet`, "warn", true);
    return make("not_running", "market closed · must run before the next open", "calm");
  }

  // rule 3b: the engine's own word that no order may leave (today: its lease was taken; engine/state.py LEASE_LOST)
  const eb = engineBlock(d);
  if (eb.state === "halted") return make("stopped", "the engine may send no order, not even a sale", "red", true);

  const lease = d.lease;
  if (lease === "degraded") return make("selling_only", "database unreachable at start", "warn", true);
  if (lease === "unverified" || lease === "lost" || lease === "none") return make("selling_only", "engine lease not verified", "warn", true);

  const halts = (o?.halts_today ?? []).filter((h: Halt) => h.run_id == null || h.run_id === run.id);
  const paused = run.status === "paused";
  // Red first (rules 5-8), then the calm reasons: a calm line must never hide a red one.
  // a `halt_cleared` of the halt's kind after it ends it (lib/healthwords.clearedAt; not imported: it pulls in
  // lib/explain, which is not in the first load); a watchdog halt ends with a newer heartbeat (derive.haltResolved).
  // A `three_stops` halt is what paused the run: on a paused run rule 9 says it ("paused after three daily stops").
  // W4-04 (#1187): or the engine restarted after it and reports itself active with nothing blocking
  const open = halts.filter((h) => !holdsNothing(h.kind) && !haltCleared(h, events) && !endedByRestart(h, events, beat) && !(h.kind === "watchdog" && t(beat.ts) > t(h.ts)) && !(paused && h.kind === "three_stops"));
  if (open.length) return { ...make("selling_only", `halt: ${cut(haltText(open[0]))}`, "red", open[0].kind !== "daily_stop"), halt: open[0] };
  if (d.halted === true && !(paused && halts.some((h) => h.kind === "three_stops")))
    return make("selling_only", "halt: daily stop reached", "red");
  const unread = accountUnread(d, events);
  if (d.account_clean === false && !unread) return make("selling_only", `account holds positions or orders ${NAME} didn't place`, "red", true);
  if (obj(d.reconcile)?.ok === false && !booksUnread(d)) return make("selling_only", "books and broker disagree", "red", true);
  const skew = [...(events ?? [])].filter((e) => e.type === "clock_skew").sort((a, b) => t(b.ts) - t(a.ts))[0];
  if (skew && obj(skew.payload)?.state !== "ok") return make("selling_only", "the engine's clock and the broker's disagree", "warn", true);
  // rule 8b: said as the engine's own block says it
  const held = unread ? "account_unread" : booksUnread(d) ? "reconcile_difference" : null;
  if (held) {
    const b = engineBlock({ ...d, entry_block: held });
    return { ...make("selling_only", blockWords(b)!, "warn"), detail: blockDetail(b)! };
  }

  if (paused && run.unsure) return make("unsure", MAYBE_PAUSED, "warn");
  if (paused)
    return halts.some((h) => h.kind === "three_stops") ? make("selling_only", "paused after three daily stops · resume when ready", "warn", true)
      : make("selling_only", "paused by you", "calm");
  if (run.status === "scheduled") return make("holding", "the run starts at the next session", "calm");

  const cmd = o?.pending_commands.find((c) => c.kind === "flatten_and_stop" || c.kind === "new_run");
  if (cmd) return make("selling_only", cmd.kind === "new_run" ? "selling the old run for the new one" : "selling everything, as you asked", "calm");

  const state = d.state;
  if (lease === undefined && (state === "trading" || state === "managing"))
    return make("holding", `lease not reported · ${UNKNOWN}`, "warn");

  // rule 10b (R15-APP-5): the engine's own words while its orders go out (engine/core.py; every beat of those minutes)
  if (state === "flattening") return make("selling_only", d.reason === "manual" || d.reason === "run_drawdown" ? "selling everything" : "selling the day-trade shares", "calm");

  // rule 11: the book's end (the heartbeat's multi_day block): nothing new is bought in this run
  const md = obj(d.multi_day);
  const rules = Object.values(obj(md?.rules) ?? {}).map((r) => obj(r) ?? {});
  if (md?.book === "ended") return make("selling_only", "the book reached its end · no new buys in this run", "warn");
  if (rules.length && rules.every((r) => r.retired === true)) return make("selling_only", "the rule is retired · no new buys until you switch it back on", "warn");

  // rule 12: the engine's own block, in plain words, whatever `state` says
  const words = blockWords(eb);
  if (eb.code !== null && words) {
    const more = blockDetail(eb);
    const out = eb.code === "market_filter_off" ? make("holding", words, "calm")
      : eb.code === "no_run" || eb.code === "run_not_running" ? make("holding", words, "calm")
      : eb.code === "paused" || eb.code === "command_selling" || eb.code === "rule_pause" ? make("selling_only", words, "calm")
      : eb.code === "account_restricted" ? make("holding", words, "warn", true) // Alpaca may refuse sales too: never "Selling only"
      : RED_BLOCKS.includes(eb.code) ? make("selling_only", words, "red", eb.code !== "daily_stop")
      : make("selling_only", words, "warn", !["positions_unread", "unknown", "session_start_incomplete"].includes(eb.code));
    return more ? { ...out, detail: more } : out;
  }

  if (state === "error") return make("holding", "an engine error, retrying", "warn");
  if (state === "starting" || state === "preparing") return make("holding", "starting up", "calm");
  if (state === "idle") return make("holding", "no run trading", "calm");
  // S7-11 (#1651): the normal states read "Running" ("Holding" read as "on hold" next to "All good. kaibo is running.");
  // "Holding" stays for a run that holds and may not buy (a market filter, an unreported reason, a run not trading yet).
  if (state === "market_closed") return make("running", "market closed", "calm");
  if (state === "sending" && eb.state === "active" && eb.reported) return make("buying", SENDING, "ok");
  if (state !== "trading" && state !== "managing" && state !== "sending") return make("holding", "state not reported", "warn");

  // rule 14: in a session. "Nothing blocks" is the engine's to say, never this page's guess.
  if (eb.state !== "active" || !eb.reported) return make("holding", NOT_REPORTED, "warn");
  if (!md) return state === "trading" ? make("buying", NOTHING_BLOCKS, "ok") : make("holding", UNKNOWN, "calm");
  if (sendingNow(rules, now)) return make("buying", SENDING, "ok");
  if (marketFilterOff(d.multi_day)) return make("holding", "market filter off", "calm");
  return make("running", NOTHING_BLOCKS, "calm");
}

/** Blocks that are a problem for the owner to look at, not a state the owner chose. */
const RED_BLOCKS: readonly string[] = ["account_not_clean", "reconcile_difference", "halted", "daily_stop"];

/** A rule's orders are due and today's send window is open (engine/live_daily.py SEND_FROM / SEND_UNTIL: the close
 *  minus 10 to minus 3 minutes, 15:50-15:57 ET, 12:50-12:57 on an early close). `standing.state` "due" with a fill
 *  session of today or earlier (a late one goes out in today's window too, lib/nextaction.ts). */
function sendingNow(rules: Record<string, unknown>[], now: number): boolean {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-CA", { timeZone: "America/New_York", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(new Date(now)).map((x) => [x.type, x.value]));
  const today = `${p.year}-${p.month}-${p.day}`, min = Number(p.hour) * 60 + Number(p.minute);
  if (!isTradingDay(today) || min < sendFromMin(today) || min >= sendUntilMin(today)) return false;
  return rules.some((r) => {
    const st = obj(r.standing);
    return r.retired !== true && st?.state === "due" && typeof st.fill_session === "string" && st.fill_session <= today;
  });
}

/** A rule's note in the heartbeat's `multi_day` block says the market filter is off (the carry-over writes it). */
function marketFilterOff(md: unknown): boolean {
  const rules = obj(obj(md)?.rules);
  return !!rules && Object.values(rules).some((r) => {
    const x = obj(r);
    return [x?.note, x?.waiting].some((s) => typeof s === "string" && /market filter (is )?off/i.test(s));
  });
}

/** "Selling only — paused by you" */
export const tradingLine = (s: TradingState) => `${s.label} — ${s.reason}`;

/** The market's session, for the phone top bar's compact line (stakeholder, 27 Nov 2026: "Holding · Closed", never
 *  "Holding — market clo…"). NYSE hours in New York: pre-market 04:00-09:30, open 09:30-16:00, after hours to 20:00;
 *  on an early close (lib/nyse.ts) the session ends at 13:00 and after hours at 17:00. A full-day holiday is "Holiday",
 *  a weekend or the night "Closed". A heartbeat that says the market is closed with its next open still ahead wins over
 *  the table (a closure the table does not know). */
export type MarketSession = "pre_market" | "open" | "early_close" | "after_hours" | "closed" | "holiday";
/** The market's state alone, where the run's own state is said elsewhere (Safety's card, the red notice). */
export const marketWords = (m: MarketSession) => (m === "open" ? "Market open" : MARKET_SHORT[m].replace(/^./, (c) => c.toUpperCase()));
export const MARKET_SHORT: Record<MarketSession, string> = {
  pre_market: "Pre-market", open: "Open", early_close: "Early close", after_hours: "After hours", closed: "market closed", holiday: "Holiday",
};
/** #1336 a (content_guide.md section 6): "closed" always says what is closed: "Holding · market closed", never
 *  "Holding · Closed" (it read as "holding is closed"). */
/** The smallest phones (380 px and under, app.css): the session in one short word; none for "closed" (#1336 a: "market
 *  closed" does not fit beside the logo at 360 px, and a bare "Closed" read as "holding is closed"). */
export const MARKET_TINY: Record<MarketSession, string> = {
  pre_market: "Pre", open: "Open", early_close: "Early", after_hours: "After", closed: "", holiday: "Holiday",
};
/** Phones 420 px and under (app.css): the state in at most two short words, so the line fits beside the logo. */
export const LABEL_TINY: Record<TradingKind, string> = {
  buying: "Buying", running: "Running", holding: "Holding", selling_only: "Sell only", stopped: "Stopped", not_running: "Off",
  heads_up: "Heads up", offline: "Offline", unknown: "Unknown", unsure: "Not known",
};
const PRE_MIN = 4 * 60;
const AFTER_MIN = 4 * 60; // after hours run four hours past the close (20:00, or 17:00 on an early close)

export function marketSession(now: number, beat?: { detail?: Record<string, unknown> | null } | null): MarketSession {
  const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", weekday: "short", year: "numeric",
    month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(new Date(now)).map((x) => [x.type, x.value]));
  const date = `${p.year}-${p.month}-${p.day}`;
  const min = Number(p.hour) * 60 + Number(p.minute);
  if (p.weekday === "Sat" || p.weekday === "Sun") return "closed";
  if (HOLIDAYS.has(date)) return "holiday";
  const close = closeMin(date);
  const next = typeof beat?.detail?.next_open === "string" ? Date.parse(beat.detail.next_open) : NaN;
  const toldClosed = beat?.detail?.state === "market_closed" && Number.isFinite(next) && next > now;
  if (min >= OPEN_MIN && min < close) return toldClosed ? "closed" : close < CLOSE_MIN ? "early_close" : "open";
  if (min >= PRE_MIN && min < OPEN_MIN) return "pre_market";
  if (min >= close && min < close + AFTER_MIN) return "after_hours";
  return "closed";
}

/** The compact line for phones: the state and the market's session ("Holding · market closed"); `tiny` for 420 px and under
 *  (the state's short word, "Sell only · After hours") and `tinier` for 380 px and under ("Sell only · After"). The full
 *  line stays the chip's accessible name and title. */
export function shortLine(s: TradingState, m: MarketSession, size: "phone" | "tiny" | "tinier" = "phone"): string {
  const label = size === "phone" ? s.label : LABEL_TINY[s.kind];
  const word = (size === "tinier" ? MARKET_TINY : MARKET_SHORT)[m];
  return word ? `${label} · ${word}` : label;
}
