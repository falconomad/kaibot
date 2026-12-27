// Safety's status card and its list of checks as data (the owner's page of 22 Dec 2026; cleanup.md 2 and 3), for the web's
// pages/Safety.tsx and the phone app's. Nothing missing or old is ever green: a row is green only on a fresh answer that
// says so, and "kaibo still sells" stands only while kaibo runs and may send an order. Pure: safetycards.test.ts.
import { NAME } from "../brand/brand";
import type { Run } from "./api";
import type { StateTone } from "./cardicons";
import { DEADMAN_RUN_MAX_AGE_S, type DeadmanCheck, type DeadmanState } from "./deadman";
import { ageS } from "./derive";
import { multiDayFrom, noneActive } from "./experiment";
import { engineBlock } from "./entryblock";
import { dateWord } from "./fmt";
import { noDecision, nextDecisionShort } from "./nextdecision";
import { DB_ERROR } from "./ownernotes";
import { PAUSED_OR_ON } from "./pausewords";
import { type ReconState, oneStock, oneStockDecide, reconLine, unreadBroker } from "./reconcile";
import { FRESH_S, busyBeat } from "./safetychecks";
import { type SafetyCheck, ageText } from "./safetyview";
import type { TradingState } from "./tradingstate";

type Beat = { ts: string; detail?: Record<string, unknown> | null } | undefined;
export type HeroTone = "green" | "amber" | "red" | "grey";
export interface Hero { tone: HeroTone; icon: "shieldTick" | "safety" | "pause" | "warn"; title: string; line: string;
  /** kaibo runs and may send orders: only then may the page say that it still sells */ sells: boolean }
interface Chip { live: boolean; asleep: boolean; journal?: boolean; checking?: boolean; sub: string }
export interface Link { offline: boolean; dbDown: boolean; /** it failed with an error answer, not at the connection */ answered?: boolean; /** another read still answers and found it off */ off?: boolean }

/** A sentence's first letter; the app's name stays as it is written. */
const cap = (s: string) => (s.startsWith(NAME) ? s : s.replace(/^./, (c) => c.toUpperCase())), end = (s: string) => s.replace(/[.\s]+$/, "");
const SELLS = `${NAME} still sells.`;

/** Nothing new can be read, so an answer's age says nothing about kaibo. */
export const cutOff = (link: Link | null | undefined): boolean => !!link && (link.offline || (link.dbDown && !link.off));
/** The page cannot know what kaibo does now: no connection, and the last check-in it holds is no longer fresh, by the header's
 *  own limit (Shell engineChip), so that the two never differ. */
export function lostSight(link: Link | null | undefined, beat: Beat): boolean {
  return cutOff(link) && (!beat || ageS(beat.ts) > FRESH_S.engine);
}

/** The status card's word and sentence; the first case that holds wins. "Not running" stands before a halt: a halt says
 *  "still sells", which is false while kaibo is off. */
