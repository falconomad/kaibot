// Audit loop, round 15: the check-ins and events as the engine writes them, with what every page says of them. Read by both apps' tests (auditloop15).
export const NOW = "2026-12-16T17:31:00Z";
const BEAT = { state: "managing", trading_state: "active", entry_block: null as string | null, entry_block_why: null as string | null, halted: false, account_clean: true, lease: "held", reconcile: { ok: true, checked: true, ts: "2026-12-16T17:15:00Z" } as Record<string, unknown>,
  multi_day: { book: "running", rules: {} } as Record<string, unknown> };
type Beat = Partial<typeof BEAT> & Record<string, unknown>;
interface Ev { type: string; ts: string; payload: Record<string, unknown>; run_id?: number | null }
export interface Said { name: string; detail: Beat; events?: Ev[]; halts?: { kind: string; reason: string; ts: string }[]; status?: "running" | "paused";
  /** the trading-state line */ line: string; tone: "ok" | "calm" | "warn" | "red"; needsYou: boolean;
  /** Safety shows it */ page: string[]; never?: RegExp; /** a red strip or the red dot of the header */ red?: boolean;
  /** a row of Safety's list, and what its sheet says */ sheet?: [key: string, says: string, never?: RegExp] }
export const healthOf = (s: Said) => ({ now: NOW, events: s.events ?? [], heartbeat: [{ process: "engine", ts: "2026-12-16T17:30:50Z", detail: { ...BEAT, ...s.detail } }], halts: s.halts ?? [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } });
const unread = "account could not be read: TimeoutError: The read operation timed out", block = (entry_block: string, entry_block_why: string) => ({ trading_state: "reducing_only", entry_block, entry_block_why });
const tried = (ts = "2026-12-16T17:20:00Z") => ({ type: "engine_error", ts, run_id: 7, payload: { step: "account_check", error: "TimeoutError: The read operation timed out", action: "buys held until the paper account is read again (every minute)" } });
const dirty = (ts = "2026-12-16T17:20:00Z") => ({ type: "account_not_clean", ts, run_id: 7, payload: { foreign_positions: ["TSLA"], unknown_open_orders: [], action: "entries blocked until the paper account is clean" } });
const gone = { ok: false, checked: true, ts: "2026-12-16T17:15:00Z", diffs: [{ kind: "unavailable", symbol: null, error: "TimeoutError: The read operation timed out", offset: null }] };
const differs = { ok: false, checked: true, ts: "2026-12-16T17:15:00Z", diffs: [{ kind: "quantity", symbol: "AAA", ledger: 5, broker: 4, offset: -1 }] };
const BLAME = /didn't place|Not clean|NOT clean|disagree|differ\b|needs you|Needs you|difference/;
/** R15-APP-1: an account or a broker that could not be read, beside one that was read and is wrong. */
export const UNREAD: Said[] = [
  { name: "the account can't be read", detail: { account_clean: false, ...block("account_unread", unread) }, events: [tried()], line: "the paper account can't be read", tone: "warn", needsYou: false,
    page: ["The paper account can't be read", "Could not be read; no new buys until it can"], never: BLAME, sheet: ["account", "It tries again every minute", /didn't place|Buying stays off until it is clean/] },
  { name: "the same on a paused run", status: "paused", detail: { account_clean: false, ...block("paused", "the run is paused") }, events: [dirty("2026-12-16T15:00:00Z"), tried()], line: "the paper account can't be read", tone: "warn", needsYou: false,
    page: ["The paper account can't be read"], never: BLAME },
  { name: "the comparison could not read the broker", detail: { reconcile: gone, ...block("reconcile_difference", "ledger and broker differ (reconciliation)") }, line: "the books are not compared with the broker yet", tone: "warn", needsYou: false,
    page: ["Not compared", "The broker could not be read"], never: BLAME, sheet: ["books", "could not read the broker's account", /don't agree|A late booking|treats that as/] },
  { name: "the start of the day failed part-way", detail: block("session_start_incomplete", "session start incomplete: tried again every minute"), line: "the start of the day isn't finished", tone: "warn", needsYou: false, page: ["The start of the day isn't finished"], never: BLAME },
  { name: "an account with a stock kaibo did not buy", detail: { account_clean: false, ...block("account_not_clean", "account not clean") }, events: [dirty()], line: "account holds positions or orders kaibo didn't place", tone: "red", needsYou: true, red: true,
    page: ["Not clean"], sheet: ["account", "Buying stays off until it is clean"] },
  { name: "the same on a paused run", status: "paused", detail: { account_clean: false, ...block("paused", "the run is paused") }, events: [tried("2026-12-16T15:00:00Z"), dirty()], line: "account holds positions or orders kaibo didn't place", tone: "red", needsYou: true, red: true, page: ["Not clean"] },
  { name: "an unread account hides no real difference", detail: { account_clean: false, reconcile: differs, ...block("account_unread", unread) }, events: [tried()], line: "books and broker disagree", tone: "red", needsYou: true, page: ["They differ"], sheet: ["books", "don't agree"] },
];
const halt = (kind: string, reason: string) => ({ kind, reason, ts: "2026-12-16T14:40:00Z" });
/** R15-APP-2: a row of the halt list that holds nothing (engine/__main__.py report_conflicts writes these two), beside one that does. */
export const COPY: Said[] = [
  { name: "the dashboard's copy differs", detail: {}, halts: [halt("replica_conflict", "the dashboard's copy of md_book differs from the engine's record; the engine's record stays")], line: "nothing blocks new buys", tone: "calm", needsYou: false,
    page: ["The dashboard's copy differs from kaibo's record: trading goes on"], never: /Halted|safety halt|Why it halted|no new buys/ },
  { name: "the dashboard's copy lacks a record", detail: {}, halts: [halt("replica_poison", "event 4711 was refused by the dashboard's database (22P02) and skipped")], line: "nothing blocks new buys", tone: "calm", needsYou: false,
    page: ["The dashboard's copy lacks a record it refused: trading goes on"], never: /Halted|safety halt|Why it halted|no new buys/ },
  { name: "a real halt beside it is still named", detail: { ...block("halted", "halted: drift") }, halts: [halt("replica_conflict", "x"), halt("drift", "position differs")], line: "halt: Positions differ from the broker: buying halted", tone: "red", needsYou: true, red: true, page: ["Halted", "Why it halted"] },
];
/** Activity's line for each kind. */
export const HALT_LINE: [string, string, string][] = [["replica_conflict", "Note", "Note"], ["replica_poison", "Note", "Note"], ["drift", "Limit or safety halt", "Halt"]];
const reported = (entry_block: string, entry_block_why: string) => ({ trading_state: "active", entry_block, entry_block_why });
/** R15-APP-3: holds that only the owner can end (engine/live_daily.py reported_hold). */
export const ACCOUNT: Said[] = [
  { name: "Alpaca restricts the account", detail: reported("account_restricted", "the paper account is restricted: trading_blocked"), line: "Alpaca restricts the paper account", tone: "warn", needsYou: true,
    page: ["Alpaca restricts the paper account", "Restricted", "Alpaca restricts it, so no new buys"], never: /All good|New buys allowed|still sells|Clean/, sheet: ["account", "Sign in at Alpaca"] },
  { name: "shorting is on", detail: reported("shorting_on", "shorting is on at the paper account"), line: "shorting is on in the paper account", tone: "warn", needsYou: true,
    page: ["Shorting is on in the paper account", "Shorting on", "kaibo still sells"], never: /All good|New buys allowed|Clean/, sheet: ["account", "alpaca_no_shorting.sh"] },
];
