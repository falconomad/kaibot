// Audit loop, round 16: rows the engine itself wrote (testkit.auditloop16.rows.json: the book engine on the simulated venue, once with
// the engine of main and once with Monday's; made by the scripts in the audit loop's round16/fix_proofs), with what every page says of them.
// Read by both apps' tests (auditloop16).
import ROWS from "./testkit.auditloop16.rows.json";

type Json = Record<string, unknown>;
interface Ev { type: string; ts: string; payload: Json; run_id?: number | null }
/** One moment of a run: the engine's check-in, its events and its halt rows. */
export interface Raw { now: string; run: number; beat: { process: string; ts: string; detail: Json }; events: Ev[]; halts: { kind: string; reason: string; ts: string; run_id?: number | null }[]; /** kb_book's answer over the same rows */ kb_book?: unknown; /** commands not carried out yet */ pending?: { kind: string; ts: string; payload: Json | null }[] }
export type Engine = "main" | "fix";
export const rows = (name: string, engine: Engine) => (ROWS as unknown as Record<string, Partial<Record<Engine, Json>>>)[name][engine] as Json;
export const raw = (name: string, engine: Engine) => rows(name, engine) as unknown as Raw;
export interface Said { name: string; raw: Raw; status?: "running" | "paused";
  /** the trading-state line */ line: string; tone: "ok" | "calm" | "warn" | "red"; needsYou: boolean;
  /** Safety shows it */ page: string[]; never?: RegExp; /** a red strip or the red dot of the header */ red?: boolean;
  /** a row of Safety's list, and what its sheet says */ sheet?: [key: string, says: string[], never?: RegExp] }
/** kb_health's answer at that moment (newest event first, as the database gives them). */
export const healthOf = (r: Raw) => ({ now: r.now, events: [...r.events].sort((a, b) => Date.parse(b.ts) - Date.parse(a.ts)), heartbeat: [r.beat], halts: r.halts, pending_commands: r.pending ?? [], deadman: { armed: true, jobs: [], runs: [] } });

const HALT = /halt: |Halted|Why it halted|safety halt|differ/;
const ended = (name: string, engine: Engine, what: string, line: string, tone: Said["tone"], needsYou: boolean, page: string[]): Said =>
  ({ name: `${what} (${engine === "main" ? "the engine of main" : "Monday's engine"})`, raw: raw(name, engine), line, tone, needsYou, page, never: HALT });
/** Second person's must fix 1: a halt of the morning (the positions differed for two minutes), the engine started again and does not
 *  hold it, and its check-in names a hold of its own. */
export const RESTARTED: Said[] = [
  ended("ga-short-drift", "fix", "shorting is on", "shorting is on in the paper account", "warn", true, ["Shorting is on in the paper account"]),
  ended("ga-restr-drift", "fix", "Alpaca restricts the account", "Alpaca restricts the paper account", "warn", true, ["Alpaca restricts the paper account"]),
  ended("ga-pause-drift", "fix", "the rule's own pause", "your rule paused buying: the pot fell 1% or more this week", "calm", false, ["Your rule paused buying: the pot fell 1% or more this week"]),
  ended("ga-filter-drift", "fix", "the market filter is off", "the market was weak at the last check", "calm", false, []),
  ended("ga-filter-drift", "main", "the market filter is off", "the market was weak at the last check", "calm", false, []),
  ended("ga-none-drift", "fix", "nothing holds", "nothing blocks new buys", "calm", false, []),
  ended("ga-short-drift", "main", "shorting is on, which it does not report", "nothing blocks new buys", "calm", false, []),
  { name: "a halt the engine still holds stays red (Monday's engine)", raw: raw("ga-short-held", "fix"), line: "halt: Positions differ from the broker: buying halted", tone: "red", needsYou: true, red: true, page: ["Halted"] },
  { name: "a halt the engine still holds stays red (the engine of main)", raw: raw("ga-short-held", "main"), line: "halt: Positions differ from the broker: buying halted", tone: "red", needsYou: true, red: true, page: ["Halted"] },
];
/** Second person's must fix 2: a Custom rule with "3 orders at most" on a day with one sale and seven buys decided. kb_multiday_plan's answer
 *  (0127) over the engine's own events: [what, answer, Activity's row, the sheet's sentences, never]. */
