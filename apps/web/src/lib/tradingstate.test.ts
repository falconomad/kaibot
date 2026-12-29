// N1 / N2 (docs/design/ui_after_engine_v3.md): every state of the trading-state line, and "reason not reported".
import { describe, expect, it } from "vitest";
import type { Heartbeat, Overview, Run } from "./api";
import { LABEL_TINY, MARKET_SHORT, MARKET_TINY, marketSession, shortLine } from "./marketsession";
import { JOURNAL_REASON, NOTHING_BLOCKS, NOT_REPORTED, UNKNOWN, journalDamaged, tradingLine, tradingState } from "./tradingstate";
import type { HealthEvent } from "./journalstop";
import { stateDetail } from "./blockdetail";
import { BLOCK_CODES } from "./entryblock";

const run = (over: Partial<Run> = {}): Run => ({ id: 1, created_at: "2026-11-02T14:00:00Z", amount_usd: 10_000, status: "running",
  end_reason: null, peak_equity: null, kind: "paper", label: "Paper 1", level: "balanced", started_on: "2026-11-02", ended_on: null, ...over });
// Mon 23 Nov 2026 11:00 ET (17:00 CET): market hours
const OPEN = Date.parse("2026-11-23T16:00:00Z");
// Mon 23 Nov 2026 23:30 CET: the Mac's night
const NIGHT = Date.parse("2026-11-23T22:30:00Z");
const ago = (now: number, s: number) => new Date(now - s * 1000).toISOString();
// What the engine reports on every beat (#446): its trading state and the entry block, null when nothing blocks.
const FREE = { trading_state: "active", entry_block: null, entry_block_why: null };
const beat = (detail: Record<string, unknown>, now = OPEN, ageS = 5): Heartbeat =>
  ({ process: "engine", ts: ago(now, ageS), detail: { lease: "ok", account_clean: true, ...FREE, ...detail } as Heartbeat["detail"] });
/** The engine's own block: its code and its words (never shown), "reducing only" unless said otherwise. */
const blocked = (code: string, why = `${code}: engine text 4711`, state = "reducing_only") => ({ trading_state: state, entry_block: code, entry_block_why: why });
/** The multi-day book's block of the heartbeat, as engine/live_daily.py status writes it. */
const book = (standing: Record<string, unknown> = { state: "met", decided: "2026-11-17", fill_session: "2026-11-18", sent_on: "2026-11-18" }, rule: Record<string, unknown> = {}) =>
  ({ multi_day: { book: "open", rules: { trend_momentum: { retired: false, exit: "target_list", last_decision: "2026-11-17", standing, ...rule } } } });
// New York times; November is EST (UTC-5)
const ny = (d: string, hm: string) => Date.parse(`${d}T${hm}:00-05:00`);
type O = Pick<Overview, "heartbeat" | "pending_commands" | "halts_today">;
const ov = (b: Heartbeat | null, over: Partial<O> = {}): O => ({ heartbeat: b ? [b] : [], pending_commands: [], halts_today: [], ...over });
const ev = (type: string, ts: string, payload: Record<string, unknown> = {}): HealthEvent => ({ type, ts, payload });
const s = (r: Run, o: O, e?: HealthEvent[], now = OPEN) => tradingState(r, o, e, now);