export function heroView(o: { /** a resume may have ended the pause (lib/commandstate.ts, rule g) */ unsure?: boolean; run: Pick<Run, "kind" | "status">; chip: Chip; ts: TradingState | null; beat: Beat; lost: boolean; /** the database answered with an error */ answered?: boolean; red: string[]; warn: string[] }): Hero {
  const { run, chip, ts } = o, block = engineBlock(o.beat?.detail), sells = !o.lost && chip.live && block.state !== "halted" && block.code !== "account_restricted";
  const say = (tone: HeroTone, title: string, line = "", icon?: Hero["icon"]): Hero => ({ tone, title, line, sells, icon: icon ?? (tone === "green" ? "shieldTick" : tone === "grey" ? "safety" : "warn") });
  if (run.kind === "replay") return say("grey", "Replay", "This is past data; nothing here sends orders.");
  if (!["scheduled", "running", "paused"].includes(run.status)) return say("grey", "Run ended", `${NAME} sends no orders for it. Start a new paper run in Settings › Runs and profiles.`);
  if (o.lost) return say("grey", "Not known", o.answered ? `${DB_ERROR}. ${NAME} runs on its own.` : `Connection lost. ${NAME} does not depend on this device.`);
  if (chip.journal) return say("red", "Stopped", "Its journal is damaged. Needs you at the Mac.");
  if (chip.checking) return say("grey", "Checking");
  if (ts?.kind === "unknown") return say("amber", "Not known", `${cap(end(ts.reason))}.`);
  if (!chip.live && !chip.asleep) return say("amber", "Not running", "It cannot send orders until it is back.");
  const still = sells ? ` ${SELLS}` : "", off = `${NAME} is not running. The market is closed; it must run before the next open.`;
  if (chip.live && block.state === "halted") return say("red", "Halted", `${NAME} may send no order, not even a sale.`);
  if (chip.live && ts?.tone === "red") { const why = cap(end(ts.reason.replace(/^halt: /, ""))); return say("red", "Halted", `${why}${why.includes(":") ? ". No" : ": no"} new buys.${still}`); }
  if (o.red.length) return say("red", "Halted", `${end(o.red[0])}${o.red.length > 1 ? ` (and ${o.red.length - 1} more)` : ""}.`);
  if (run.status === "paused" && o.unsure) return say("amber", "Not known yet", `${PAUSED_OR_ON}.${chip.live ? still : ` ${off}`}`);
  if (run.status === "paused") {
    const why = ts?.tone === "warn" ? `${cap(end(ts.reason.replace(/ · .*$/, "")))}.` : "";
    return say("amber", "Buying paused", chip.live ? `${why}${still}`.trim() : off, "pause");
  }
  if (chip.live && ts?.kind === "selling_only") return say("amber", "No new buys", `${cap(end(ts.reason))}.${ts.tone === "warn" ? still : ""}`);
  if (ts?.waits) return say("amber", "Heads up", `${cap(ts.waits)}.`);
  if (o.warn.length) return say("amber", "Heads up", `${end(o.warn[0])}.`);
  if (chip.asleep) return say("grey", "Not running", `The market is closed; ${NAME} must run before the next open.`);
  const silent = !block.reported || block.state === null;
  if (ts?.kind === "holding" && !(silent && ts.tone === "warn")) return say(ts.tone === "warn" ? "amber" : "grey", "Holding", `${cap(end(ts.reason))}.`);
  if (silent || block.code !== null) return say("grey", "Running", "Whether new buys are allowed is not reported.");
  return say("green", "Running", "All good. New buys allowed.");
}

export interface HeroFact { label: string; value: string; icon: "cal" | "clock" | "motion"; tone: "violet" | "cyan" | HeroTone; valueTone?: "amber" }
/** The three facts under it. A date is never guessed, an old check-in is amber (not while the market is closed). */
export function heroFacts(o: { unsure?: boolean; run: Run; chip: Chip; beat: Beat; lost: boolean; tone: HeroTone; /** the commands not carried out yet */ pending?: readonly { kind: string }[] | null; now?: number; tz?: string }): HeroFact[] {
  const { run, chip, beat } = o, on = !o.lost && (chip.live || chip.asleep), age = beat ? ageS(beat.ts) : null;
  const next = noDecision(run, o.pending) || multiDayFrom(beat?.detail)?.bookEnded || noneActive(multiDayFrom(beat?.detail)) ? "None" : run.status === "paused" ? (o.unsure ? null : "Paused") : on ? nextDecisionShort(beat?.detail, o.now, o.tz, run.standard) : null;
  return [{ label: "Run started", value: run.started_on ? dateWord(run.started_on) : "Not known", icon: "cal", tone: "violet" },
    { label: "Next decision", value: next ?? "Not known", icon: "clock", tone: "cyan" },
    { label: "Last check-in", value: age === null ? "Never" : ageText(Math.max(0, age)), icon: "motion", tone: o.tone, ...(age !== null && age > FRESH_S.engine && !chip.asleep ? { valueTone: "amber" as const } : {}) }];
}

export interface CheckRow { key: SafetyCheck["key"]; icon: "eye" | "db" | "wallet" | "book" | "bell" | "stops"; name: string; sub: string;
  state: { tone: StateTone; word: string; time?: string | null; mark?: StateTone } }