const ORDERS = "Sell GOOGL · buy KO, V · orders at the close of Wed 16 Dec";
export const OVER: [string, unknown, string, string[], RegExp | null][] = [
  ["Monday's engine", rows("gb-after", "fix").kb_multiday_plan, `${ORDERS} · over your rule's limit of orders: AMZN, XOM, NEE, JPM · too dear for this pot: MSFT`,
    ["Not bought: AMZN, XOM, NEE, JPM: your rule's limit of orders a day.", "Not bought: MSFT. One share costs more than the rule puts in a stock with this pot."], null],
  ["the engine of main, which does not report it", rows("gb-after", "main").kb_multiday_plan, ORDERS, [], /Not bought|limit of orders/],
];
/** R16-APP-5: a held stock split 3 for 2 and the paper account kept the old count (the day after; Alpaca's paper accounts do not apply
 *  splits). The engine holds the buys of that stock only and buys the rest. Beside it: a share difference, which stops every buy. */
const ONE = "NEE: a split is not applied in the paper account · no buys of NEE, other buys go on";
const split = (engine: Engine): Said => ({ name: `a split the paper account has not applied (${engine === "main" ? "the engine of main" : "Monday's engine"})`, raw: raw("split-next", engine), line: ONE, tone: "warn", needsYou: true,
  page: ["Heads up", `${ONE}.`, "One stock waits"], never: /Halted|No new buys|disagree|They differ|new buys stopped|needs attention|All good/,
  sheet: ["books", ["differ in one stock only", "Buys of that stock wait; every other buy", "4.5 shares", "3 shares", "Ask Alpaca support to apply it"], /can't be shown in full|within the hour|new buys are stopped/] });
const differs = (engine: Engine): Said => ({ name: `a share difference stops every buy (${engine === "main" ? "the engine of main" : "Monday's engine"})`, raw: raw("ga-none-differs", engine), line: "halt: Positions differ from the broker: buying halted", tone: "red", needsYou: true, red: true,
  page: ["Halted", "They differ", "1 difference · new buys stopped"], sheet: ["books", ["don't agree, so new buys are stopped", "3 shares more at the broker"]] });
/** Second pass, R2: a fill the broker never reported, the day after (the engine's own comparison over an order record, in the check-in of
 *  the run above; fix_proofs/book1.py). The owner books it or accepts it: amber, the engine buys the other stocks, and it needs him. Beside
 *  it the same fill on its own day and a fill of an order kaibo did not place: nothing for him to do. */
const CALM = /Halted|No new buys|disagree|They differ|new buys stopped|needs attention|All good/;
const fills = (engine: Engine): Said[] => { const who = engine === "main" ? "the engine of main" : "Monday's engine", rest = "no buys of NEE, other buys go on"; return [
  { name: `a fill that was never reported waits for the owner (${who})`, raw: raw("book-aged", engine), line: `NEE: a fill was never reported, book it or accept it · ${rest}`, tone: "warn", needsYou: true,
    page: ["Heads up", "Needs your decision", `NEE: a fill was never reported, book it or accept it · ${rest}`], never: new RegExp(`${CALM.source}|One stock waits`),
    sheet: ["books", ["differ in one stock only", "never sent the report", "New buys in this stock wait until you decide", "Never reported", "2 shares"], /within the hour|new buys are stopped/] },
  { name: `a fill not in the books yet on its own day (${who})`, raw: raw("book-unbooked", engine), line: `books and broker differ in NEE only · ${rest}`, tone: "warn", needsYou: false, page: ["Heads up", "One stock waits"], never: new RegExp(`${CALM.source}|Needs your decision`) },
  { name: `a fill of an order kaibo did not place (${who})`, raw: raw("book-foreign", engine), line: `books and broker differ in NEE only · ${rest}`, tone: "warn", needsYou: false, page: ["Heads up", "One stock waits"], never: new RegExp(`${CALM.source}|Needs your decision`) }]; };
export const ONE_STOCK: Said[] = [split("fix"), split("main"), differs("fix"), differs("main"), ...fills("fix"), ...fills("main")];
/** R16-APP-1: the check-ins the engine writes between two ticks: while a send's orders go out (Wed 15:50), and while it sells everything
 *  because the owner asked, or for a new run (Thu 11:31). The engine of main leaves the account, the comparison and the experiments out of
 *  them; Monday's carries them. Neither is an alarm. */
const ALARM = /does not report it|Not known|No check is reported yet|Not checked yet|[23] need a look|Sell everything is sent|not available yet/;
const busy = (name: string, what: string, line: string, tone: Said["tone"], main: string[], fix: string[]): Said[] => [
  { name: `${what} (the engine of main)`, raw: raw(name, "main"), line, tone, needsYou: false, page: main, never: ALARM },
  { name: `${what} (Monday's engine)`, raw: raw(name, "fix"), line, tone, needsYou: false, page: fix, never: new RegExp(`${ALARM.source}|Not reported`) }];
const SELLS = ["Not reported while kaibo sells", "Paper account", "Records and broker"], WELL = ["Clean", "They match"];
export const BUSY: Said[] = [
  ...busy("beat-send", "orders go out", "orders are going out now", "ok", ["Running", "Not reported while orders go out", "They match"], ["Running", ...WELL]),
  ...busy("beat-flat", "everything is sold, as asked", "selling everything, as you asked", "calm", [...SELLS, "Sell everything is waiting: the sale is not complete yet"], [...WELL, "Sell everything is waiting: the sale is not complete yet"]),
  ...busy("beat-newrun", "the old run is sold for a new one", "selling the old run for the new one", "calm", SELLS, WELL),
];
/** R16-APP-2: three faults, each as the engine logged it: the broker unreadable from before the open (Wed 12:31), a send that ran over its
 *  window (Wed 16:30), the account unreadable at the send (Thu 12:31). [what, rows, the lines of "Since you last looked" from 13:00 UTC of
 *  Wed with their tone, what Safety's log says, what neither may say]. */
const UNREAD_LINE = "The broker could not be read: new buys wait";
export const CAUSES: [string, string, [string, string][], string[], RegExp][] = [
  ["the broker could not be read", "since-unall", [[`${UNREAD_LINE} (14 times)`, "warn"], ["Couldn't read today's dividends and splits", "warn"]], [UNREAD_LINE], /Books differ/],
  ["the send window ran over", "since-late", [["The send window ended before every order went out", "red"], ["Order not filled: expired at the close (2 times)", "warn"]], ["The send window ended before every order went out"], /no orders sent/],
  ["the account could not be read at the send", "since-unacc", [[`${UNREAD_LINE} (9 times)`, "warn"], ["The paper account could not be read at the send: buys held back", "warn"]], ["The paper account could not be read at the send: buys held back", UNREAD_LINE], /Shorting is on|Books differ/],
];
export const SINCE = Date.parse("2026-12-16T13:00:00Z");
/** Second pass, R3 (R16-APP-4's other half): the daily stop and kaibo's own pause after three of them are a row of `halt` and no
 *  `halt` event (the pause also `run_paused`), so "Since you last looked" said nothing of the stop and "Run paused" of the pause.
 *  [what, rows, since, the lines with their tone]. */
const DAILY = "Daily stop reached: no new buys for the rest of that day";
export const STOPS: [string, string, number, [string, string][]][] = [
  ["one daily stop", "stops-one", Date.parse("2026-12-15T13:00:00Z"), [[DAILY, "warn"]]],
  ["three daily stops and the pause after them", "stops-three", Date.parse("2026-12-10T13:00:00Z"), [["kaibo paused buying after three daily stops: no new buys until you resume", "warn"], [`${DAILY} (3 times)`, "warn"]]],
  ["the pause, seen the morning after the third stop", "stops-three", Date.parse("2026-12-15T22:00:00Z"), [["kaibo paused buying after three daily stops: no new buys until you resume", "warn"]]],
  ["nothing new since the last look", "stops-three", Date.parse("2026-12-16T15:00:00Z"), []],
];