describe("Buying", () => {
  it("an engine without the multi-day book: state trading, lease ok, and the engine says nothing blocks", () => {
    const x = s(run(), ov(beat({ state: "trading" })));
    expect([x.kind, x.label, x.tone, x.needsYou]).toEqual(["buying", "Buying", "ok", false]);
    expect(tradingLine(x)).toBe("Buying — nothing blocks new buys");
  });
  // Third audit, W-3: the rule that runs sends orders only in its send window. "Buying" from 09:35 on every session was
  // the retired intraday entry window (`state: trading`), and at 15:45 the line fell to "Holding — reason not reported".
  describe("the multi-day book: only while its orders are due and the send window is open", () => {
    const due = book({ state: "due", decided: "2026-11-24", fill_session: "2026-11-25" });
    const at = (d: string, hm: string, detail: Record<string, unknown>) => { const now = ny(d, hm); return tradingLine(tradingState(run(), ov(beat(detail, now)), undefined, now)); };
    it("in the window (15:50-15:57 ET), whatever `state` says", () => {
      expect(at("2026-11-25", "15:50", { state: "managing", ...due })).toBe("Buying — orders are going out now");
      expect(at("2026-11-25", "15:56", { state: "trading", ...due })).toBe("Buying — orders are going out now");
      const x = tradingState(run(), ov(beat({ state: "managing", ...due }, ny("2026-11-25", "15:52"))), undefined, ny("2026-11-25", "15:52"));
      expect([x.kind, x.tone, x.needsYou]).toEqual(["buying", "ok", false]);
    });
    it("before and after it: Running, with what the engine says (never 'reason not reported' five minutes before the orders)", () => {
      expect(at("2026-11-25", "11:00", { state: "trading", ...due })).toBe("Running — nothing blocks new buys");
      expect(at("2026-11-25", "15:47", { state: "managing", ...due })).toBe("Running — nothing blocks new buys");
      expect(at("2026-11-25", "15:57", { state: "managing", ...due })).toBe("Running — nothing blocks new buys");
    });
    it("orders that are late go out in today's window; orders due on a later day do not", () => {
      expect(at("2026-11-25", "15:52", { state: "managing", ...book({ state: "due", fill_session: "2026-11-24" }) })).toBe("Buying — orders are going out now");
      expect(at("2026-11-24", "15:52", { state: "managing", ...due })).toBe("Running — nothing blocks new buys");
    });
    it("on an early close the window is 12:50-12:57 ET", () => {
      const fri = book({ state: "due", fill_session: "2026-11-27" });
      expect(at("2026-11-27", "12:52", { state: "managing", ...fri })).toBe("Buying — orders are going out now");
      expect(at("2026-11-27", "11:00", { state: "trading", ...fri })).toBe("Running — nothing blocks new buys");
    });
    it("orders already sent, or a decision that is met: nothing is going out", () => {
      expect(at("2026-11-25", "15:52", { state: "managing", ...book({ state: "sent", fill_session: "2026-11-25", sent_on: "2026-11-25" }) })).toBe("Running — nothing blocks new buys");
      expect(at("2026-11-25", "15:52", { state: "managing", ...book() })).toBe("Running — nothing blocks new buys");
    });
    it("a block wins over the window: never 'Buying' while the engine blocks buys", () => {
      expect(at("2026-11-25", "15:52", { state: "trading", ...due, ...blocked("data_check", "data check benchmark_bar_missing SPY: no bar") }))
        .toBe("Selling only — daily prices failed a check");
    });
  });
});

