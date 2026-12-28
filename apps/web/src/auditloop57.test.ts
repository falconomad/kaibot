// Audit loop, round 57: an ended run does not carry the label of the run in progress (R57-WEB-1), and a Custom rule's own limits stand
// beside its label (R57-PHONE-2).
import { describe, expect, it } from "vitest";
import { experimentsFrom, runExperiments } from "./lib/experiment";
import type { Heartbeat, Run } from "./lib/api";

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
});
