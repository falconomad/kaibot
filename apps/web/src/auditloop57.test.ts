// Audit loop, round 57: an ended run does not carry the label of the run in progress (R57-WEB-1), and a Custom rule's own limits stand
// beside its label (R57-PHONE-2).
import { describe, expect, it } from "vitest";
import { experimentsFrom, runExperiments } from "./lib/experiment";
import { runEnd } from "./lib/endline";
import { homeFacts } from "./lib/statusrows";
import { homeView } from "./lib/homeview";
import type { Heartbeat, Overview, Run } from "./lib/api";

const row = { strategy: "trend_momentum", label: "Custom paper run: not tested", evidence: null, experiment: true, level: "balanced", max_exposure_pct: 60, retire_drawdown_pct: 21 };
const limits = { rule: "trend_momentum", gross_cap_pct: 20, book_line_pct: 8 };
const one = (r: object, l?: object) => experimentsFrom({ experiments: [{ ...row, ...r }], multi_day: l ? { limits: l } : {} })[0];

describe("round 57", () => {
  it("the check-in's label is of a run in progress only", () => {
    const beats = [{ process: "engine", ts: "2027-01-13T17:00:00Z", detail: { experiments: [row] } }] as unknown as Heartbeat[];
    const of = (status: string) => runExperiments({ status } as Pick<Run, "status">, beats).map((e) => e.label);
    for (const s of ["scheduled", "running", "paused"]) expect(of(s)).toEqual([row.label]);
    for (const s of ["ended", "stopped"]) expect(of(s)).toEqual([]);
  });
  it("the running rule's own share and end line, not its level's", () => {
    expect(one({}, limits)).toMatchObject({ capPct: 20, retirePct: 8 });
    expect(one({ strategy: "own_rule", max_exposure_pct: 0, retire_drawdown_pct: null }, { rule: "own_rule", gross_cap_pct: 60, book_line_pct: 21 })).toMatchObject({ capPct: 60, retirePct: 21 });
    expect(one({}, { ...limits, book_line_pct: 100 })).toMatchObject({ capPct: 20, retirePct: null });
  });
  it("another rule's limits, or none sent: the row's", () => {
    for (const l of [{ ...limits, rule: "other" }, { rule: "trend_momentum" }, undefined]) expect(one({}, l)).toMatchObject({ capPct: 60, retirePct: 21 });
  });
  it("R58-WEB-1: the check-in's limits are not those of an ended run or a replay", () => {
    const heartbeat = [{ process: "engine", ts: "2027-01-13T17:00:00Z", detail: { experiments: [row], multi_day: { limits } } }] as unknown as Heartbeat[];
    const end = (over: Partial<Run>) => runEnd({ heartbeat }, { id: 7, kind: "paper", status: "running", level: "balanced", ...over } as Run)?.pct;
    expect(end({})).toBe(8); expect(end({ status: "stopped" as Run["status"] })).toBe(21); expect(end({ kind: "replay", status: "completed" as Run["status"] })).toBe(21);
  });
  it("R58-WEB-1/2: Home names no limits of an ended run that the engine does not give", () => {
    const heartbeat = [{ process: "engine", ts: "2027-01-13T17:00:00Z", detail: { experiments: [row], multi_day: { limits } } }] as unknown as Heartbeat[];
    const view = (status: string) => {
      const run = { id: 7, kind: "paper", status, level: "balanced", amount_usd: 10_000, created_at: "2026-12-01T10:00:00Z", started_on: "2026-12-01" } as unknown as Run;
      const v = homeView({ run, runs: [run], overview: { run, heartbeat, daily: [], halts: [], pending_commands: [], segments: [] } as unknown as Overview, book: undefined, series: undefined, marks: null, stored: false, range: "ALL", watching: true, pricesAt: null });
      return [v.runRule?.capPct ?? null, v.endL?.pct ?? null];
    };
    expect(view("running")).toEqual([20, 8]); expect(view("stopped")).toEqual([null, null]);
  });
  it("R59-WEB-2: the verdict on the rule in progress is not said of an ended run", () => {
    const heartbeat = [{ process: "engine", ts: "2027-01-13T17:00:00Z", detail: { experiments: [{ ...row, label: "Experiment: failed the ten-year test" }] } }] as unknown as Heartbeat[];
    const said = (status: string) => JSON.stringify(homeFacts({ run: { id: 7, kind: "paper", status, level: "balanced" } as unknown as Run,
      overview: { heartbeat, daily: [], halts: [], pending_commands: [], segments: [] } as unknown as Overview, risk: undefined, engineLive: true, book: undefined }));
    expect(said("running")).toContain("ailed the ten-year test"); expect(said("stopped")).not.toContain("ailed the ten-year test");
  });
});
