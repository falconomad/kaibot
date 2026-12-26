// W4-04 (#1187): the restarted engine's word ends a halt it no longer holds; nothing else does.
import { describe, expect, it } from "vitest";
import { endedByRestart } from "./haltend";

const HALT = { kind: "engine_errors", ts: "2026-12-12T08:57:40Z" };
const START = [{ type: "engine_stop", ts: "2026-12-12T08:57:50Z" }, { type: "engine_start", ts: "2026-12-12T08:58:15Z" }];
const beat = (detail: Record<string, unknown>, ts = "2026-12-12T13:35:00Z") => ({ ts, detail });
const ACTIVE = { trading_state: "active", entry_block: null };

describe("endedByRestart", () => {
  it("the case of 12 Dec: halt 08:57:40, start 08:58:15, heartbeat active since: ended", () =>
    expect(endedByRestart(HALT, START, beat(ACTIVE))).toBe(true));
  it("no start after the halt, a block reported, no entry_block field, or an old heartbeat: not ended", () => {
    expect(endedByRestart(HALT, [], beat(ACTIVE))).toBe(false);
    expect(endedByRestart(HALT, START, beat({ trading_state: "reducing_only", entry_block: "halted" }))).toBe(false);
    expect(endedByRestart(HALT, START, beat({ trading_state: "active" }))).toBe(false);
    expect(endedByRestart(HALT, START, beat(ACTIVE, "2026-12-12T08:58:00Z"))).toBe(false);
    expect(endedByRestart(HALT, START, null)).toBe(false);
  });
  it("an active engine that only reports a hold of its own, or the market filter, holds no halt: ended", () => {
    for (const entry_block of ["rule_pause", "shorting_on", "account_restricted", "market_filter_off"])
      expect(endedByRestart(HALT, START, beat({ trading_state: "active", entry_block })), entry_block).toBe(true);
    for (const entry_block of ["halted", "daily_stop", "reconcile_difference", "a_new_code"])
      expect(endedByRestart(HALT, START, beat({ trading_state: "active", entry_block })), entry_block).toBe(false);
    expect(endedByRestart(HALT, START, beat({ trading_state: "reducing_only", entry_block: "rule_pause" }))).toBe(false);
  });
  it("planned ends and watchdog notes are not ended by a restart", () => {
    for (const kind of ["book_drawdown", "multi_day_retired", "watchdog", "deadman"])
      expect(endedByRestart({ ...HALT, kind }, START, beat(ACTIVE)), kind).toBe(false);
  });
});
