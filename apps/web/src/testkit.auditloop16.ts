// Audit loop, round 16: rows the engine itself wrote (testkit.auditloop16.rows.json: the book engine on the simulated venue, once with
// the engine of main and once with Monday's; made by the scripts in the audit loop's round16/fix_proofs), with what every page says of them.
// Read by both apps' tests (auditloop16).
import ROWS from "./testkit.auditloop16.rows.json";

type Json = Record<string, unknown>;
interface Ev { type: string; ts: string; payload: Json; run_id?: number | null }
/** One moment of a run: the engine's check-in, its events and its halt rows. */
export interface Raw { now: string; run: number; beat: { process: string; ts: string; detail: Json }; events: Ev[]; halts: { kind: string; reason: string; ts: string; run_id?: number | null }[] }
export type Engine = "main" | "fix";
export const rows = (name: string, engine: Engine) => (ROWS as unknown as Record<string, Partial<Record<Engine, Json>>>)[name][engine] as Json;
const raw = (name: string, engine: Engine) => rows(name, engine) as unknown as Raw;
export interface Said { name: string; raw: Raw; status?: "running" | "paused";
  /** the trading-state line */ line: string; tone: "ok" | "calm" | "warn" | "red"; needsYou: boolean;
  /** Safety shows it */ page: string[]; never?: RegExp; /** a red strip or the red dot of the header */ red?: boolean }
/** kb_health's answer at that moment (newest event first, as the database gives them). */
export const healthOf = (r: Raw) => ({ now: r.now, events: [...r.events].sort((a, b) => Date.parse(b.ts) - Date.parse(a.ts)), heartbeat: [r.beat], halts: r.halts, pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } });

const HALT = /halt: |Halted|Why it halted|safety halt|differ/;
const ended = (name: string, engine: Engine, what: string, line: string, tone: Said["tone"], needsYou: boolean, page: string[]): Said =>
  ({ name: `${what} (${engine === "main" ? "the engine of main" : "Monday's engine"})`, raw: raw(name, engine), line, tone, needsYou, page, never: HALT });
/** Second person's must fix 1: a halt of the morning (the positions differed for two minutes), the engine started again and does not
 *  hold it, and its check-in names a hold of its own. */
export const RESTARTED: Said[] = [
  ended("ga-short-drift", "fix", "shorting is on", "shorting is on in the paper account", "warn", true, ["Shorting is on in the paper account"]),
  ended("ga-restr-drift", "fix", "Alpaca restricts the account", "Alpaca restricts the paper account", "warn", true, ["Alpaca restricts the paper account"]),
  ended("ga-pause-drift", "fix", "the rule's own pause", "your rule paused buying: the pot fell 1% or more this week", "calm", false, ["Your rule paused buying: the pot fell 1% or more this week"]),
  ended("ga-filter-drift", "fix", "the market filter is off", "market filter off", "calm", false, []),
  ended("ga-filter-drift", "main", "the market filter is off", "market filter off", "calm", false, []),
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