// Third audit, W-3 (P0 when a block is active): "Buying — nothing blocks new buys" while the daily-data check blocked
// every buy. The engine's own trading_state / entry_block decide; `state` (the retired entry window) does not.
describe("the engine's own entry block", () => {
  const line = (d: Record<string, unknown>) => tradingLine(s(run(), ov(beat(d))));
  it("state says the entry window is open, but entry_block is set: never Buying, never 'nothing blocks'", () => {
    const x = s(run(), ov(beat({ state: "trading", ...blocked("data_check", "data check benchmark_bar_missing SPY: no daily bar for 2026-11-24") })));
    expect(tradingLine(x)).toBe("Selling only — daily prices failed a check");
    expect([x.kind, x.tone, x.needsYou]).toEqual(["selling_only", "warn", true]);
    expect(stateDetail(x)).toBe("The check that failed: SPY's daily price for the last session has not arrived. New buys are blocked until the daily prices pass their check again. "
      + "Sales still go out. The block ends by itself once the prices are right.");
    // the same with the multi-day book in the heartbeat, in and out of the entry window
    for (const state of ["trading", "managing"]) {
      const y = tradingLine(s(run(), ov(beat({ state, ...book(), ...blocked("data_check") }))));
      expect(y).toBe("Selling only — daily prices failed a check");
      expect(y).not.toMatch(/Buying|nothing blocks/);
    }
  });
  it("the reason is shown while `state` is managing too (it read 'Holding — reason not reported')", () => {
    expect(line({ state: "managing", ...blocked("positions_unread", "positions unread: TimeoutError") })).toBe("Selling only — can't read the broker's positions");
  });
  it.each(BLOCK_CODES.map((c) => [c] as const))("%s: plain words, no code, never Buying", (code) => {
    for (const state of ["trading", "managing", "market_closed"]) {
      const x = s(run(), ov(beat({ state, ...book(), ...blocked(code, undefined, code === "market_filter_off" ? "active" : "reducing_only") })));
      const text = `${tradingLine(x)} ${stateDetail(x) ?? ""}`;
      expect(text).not.toMatch(/_|4711|engine text|Buying|nothing blocks/);
      expect(x.kind === "selling_only" || x.kind === "holding").toBe(true);
      expect(x.reason.length).toBeGreaterThan(8);
    }
  });
  it("which state each block is: Selling only, except the market filter and an engine without a run", () => {
    const of = (code: string) => { const x = s(run(), ov(beat({ state: "trading", ...blocked(code, undefined, code === "market_filter_off" ? "active" : "reducing_only") }))); return [x.kind, x.tone, x.needsYou, x.reason]; };
    expect(of("market_filter_off")).toEqual(["holding", "calm", false, "the market was weak at the last check"]);
    expect(of("no_run")).toEqual(["holding", "calm", false, "no run to trade"]);
    expect(of("run_not_running")).toEqual(["holding", "calm", false, "the run is not running"]);
    expect(of("paused")).toEqual(["selling_only", "calm", false, "the run is paused"]);
    expect(of("command_selling")).toEqual(["selling_only", "calm", false, "selling everything, as asked"]);
    expect(of("data_check")).toEqual(["selling_only", "warn", true, "daily prices failed a check"]);
    expect(of("config_refused")).toEqual(["selling_only", "warn", true, "strategy settings refused"]);
    expect(of("lease_unverified")).toEqual(["selling_only", "warn", true, "engine lease not verified"]);
    expect(of("clock_skew")).toEqual(["selling_only", "warn", true, "the engine's clock and the broker's disagree"]);
    expect(of("positions_unread")).toEqual(["selling_only", "warn", false, "can't read the broker's positions"]);
    expect(of("account_not_clean")).toEqual(["selling_only", "red", true, "account holds positions or orders kaibo didn't place"]);
    expect(of("reconcile_difference")).toEqual(["selling_only", "red", true, "books and broker disagree"]);
    expect(of("halted")).toEqual(["selling_only", "red", true, "a safety halt is in force"]);
    expect(of("daily_stop")).toEqual(["selling_only", "red", false, "daily stop reached"]); // it ends by itself with the session
  });
  it("the market filter: Holding, and the tooltip says that the rule buys nothing new", () => {
    const x = s(run(), ov(beat({ state: "trading", ...book(), ...blocked("market_filter_off", "market filter off: trend_momentum (read at the close before 2026-11-24): carried buys on hold", "active") })));
    expect(tradingLine(x)).toBe("Holding — the market was weak at the last check");
    expect(stateDetail(x)).toBe("The market was weak at the last check (most often: SPY was below its 200-day average), so for now the rule buys nothing new, and buys left over from the last plan wait. It is checked again before the rule buys again. Sales still go out.");
  });
  it("an unknown reason: a code this page has no words for, or 'reducing only' with no code at all", () => {
    for (const d of [blocked("solar_flare", "solar_flare: x_ray_class M5"), { trading_state: "reducing_only", entry_block: null, entry_block_why: null }]) {
      const x = s(run(), ov(beat({ state: "trading", ...book(), ...d })));
      expect(tradingLine(x)).toBe("Selling only — buys blocked, reason not known here");
      expect([x.tone, x.needsYou]).toEqual(["warn", false]);
      expect(`${x.reason} ${stateDetail(x)}`).not.toMatch(/solar|x_ray|_/);
    }
  });
  it("not reported is never 'nothing blocks': no trading_state, or no entry_block key (the engine could not read it)", () => {
    for (const d of [{ trading_state: undefined, entry_block: undefined, entry_block_why: undefined }, { entry_block: undefined, entry_block_why: undefined }]) {
      const b = beat({ state: "trading", ...book(), ...d });
      for (const [k, v] of Object.entries(d)) if (v === undefined) delete (b.detail as Record<string, unknown>)[k];
      const x = s(run(), ov(b));
      expect(tradingLine(x)).toBe(`Holding — ${NOT_REPORTED}`);
      expect([x.kind, x.tone]).toEqual(["holding", "warn"]);
    }
    expect(NOT_REPORTED).toBe("the engine did not report whether buys are blocked");
  });
  it("a block shows before the open as well (the daily prices are checked from 03:30 ET)", () => {
    const early = ny("2026-11-23", "08:50");
    const x = tradingState(run(), ov(beat({ state: "market_closed", ...book(), ...blocked("data_check") }, early)), undefined, early);
    expect(tradingLine(x)).toBe("Selling only — daily prices failed a check");
    expect(shortLine(x, marketSession(early))).toBe("Selling only · Pre-market");
    expect(shortLine(x, marketSession(early), "tinier")).toBe("Sell only · Pre");
  });
  it("halted by the engine itself: Stopped, red, no order at all", () => {
    const x = s(run(), ov(beat({ state: "managing", ...book(), ...blocked("lease_unverified", "lease unverified", "halted") })));
    expect(tradingLine(x)).toBe("Stopped — the engine may send no order, not even a sale");
    expect([x.kind, x.tone, x.needsYou]).toEqual(["stopped", "red", true]);
  });
  it("the red and specific rules still come first (a halt of today with its chip, the account, the books)", () => {
    const halt = { kind: "drift", reason: "x", ts: ago(OPEN, 600) };
    const x = s(run(), ov(beat({ state: "trading", ...blocked("halted", "halted: drift") }), { halts_today: [halt] }));
    expect(x.reason).toMatch(/^halt: Positions differ from the broker/);
    expect(x.halt).toEqual(halt);
    expect(line({ state: "trading", account_clean: false, ...blocked("account_not_clean", "account not clean") })).toBe("Selling only — account holds positions or orders kaibo didn't place");
    expect(tradingLine(s(run({ status: "paused" }), ov(beat({ state: "trading", ...blocked("paused", "no running run") }))))).toBe("Selling only — paused by you");
  });
});

