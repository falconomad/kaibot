// Third audit, W-3: the engine's own report about buying (heartbeat `trading_state`, `entry_block`, `entry_block_why`)
// in plain words. The codes here are engine/state.py BLOCK_CODES; the data checks are ingest/entry_checks.py REASONS.
import { describe, expect, it } from "vitest";
import stateSrc from "../../../../src/kaibot/engine/state.py?raw";
import checksSrc from "../../../../src/kaibot/ingest/entry_checks.py?raw";
import { blockDetail } from "./blockdetail";
import { BLOCK_CODES, blockWords, engineBlock } from "./entryblock";

const hb = (code: string | null, why: string | null = null, state = code === null || code === "market_filter_off" ? "active" : "reducing_only") =>
  ({ state: "trading", trading_state: state, entry_block: code, entry_block_why: why });

describe("reading the heartbeat", () => {
  it("nothing blocks only when the engine says so: active, with entry_block null", () => {
    expect(engineBlock(hb(null))).toEqual({ state: "active", reported: true, code: null, check: null });
    expect(blockWords(engineBlock(hb(null)))).toBeNull();
  });
  it("a missing key is 'not reported', never 'nothing blocks'", () => {
    // engine/core.py trading_detail leaves an unreadable part out (tests/unit/test_trading_gate.py)
    expect(engineBlock({ trading_state: "active" })).toEqual({ state: "active", reported: false, code: null, check: null });
    expect(engineBlock({ state: "trading" })).toEqual({ state: null, reported: false, code: null, check: null });
    expect(engineBlock(null).reported).toBe(false);
    expect(engineBlock({ trading_state: "sideways", entry_block: null }).state).toBeNull();
  });
  it("a code with the engine's words: the code decides, the words are never shown", () => {
    const b = engineBlock(hb("data_check", "data check benchmark_bar_missing SPY: no daily bar for 2026-11-24"));
    expect(b).toEqual({ state: "reducing_only", reported: true, code: "data_check", check: "benchmark_bar_missing" });
    expect(blockWords(b)).toBe("daily prices failed a check");
    expect(blockDetail(b)).toBe("The check that failed: SPY's daily price for the last session has not arrived. New buys are blocked until the daily prices pass their check again. "
      + "Sales still go out. The block ends by itself once the prices are right.");
  });
  it("a data check this page does not know keeps the general words", () => {
    const b = engineBlock(hb("data_check", "data check spy_late: SPY's bar is late"));
    expect([b.code, b.check]).toEqual(["data_check", null]);
    expect(blockDetail(b)).toMatch(/^New buys are blocked until the daily prices pass their check again\./);
  });
  it("the market filter is reported while the engine itself is active", () => {
    const b = engineBlock(hb("market_filter_off", "market filter off: trend_momentum (read at the close before 2026-11-24): carried buys on hold"));
    expect([b.state, b.code]).toEqual(["active", "market_filter_off"]);
    expect(blockWords(b)).toBe("the market was weak at the last check");
    expect(blockDetail(b)).toBe("The market was weak at the last check (most often: SPY was below its 200-day average), so for now the rule buys nothing new, and buys left over from the last plan wait. It is checked again before the rule buys again. Sales still go out.");
  });
  it("an unknown code, 'reducing only' or 'halted' with no code, and the older shapes: blocked, reason not known here", () => {
    for (const d of [hb("solar_flare", "solar_flare: x"), { trading_state: "reducing_only" }, { trading_state: "halted" }, { entry_block: "lease unverified" },
      { trading_state: { state: "reducing_only", why: "daily stop" } }]) {
      const b = engineBlock(d);
      expect(b.code, JSON.stringify(d)).toBe("unknown");
      expect(blockWords(b)).toBe("buys blocked, reason not known here");
      expect(blockDetail(b)).toMatch(/gave a reason this page has no words for/);
    }
    expect(engineBlock({ entry_block: [{ code: "data_check", text: "data check daily_bar_stale XOM: x" }] })).toMatchObject({ code: "data_check", check: "daily_bar_stale" });
    expect(engineBlock({ entry_block: [] })).toMatchObject({ reported: true, code: null });
  });
});

describe("every reason has plain words", () => {
  const tuple = (src: string, name: string) => [...(new RegExp(`${name} = \\(([^)]*)\\)`).exec(src)?.[1] ?? "").matchAll(/"([a-z_]+)"/g)].map((m) => m[1]);
  it("the page knows exactly the engine's block codes (engine/state.py BLOCK_CODES)", () => {
    const engine = tuple(stateSrc, "BLOCK_CODES");
    expect(engine.length).toBeGreaterThan(10);
    expect([...BLOCK_CODES].sort()).toEqual([...engine].sort());
  });
  it("and every daily-data check of the engine (ingest/entry_checks.py REASONS)", () => {
    const reasons = [...checksSrc.matchAll(/Reason\("([a-z_]+)"/g)].map((m) => m[1]);
    expect(reasons.length).toBeGreaterThanOrEqual(7);
    for (const r of reasons) {
      const b = engineBlock(hb("data_check", `data check ${r} XOM: detail`));
      expect(b.check, r).toBe(r);
      expect(blockDetail(b), r).toMatch(/^The check that failed: [a-zA-Z]/);
    }
  });
  it("no words carry a code: no underscore, none of the engine's text, a lowercase start so they follow a dash", () => {
    for (const code of [...BLOCK_CODES, "who_knows"]) {
      const b = engineBlock(hb(code, `${code}: engine text 4711`));
      const words = blockWords(b)!, more = blockDetail(b);
      expect(words, code).toMatch(/^[a-z]/);
      for (const t of [words, more ?? ""]) {
        expect(t, code).not.toMatch(/_|4711|engine text/);
      }
      if (code.includes("_")) expect(`${words} ${more}`, code).not.toContain(code);
    }
  });
});
