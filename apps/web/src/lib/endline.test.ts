// S7-10 (#1650): one end line per run, the engine's own first; never the retired day rules' 8%.
import { describe, expect, it } from "vitest";
import { meterLimits, runEnd, runEndLine } from "./endline";

const exp = (level: string, retire: number) => ({ strategy: "trend_momentum", label: "Experiment: failed the ten-year test", evidence: "failed_gate_b",
  experiment: true, real_money: false, level, max_exposure_pct: 60, retire_drawdown_pct: retire });
const run = { id: 7, level: "balanced" as const, kind: "paper" };

describe("runEndLine", () => {
  it("the engine's book line wins", () => {
    const d = { experiments: [exp("balanced", 21)], multi_day: { book_line: { run_id: 7, equity: 9800, peak: 10000, drawdown_pct: 2, end_pct: 19.5 } } };
    expect(runEndLine(d, run)).toMatchObject({ pct: 19.5, source: "book" });
  });
  it("a book line for another run is not this run's", () => {
    const d = { experiments: [exp("balanced", 21)], multi_day: { book_line: { run_id: 8, equity: 9800, peak: 10000, drawdown_pct: 2, end_pct: 19.5 } } };
    expect(runEndLine(d, run)).toMatchObject({ pct: 21, source: "experiment" });
  });
  it("then the experiment line at the run's level, not another level's", () => {
    const d = { experiments: [exp("aggressive", 27), exp("balanced", 21)] };
    expect(runEndLine(d, run)).toMatchObject({ pct: 21, source: "experiment" });
    expect(runEndLine(d, run, "aggressive")).toMatchObject({ pct: 27, source: "experiment" });
  });
  it("then the level's book line; never the retired day rules' run drawdown", () => {
    expect(runEndLine(null, run)).toMatchObject({ pct: 21, source: "level" });
    expect(runEndLine({ experiments: [exp("aggressive", 27)] }, run)).toMatchObject({ pct: 21, source: "level" });
    expect(runEndLine(null, { id: 1, level: "conservative" })?.pct).toBe(13);
    for (const lv of ["conservative", "balanced", "aggressive"] as const) expect([4, 8, 12]).not.toContain(runEndLine(null, { id: 1, level: lv })?.pct);
  });
  it("no level and nothing from the engine: unknown", () => {
    expect(runEndLine(null, { id: 1, level: null })).toBeNull();
  });
  it("a replay has no book line of its own", () => {
    const d = { multi_day: { book_line: { run_id: 7, equity: 9800, peak: 10000, drawdown_pct: 2, end_pct: 19.5 } } };
    expect(runEndLine(d, { ...run, kind: "replay" })).toMatchObject({ pct: 21, source: "level" });
  });
});

describe("one end line on every screen (S7-10)", () => {
  const beat = (detail: unknown) => ({ heartbeat: [{ process: "engine", detail }], segments: [] });
  const r = { id: 7, level: "aggressive" as const, kind: "paper", status: "running", amount_usd: 10000 } as never;
  it("without the engine's book line the meter ends where the chart, Results and Rule end: not at the retired 12%", () => {
    const o = beat({ experiments: [exp("aggressive", 27)] });
    expect(runEnd(o, r)?.pct).toBe(27);
    expect(meterLimits(o, r, 0.6)).toEqual({ dayStop: 3, runDd: 27, dd: 0.6, book: true });
    expect(meterLimits(beat(null), r, 0.6)?.runDd).toBe(27);
  });
  it("with the book line, the engine's own fall and end", () => {
    const o = beat({ multi_day: { book_line: { run_id: 7, equity: 9700, peak: 10000, drawdown_pct: 3, end_pct: 26 } } });
    expect(meterLimits(o, r, 0.6)).toEqual({ dayStop: 3, runDd: 26, dd: 3, book: true });
  });
  it("the level the run is at today (its segments) decides", () => {
    const o = { ...beat(null), segments: [{ level: "conservative" as const, from_session: "2026-01-02" }] };
    expect(runEnd(o, r)?.pct).toBe(13);
  });
});