describe("the book's end", () => {
  it("the multi-day book reached its end: Selling only, no new buys in this run", () => {
    const d = { state: "trading", multi_day: { book: "ended", rules: { trend_momentum: { retired: true, note: "trend_momentum retired: book fell 27.4% from its peak on 2026-12-01" } } } };
    const x = s(run(), ov(beat(d)));
    expect(tradingLine(x)).toBe("Selling only — the book reached its end · no new buys in this run");
    expect([x.kind, x.tone]).toEqual(["selling_only", "warn"]);
  });
  it("every rule retired while the book is open", () => {
    const d = { state: "managing", multi_day: { book: "open", rules: { trend_momentum: { retired: true } } } };
    expect(tradingLine(s(run(), ov(beat(d))))).toBe("Selling only — the rule is retired · no new buys until you switch it back on");
  });
});

describe("Holding", () => {
  it("managing with nothing blocking: the reason is not reported, never guessed", () => {
    const x = s(run(), ov(beat({ state: "managing" })));
    expect(tradingLine(x)).toBe(`Holding — ${UNKNOWN}`);
    expect(x.tone).toBe("calm");
  });
  it("the multi-day book in a session, nothing blocking: the engine's own word, calm, at any minute of the session", () => {
    for (const state of ["trading", "managing"]) {
      const x = s(run(), ov(beat({ state, ...book() })));
      expect(tradingLine(x)).toBe(`Running — ${NOTHING_BLOCKS}`);
      expect([x.kind, x.tone, x.needsYou]).toEqual(["running", "calm", false]);
    }
  });
  it("managing with a rule note saying the market filter is off", () => {
    const md = { rules: { trend_momentum: { note: "carried buys dropped: market filter off" } } };
    expect(tradingLine(s(run(), ov(beat({ state: "managing", multi_day: md }))))).toBe("Holding — the market was weak at the last check");
  });
  it("market closed, starting, error, idle, unknown state", () => {
    expect(s(run(), ov(beat({ state: "market_closed" }))).reason).toBe("market closed");
    expect(s(run(), ov(beat({ state: "preparing" }))).reason).toBe("starting up");
    const err = s(run(), ov(beat({ state: "error" })));
    expect([err.reason, err.tone]).toEqual(["an engine error, retrying", "warn"]);
    expect(s(run(), ov(beat({ state: "idle" }))).reason).toBe("no run trading");
    expect(s(run(), ov(beat({ state: "zzz" }))).reason).toBe("state not reported");
  });
  it("a heartbeat without the lease never earns Buying", () => {
    const b = beat({ state: "trading" });
    delete (b.detail as Record<string, unknown>).lease;
    const x = s(run(), ov(b));
    expect(x.kind).toBe("holding");
    expect(x.reason).toBe(`lease not reported · ${UNKNOWN}`);
  });
  it("a scheduled run waits for its first session", () => {
    expect(tradingLine(s(run({ status: "scheduled" }), ov(beat({ state: "market_closed" }))))).toBe("Holding — the run starts at the next session");
  });
});