/** What a row stands for while it is well; in any other state the check's own words stand there. */
const WELL: Record<string, { icon: CheckRow["icon"]; name: string; sub: string }> = {
  guard: { icon: "eye", name: "Backup guard", sub: `Cancels buys if ${NAME} goes quiet` },
  deadman: { icon: "db", name: "Last-resort stop", sub: "Same, even with the Mac off" },
  account: { icon: "wallet", name: "Paper account", sub: `Holds only what ${NAME} placed` },
  books: { icon: "book", name: "Records and broker", sub: "Shares and cash agree" },
  feed: { icon: "bell", name: "Trade-halt list", sub: "Stocks the market has halted" },
  stops: { icon: "stops", name: "Stop orders", sub: "This rule sells by its list" },
};
const TONE = { ok: "green", problem: "red", unknown: "amber", asleep: "grey" } as const;
/** The time of day; of another day its date, so that an old answer never reads as today's. */
const hhmm = (iso: string | null | undefined, tz?: string) => { const d = iso ? new Date(iso) : null; return d && !Number.isNaN(d.getTime()) ? ageS(iso!) > 20 * 3600 ? dateWord(iso!) : new Intl.DateTimeFormat("en-GB", { timeZone: tz, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(d) : null; };

export interface RowsInput { checks: SafetyCheck[]; dead: DeadmanCheck; /** kb_deadman_state: still loading, or its answer failed */ dm: DeadmanState | null | undefined; dmFailed: boolean;
  engine: Beat; guard: Beat; recon: ReconState | null; lastRead: string | null; chip: Chip; lost: boolean; /** the health answer could not be read again: what only it tells (the guard) ages */ unread?: boolean;
  /** the run's safety nets that its Custom profile switched off; null while that is not known */ netsOff: string[] | null; netsFailed: boolean; tz?: string }
/** The list, in the page's order. */
export function checkRows(o: RowsInput): CheckRow[] {
  const by = new Map(o.checks.map((c) => [c.key, c])), fresh = !!o.engine && ageS(o.engine.ts) <= FRESH_S.engine;
  const row = (key: CheckRow["key"], state: CheckRow["state"], sub?: string): CheckRow => ({ key, ...WELL[key], ...(sub ? { sub: cap(sub) } : {}), state });
  const gone = (key: CheckRow["key"], at: string | null) => row(key, { tone: "grey", word: "Not known now", time: at });
  const guardAt = o.guard ? ageText(Math.max(0, ageS(o.guard.ts))) : null, last = o.dead.last?.start ?? null, seen = hhmm(o.engine?.ts, o.tz);
  /** a net the profile switched off is off whatever its process says; what is not known yet is never green */
  const net = (key: "guard" | "deadman", field: string, view: () => CheckRow): CheckRow => {
    if (o.netsOff?.includes(field)) return row(key, { tone: "amber", word: "Switched off", mark: "red" }, "Off in your Custom profile");
    const v = view();
    if (o.netsOff || v.state.tone !== "green") return v;
    return o.netsFailed ? row(key, { tone: "amber", word: "Not known" }, "Whether it is switched on could not be read") : row(key, { tone: "grey", word: "Checking" });
  };
  const out: CheckRow[] = [
    net("guard", "net_watchdog", () => {
      const c = by.get("guard")!;
      if (o.lost || (o.unread && (!o.guard || ageS(o.guard.ts) > FRESH_S.watchdog))) return gone("guard", hhmm(o.guard?.ts, o.tz));
      if (c.state === "ok") return row("guard", { tone: "green", word: "Watching", time: guardAt });
      if (c.state === "asleep") return row("guard", { tone: "grey", word: "Not running", time: guardAt }, `${NAME} is not running either`);
      const quiet = !o.guard || ageS(o.guard.ts) > FRESH_S.watchdog;
      return row("guard", { tone: "red", word: quiet ? "Not reporting" : "Problem", time: guardAt }, o.guard ? c.line.replace(/ · .*$/, "") : "no check-in yet");
    }),
    net("deadman", "net_deadman", () => {
      const at = hhmm(last, o.tz);
      if (o.lost) return gone("deadman", at);
      if (o.dmFailed) return row("deadman", { tone: "amber", word: "Not known", time: at }, "Its state could not be read");
      if (o.dm === undefined) return row("deadman", { tone: "grey", word: "Checking" });
      const old = !last || ageS(last) > DEADMAN_RUN_MAX_AGE_S;
      return o.dead.ok && !old ? row("deadman", { tone: "green", word: "Ready", time: at })
        : row("deadman", { tone: "red", word: "Not ready", time: at }, o.dead.problems[0] ?? "it has not run in the last 10 minutes");
    }),
  ];
  const account = by.get("account");
  if (account) out.push(o.lost ? gone("account", seen)
    : account.busy ? row("account", { tone: "grey", word: "Not reported", time: seen }, account.line)
    : account.state === "asleep" ? row("account", { tone: "grey", word: "Clean", time: seen ? `at ${seen}` : null }, `At ${NAME}'s last check-in`)
    : row("account", { tone: TONE[account.state], word: account.word ?? { ok: "Clean", problem: "Not clean", unknown: "Not known" }[account.state], time: seen }, account.state === "ok" ? undefined : account.line.replace(/^Not known( now)?: /, "").replace(/, \d\d:.*$/, "")));
  const r = o.recon, at = hhmm(r?.ts, o.tz);
  out.push(o.lost ? gone("books", at) : !r && fresh && busyBeat(o.engine?.detail) ? row("books", { tone: "grey", word: "Not reported" }, `Not reported while ${busyBeat(o.engine?.detail)}`)
    : !r ? row("books", { tone: "amber", word: "Not checked yet" }, "No check is reported yet")
    : unreadBroker(r) ? row("books", { tone: "amber", word: "Not compared", time: at }, reconLine(r))
    : oneStock(r) ? row("books", { tone: "amber", word: oneStockDecide(r) ? "Needs your decision" : "One stock waits", time: at }, reconLine(r))
    : !r.ok ? row("books", { tone: "red", word: "They differ", time: at }, reconLine(r))
    : fresh ? row("books", { tone: "green", word: "They match", time: at }) : row("books", { tone: "grey", word: "Matched", time: at }));
  const feed = by.get("feed"), read = hhmm(o.lastRead, o.tz);
  if (feed) out.push(o.lost ? gone("feed", read) : feed.state === "ok" ? row("feed", { tone: "green", word: "Working", time: read })
    : feed.state === "asleep" ? row("feed", { tone: "grey", word: o.chip.live ? "Not in use" : "Not known now", time: read }, o.chip.live ? "It is read around the trading day" : `Read while ${NAME} runs`)
    : row("feed", { tone: TONE[feed.state], word: "Not known", time: read }, feed.line));
  const stop = by.get("stops");
  if (stop) out.push(o.lost ? gone("stops", null) : stop.state === "asleep" ? row("stops", { tone: "grey", word: "Not in use" }, stop.sub)
    : stop.state === "ok" ? row("stops", { tone: "green", word: /^\d+ of \d+/.exec(stop.line)?.[0] ?? "In place" }, "Each stock that should have one has it")
    : row("stops", { tone: TONE[stop.state], word: stop.state === "problem" ? "Missing" : stop.word ?? "Not known" }, stop.line));
  return out;
}

/** The count at the right of the section's head: only a green row counts as working. */
export function checkTally(rows: CheckRow[]): { text: string; tone?: "red" | "amber" } {
  const n = (f: (r: CheckRow) => boolean) => rows.filter(f).length, w = (r: CheckRow) => r.state.word;
  const bad = n((r) => (r.state.tone === "red" || r.state.tone === "amber") && w(r) !== "Switched off"), off = n((r) => w(r) === "Switched off"), ok = n((r) => r.state.tone === "green");
  const grey = [["Clean", "fine at the last check"], ["Not in use", "not in use"], ["Not running", "not running"], ["Checking", "being checked"], ["Not known now", "not known now"]].map(([k, t]) => [n((r) => r.state.tone === "grey" && (w(r) === k || (k === "Clean" && w(r) === "Matched"))), t] as const);
  const parts = [bad ? `${bad} ${bad === 1 ? "needs" : "need"} a look` : "", off ? `${off} switched off` : "", ok ? `${ok} working` : "", ...(bad || off ? [] : grey.map(([k, t]) => (k ? `${k} ${t}` : "")))].filter(Boolean);
  return { text: parts.join(" · "), ...(rows.some((r) => r.state.tone === "red") ? { tone: "red" as const } : bad || off ? { tone: "amber" as const } : {}) };
}

/** The caption under Pause buying. "Still sells" only when that is true; "10 seconds" not while kaibo is known to be off.
 *  Only a device that is offline can send nothing: while just the database's answers fail, a command may still arrive, and
 *  no word here may keep the owner from trying. `lost`: what kaibo does is out of sight (undefined: its health was not read). */
export const pauseCaption = (sells: boolean, on: boolean, link?: Link | null, lost = true) => link?.offline ? "The connection is lost: a command cannot be sent from here until it is back."
  : link?.dbDown && lost ? "The connection is unsteady: a command may not arrive. Watch for its receipt."
  : on ? `${sells ? `${SELLS} ` : ""}It applies a command within about 10 seconds${sells ? "" : " while it runs"}; nothing changes here until it does.`
  : `A command waits until ${NAME} runs again; nothing changes here until it applies it.`;
export const SELL_NOTE = "Final: no way back. You confirm first.";
export const UNREAD = `Whether ${NAME} is running could not be read.`;
export const NET_OFF = "Off in your Custom profile. What follows is what it does when it is on.";
export const LOADING_FIGURES = "Loading the run's figures. Both controls work already.";
export const UNKNOWN_HOLDINGS = `What the run holds, and what is already waiting for the engine, is not known right now. Pause buying and Sell everything still work: ${NAME} sells everything it holds.`;
