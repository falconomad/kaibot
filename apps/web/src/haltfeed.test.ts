// #1525 (D6-4, A6-4), web half: the engine heartbeat's `halts` block and the `preopen_shadow_failing` event on Safety.
import { describe, expect, it } from "vitest";
import { haltFeedFrom, haltFeedView, shadowFailing, shadowFailingText } from "./lib/haltfeed";

const block = (o: Record<string, unknown> = {}) => ({ halts: { state: "ok", known: true, why: null, as_of: "2026-11-19T17:39:00+00:00",
  unknown_since: null, unknown_minutes: 0, last_known: "2026-11-19T17:39:30+00:00", skipped: 0, skipped_symbols: [], halted: 3,
  last_read: "2026-11-19T17:39:30+00:00", alarm_after_minutes: 10, ...o } });

describe("the heartbeat's halts block", () => {
  it("no block (an engine before #1726) or a state it does not know: no row", () => {
    expect(haltFeedFrom({})).toBeNull();
    expect(haltFeedFrom(null)).toBeNull();
    expect(haltFeedFrom(block({ state: "weird" }))).toBeNull();
  });
  it("ok: working, when it was read and how many stocks are halted market-wide", () => {
    const v = haltFeedView(haltFeedFrom(block())!, true);
    expect(v.state).toBe("ok");
    expect(v.line).toMatch(/^Working · read .*12:39 ET.* · 3 stocks halted market-wide$/);
  });
  it("unknown: since when, and that orders go ahead without the check; amber, not red", () => {
    const v = haltFeedView(haltFeedFrom(block({ state: "unknown", known: false, why: "the feed is 900 s old (limit 600 s)",
      unknown_since: "2026-11-19T17:33:00+00:00", unknown_minutes: 6.5, last_known: "2026-11-19T17:20:00+00:00" }))!, true);
    expect(v.state).toBe("unknown");
    expect(v.line).toMatch(/^Cannot be read since .*12:33 ET.* \(6 min\) · orders go ahead without this check$/);
    expect(v.body.join(" ")).toContain("Why: the feed is 900 s old (limit 600 s).");
    expect(v.body.join(" ")).toMatch(/Last good read .*12:20 ET/);
  });
  it("alarm: the same words, red, and says it has lasted the alarm's time", () => {
    const v = haltFeedView(haltFeedFrom(block({ state: "alarm", known: false, unknown_since: "2026-11-19T17:20:00+00:00", unknown_minutes: 19 }))!, true);
    expect(v.state).toBe("problem");
    expect(v.body.join(" ")).toContain("This has lasted 10 minutes or more");
  });
  it("idle: outside its hours, calm, with the last good read", () => {
    const v = haltFeedView(haltFeedFrom(block({ state: "idle" }))!, true);
    expect(v.state).toBe("asleep");
    expect(v.line).toMatch(/^Not in use now \(outside its hours\) · last good read/);
  });
  it("skipped symbols are named, at most ten, the count always complete", () => {
    const syms = Array.from({ length: 10 }, (_, i) => `X${i}.PR`);
    const v = haltFeedView(haltFeedFrom(block({ skipped: 14, skipped_symbols: syms }))!, true);
    expect(v.body.join(" ")).toContain("14 items in the list were skipped");
    expect(v.body.join(" ")).toContain("X9.PR, …)");
  });
  it("the engine is not running: the block says nothing about now", () => {
    const v = haltFeedView(haltFeedFrom(block({ state: "ok" }))!, false);
    expect(v.state).toBe("asleep");
    expect(v.line).toMatch(/^Not known now: .* is not running · last good read/);
  });
});

describe("the news check failing (preopen_shadow_failing)", () => {
  const fail = (ts: string, session: string, n = 3) => ({ type: "preopen_shadow_failing", ts, payload: { strategy: "trend_momentum", session, failures_in_a_row: n, error: "timeout", alarm: true, mode: "shadow", acted: false } });
  const review = (ts: string, session: string, status = "done") => ({ type: "multi_day_review_shadow", ts, payload: { strategy: "trend_momentum", session, status } });
  it("says how many sessions in a row, and that it changes no trade", () => {
    expect(shadowFailingText(fail("2026-11-19T13:00:00Z", "2026-11-19").payload)).toBe("News check failed 3 sessions in a row (watching only: no effect on trades)");
  });
  it("failing until a later session's review is done", () => {
    expect(shadowFailing([fail("2026-11-19T13:00:00Z", "2026-11-19")])).toHaveLength(1);
    expect(shadowFailing([fail("2026-11-19T13:00:00Z", "2026-11-19"), review("2026-11-20T13:00:00Z", "2026-11-20")])).toHaveLength(0);
    expect(shadowFailing([fail("2026-11-19T13:00:00Z", "2026-11-19"), review("2026-11-20T13:00:00Z", "2026-11-20", "failed")])).toHaveLength(1);
  });
});