describe("Selling only", () => {
  const line = (o: O, r = run(), e?: HealthEvent[]) => tradingLine(s(r, o, e));
  it("database unreachable at start (lease degraded)", () => {
    expect(line(ov(beat({ state: "managing", lease: "degraded" })))).toBe("Selling only — database unreachable at start");
  });
  it("lease unverified or lost", () => {
    expect(line(ov(beat({ state: "managing", lease: "unverified" })))).toBe("Selling only — engine lease not verified");
    expect(line(ov(beat({ state: "managing", lease: "lost" })))).toBe("Selling only — engine lease not verified");
  });
  it("paused by you, calm; paused after three daily stops, needs you", () => {
    const mine = s(run({ status: "paused" }), ov(beat({ state: "managing" })));
    expect([tradingLine(mine), mine.tone, mine.needsYou]).toEqual(["Selling only — paused by you", "calm", false]);
    const auto = s(run({ status: "paused" }), ov(beat({ state: "managing" }), { halts_today: [{ kind: "three_stops", reason: "3 stops", ts: ago(OPEN, 60) }] }));
    expect(auto.reason).toMatch(/three daily stops/);
    expect(auto.needsYou).toBe(true);
  });
  it("a pending flatten or new run", () => {
    expect(line(ov(beat({ state: "managing" }), { pending_commands: [{ kind: "flatten_and_stop", ts: ago(OPEN, 60), payload: {} }] })))
      .toBe("Selling only — selling everything, as you asked");
    expect(line(ov(beat({ state: "managing" }), { pending_commands: [{ kind: "new_run", ts: ago(OPEN, 60), payload: {} }] })))
      .toBe("Selling only — selling the old run for the new one");
  });
  // #607 QA: a calm reason (paused by you, a pending flatten or new run) must never hide a red one.
  describe("a red state wins over a calm reason", () => {
    const bad = { state: "managing", account_clean: false, reconcile: { ok: false } };
    const flatten = { pending_commands: [{ kind: "flatten_and_stop", ts: ago(OPEN, 60), payload: {} }] };
    it("paused by you, with account_clean false and reconcile not ok: the account problem, red", () => {
      const x = s(run({ status: "paused" }), ov(beat(bad)));
      expect([x.reason, x.tone, x.needsYou]).toEqual(["account holds positions or orders kaibo didn't place", "red", true]);
      const y = s(run({ status: "paused" }), ov(beat({ state: "managing", reconcile: { ok: false } })));
      expect([tradingLine(y), y.tone]).toEqual(["Selling only — books and broker disagree", "red"]);
    });
    it("a pending flatten_and_stop with the same flags: red, not 'selling everything, as you asked'", () => {
      const x = s(run(), ov(beat(bad), flatten));
      expect([x.reason, x.tone]).toEqual(["account holds positions or orders kaibo didn't place", "red"]);
      const y = s(run(), ov(beat({ state: "managing", reconcile: { ok: false } }), { pending_commands: [{ kind: "new_run", ts: ago(OPEN, 60), payload: {} }] }));
      expect([y.reason, y.tone]).toEqual(["books and broker disagree", "red"]);
    });
    it("an open halt or `halted` on a paused run, or under a pending flatten: the halt, red", () => {
      const halt = { halts_today: [{ kind: "daily_stop", reason: "day -2%", ts: ago(OPEN, 60) }] };
      expect(s(run({ status: "paused" }), ov(beat({ state: "managing" }), halt)).tone).toBe("red");
      expect(s(run(), ov(beat({ state: "managing" }), { ...halt, ...flatten })).tone).toBe("red");
      expect(s(run({ status: "paused" }), ov(beat({ state: "managing", halted: true }))).reason).toBe("halt: daily stop reached");
    });
    it("clock skew (amber) also wins over a calm pause or flatten", () => {
      const skew = [ev("clock_skew", ago(OPEN, 30), { state: "skewed" })];
      const x = s(run({ status: "paused" }), ov(beat({ state: "managing" })), skew);
      expect([x.reason, x.tone]).toEqual(["the engine's clock and the broker's disagree", "warn"]);
      expect(s(run(), ov(beat({ state: "managing" }), flatten), skew).tone).toBe("warn");
    });
    it("the three-stops halt that paused the run keeps its own words, but a red flag still wins over it", () => {
      const three = { halts_today: [{ kind: "three_stops", reason: "3 stops", ts: ago(OPEN, 60) }] };
      expect(s(run({ status: "paused" }), ov(beat({ state: "managing", halted: true }), three)).reason).toMatch(/three daily stops/);
      expect(s(run({ status: "paused" }), ov(beat({ state: "managing", account_clean: false }), three)).tone).toBe("red");
    });
  });
  it("M-2 (#1279): the database stopped answering and the held heartbeat aged past 90 s: connection lost, never off or needs you", () => {
    const o = ov(beat({ state: "trading" }, OPEN, 180));
    const lost = tradingState(run(), o, [], OPEN, true, OPEN - 180_000);
    expect([lost.kind, lost.tone, lost.needsYou]).toEqual(["offline", "warn", false]);
    expect(lost.reason).toMatch(/^connection lost: no answer from kaibo's database since .+ · the engine's state is unknown here, not off$/);
    // the same heartbeat with the database answering is the engine's own silence: not running, as before
    expect(tradingState(run(), o, [], OPEN, true, null).kind).toBe("not_running");
    // a fresh heartbeat in hand still tells the state, failed read or not
    expect(tradingState(run(), ov(beat({ state: "trading" })), [], OPEN, true, OPEN - 10_000).kind).toBe("buying");
  });
  it("a halt today, red; the same halt cleared by a later halt_cleared is not", () => {
    const halt = { kind: "drift", reason: "x", ts: ago(OPEN, 600) };
    const x = s(run(), ov(beat({ state: "managing" }), { halts_today: [halt] }));
    expect([x.kind, x.tone]).toEqual(["selling_only", "red"]);
    expect(x.reason).toMatch(/^halt: /);
    expect(s(run(), ov(beat({ state: "trading" }), { halts_today: [halt] }), [ev("halt_cleared", ago(OPEN, 60), { kind: "drift", why: "ok" })]).kind)
      .toBe("buying");
  });
  it("W4-04 (#1187): an engine_errors halt ends when the engine restarted after it and reports itself active (12 Dec)", () => {
    const halt = { kind: "engine_errors", reason: "three Alpaca 401 answers", ts: ago(OPEN, 600) };
    const start = [ev("engine_stop", ago(OPEN, 590)), ev("engine_start", ago(OPEN, 565))];
    // before the restart, or with no restart at all: the halt holds
    expect(s(run(), ov(beat({ state: "trading" }), { halts_today: [halt] })).kind).toBe("selling_only");
    // restarted, heartbeat newer than the start, trading_state active, no entry block: ended
    expect(s(run(), ov(beat({ state: "trading" }), { halts_today: [halt] }), start).kind).toBe("buying");
    // restarted but the engine itself still reports a block: the halt stays the reason
    expect(s(run(), ov(beat({ state: "trading", ...blocked("halted", "x", "halted") }), { halts_today: [halt] }), start).kind).not.toBe("buying");
    // a halt raised after the latest start is in force
    const later = { ...halt, ts: ago(OPEN, 60) };
    expect(s(run(), ov(beat({ state: "trading" }), { halts_today: [later] }), start).kind).toBe("selling_only");
    // a heartbeat older than the start is not the restarted engine's word
    expect(s(run(), ov(beat({ state: "trading" }, OPEN, 600), { halts_today: [halt] }), [ev("engine_start", ago(OPEN, 30))], OPEN).kind).not.toBe("buying");
  });
  it("the daily stop flag, a dirty account, books that differ, clocks that disagree", () => {
    expect(line(ov(beat({ state: "managing", halted: true })))).toBe("Selling only — halt: daily stop reached");
    expect(line(ov(beat({ state: "managing", account_clean: false })))).toBe("Selling only — account holds positions or orders kaibo didn't place");
    expect(line(ov(beat({ state: "managing", reconcile: { ok: false, diffs: [] } })))).toBe("Selling only — books and broker disagree");
    expect(line(ov(beat({ state: "managing" })), run(), [ev("clock_skew", ago(OPEN, 60), { state: "skewed", seconds: 30 })]))
      .toBe("Selling only — the engine's clock and the broker's disagree");
    expect(line(ov(beat({ state: "trading" })), run(), [ev("clock_skew", ago(OPEN, 120), { state: "skewed", seconds: 30 }),
      ev("clock_skew", ago(OPEN, 60), { state: "ok" })])).toBe("Buying — nothing blocks new buys");
  });
});

describe("Stopped", () => {
  it("journal damaged: red, needs you, in market hours and at night", () => {
    const e = [ev("engine_start", ago(OPEN, 3600)), ev("engine_error", ago(OPEN, 600), { error: "JournalCorrupt: journal entry 4711 fails its checksum" }),
      ev("engine_stop", ago(OPEN, 590))];
    const stopped = beat({ state: "stopped" }, OPEN, 590);
    for (const now of [OPEN, NIGHT]) {
      const x = s(run(), ov(stopped), e, now);
      expect(tradingLine(x)).toBe(`Stopped — ${JOURNAL_REASON}`);
      expect([x.tone, x.needsYou, x.journal]).toEqual(["red", true, true]);
    }
  });
  it("a start after the damage ends it; another engine error after it too", () => {
    const bad = ev("engine_error", ago(OPEN, 600), { error: "JournalCorrupt: x" });
    expect(journalDamaged([bad, ev("engine_start", ago(OPEN, 60))])).toBe(false);
    expect(journalDamaged([bad, ev("engine_error", ago(OPEN, 60), { error: "TimeoutError" })])).toBe(false);
    expect(journalDamaged([ev("engine_error", ago(OPEN, 60), { error: "TimeoutError" })])).toBe(false);
    expect(journalDamaged([bad], beat({ state: "trading" }, OPEN, 5))).toBe(false); // live again
    expect(journalDamaged([bad], beat({ state: "stopped" }, OPEN, 5))).toBe(true);
    expect(journalDamaged(undefined)).toBe(false);
  });
  it("the run ended: by you, or with its own reason", () => {
    expect(tradingLine(s(run({ status: "stopped", end_reason: "stopped by user" }), ov(null)))).toBe("Stopped — stopped by you");
    expect(tradingLine(s(run({ status: "ended", end_reason: "book stop line reached" }), ov(null)))).toBe("Stopped — book stop line reached");
    expect(tradingLine(s(run({ status: "ended" }), ov(null)))).toBe("Stopped — the run has ended");
  });
});

describe("Not running", () => {
  it("in market hours: amber, needs you, the reason is not reported", () => {
    const x = s(run(), ov(beat({ state: "trading" }, OPEN, 600)));
    expect(tradingLine(x)).toBe(`Not running — ${UNKNOWN} · market open`);
    expect([x.tone, x.needsYou]).toEqual(["warn", true]);
    expect(s(run(), ov(null)).reason).toBe("never connected · market open");
  });
  it("at night: calm, and it says that it must run before the open", () => {
    const x = s(run(), ov(beat({ state: "stopped" }, NIGHT, 3600)), [], NIGHT);
    expect(x.kind).toBe("not_running");
    expect(x.reason).toBe("market closed · must run before the next open");
    expect([x.tone, x.needsYou]).toEqual(["calm", false]);
  });
});

describe("the market's session, for the phones' compact line (27 Nov 2026)", () => {
  it.each([
    ["2026-11-23", "03:59", "closed"], ["2026-11-23", "04:00", "pre_market"], ["2026-11-23", "09:29", "pre_market"],
    ["2026-11-23", "09:30", "open"], ["2026-11-23", "15:59", "open"], ["2026-11-23", "16:00", "after_hours"],
    ["2026-11-23", "19:59", "after_hours"], ["2026-11-23", "20:00", "closed"],
    // Thanksgiving, then the 13:00 early close the day after
    ["2026-11-26", "11:00", "holiday"], ["2026-11-27", "08:00", "pre_market"], ["2026-11-27", "12:59", "early_close"],
    ["2026-11-27", "13:00", "after_hours"], ["2026-11-27", "17:00", "closed"],
    ["2026-11-28", "11:00", "closed"], ["2026-11-29", "11:00", "closed"], // the weekend
  ])("%s %s ET is %s", (d, hm, want) => {
    expect(marketSession(ny(d, hm))).toBe(want);
  });
  it("a heartbeat that says closed, with its next open ahead, wins over the table in session hours", () => {
    const now = ny("2026-11-23", "11:00");
    expect(marketSession(now, { detail: { state: "market_closed", next_open: new Date(now + 86_400_000).toISOString() } })).toBe("closed");
    expect(marketSession(now, { detail: { state: "market_closed", next_open: new Date(now - 60_000).toISOString() } })).toBe("open");
  });
  it("every session has a short label, and the compact line is the state and the session", () => {
    expect(MARKET_SHORT).toEqual({ pre_market: "Pre-market", open: "Open", early_close: "Early close", after_hours: "After hours",
      closed: "market closed", holiday: "Holiday" });
    const late = Date.parse("2026-11-24T02:30:00Z"); // Mon 21:30 ET
    const h = s(run(), ov(beat({ state: "market_closed" }, late)), undefined, late);
    expect(tradingLine(h)).toBe("Running — market closed");
    expect(shortLine(h, marketSession(late))).toBe("Running · market closed");
    const sell = s(run({ status: "paused" }), ov(beat({ state: "managing" })));
    expect(shortLine(sell, "after_hours")).toBe("Selling only · After hours");
    expect(shortLine(sell, "after_hours", "tiny")).toBe("Sell only · After hours");
    expect(shortLine(sell, "after_hours", "tinier")).toBe("Sell only · After");
    expect(shortLine(h, "closed", "tinier")).toBe("Running"); // #1336 a: no bare "Closed" at 380 px and under
    expect(MARKET_TINY).toEqual({ pre_market: "Pre", open: "Open", early_close: "Early", after_hours: "After", closed: "", holiday: "Holiday" });
    expect(LABEL_TINY).toEqual({ buying: "Buying", running: "Running", holding: "Holding", selling_only: "Sell only", stopped: "Stopped", not_running: "Off", heads_up: "Heads up",
      offline: "Offline", unknown: "Unknown", unsure: "Not known" });
  });
});
