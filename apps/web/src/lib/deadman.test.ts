// W6-3 (#1577) / B6-1 (#1517): "Last-resort stop: Ready" only when the dead-man can really act.
import { describe, expect, it } from "vitest";
import { readDeadmanState, deadmanCheck, type DeadmanState } from "./deadman";
import type { Health } from "./api";

const NOW = Date.parse("2026-12-17T15:00:00Z");
const ago = (min: number) => new Date(NOW - min * 60_000).toISOString();
const jobs = [{ job: "kaibot_deadman", schedule: "* 13-21 * * 1-5", active: true },
  { job: "kaibot_deadman_watch", schedule: "* * * * *", active: true }];
const health = (over: Partial<Health["deadman"]> = {}): Health["deadman"] =>
  ({ armed: true, jobs, runs: [{ status: "succeeded", message: "1 row", start: ago(1) }], ...over });
const state = (over: Partial<DeadmanState> = {}): DeadmanState => ({
  ready: true, problems: [], keys: { verdict: "ok" }, jobs, active_jobs: 2, expected_jobs: 2,
  runs: [{ job: "kaibot_deadman", status: "succeeded", message: "1 row", start: ago(1) }], ...over });

describe("W6-3: the last-resort stop's dot", () => {
  it("ready with proven keys, both schedules and a recent good run", () => {
    const c = deadmanCheck(health(), state(), () => "14:59", NOW);
    expect(c).toMatchObject({ ok: true, line: "Ready · last check 14:59", keys: "yes, accepted by the broker" });
  });

  it("B6-1: refused keys are not ready, even with both secrets in Vault (armed)", () => {
    const c = deadmanCheck(health(), state({ ready: false, problems: ["the broker refused its paper keys"],
      keys: { verdict: "refused" } }), undefined, NOW);
    expect(c.ok).toBe(false);
    expect(c.line).toBe("Not ready · the broker refused its paper keys");
    expect(c.keys).toBe("no: the broker refused them");
  });

  it("a server answer that says ready but lists a problem is not ready", () => {
    expect(deadmanCheck(health(), state({ problems: ["its last run failed"] }), undefined, NOW).ok).toBe(false);
  });

  it("before migration 0093: never green, and the schedules and last run still count", () => {
    expect(deadmanCheck(health(), null, undefined, NOW)).toMatchObject({ ok: false,
      line: "Not ready · its paper keys are not checked with the broker (migration 0093 not applied)" });
    const off = deadmanCheck(health({ jobs: [{ ...jobs[0], active: false }, jobs[1]] }), null, undefined, NOW);
    expect(off.problems).toContain("its acting schedule is off or missing");
    const failed = deadmanCheck(health({ runs: [{ status: "failed", message: "x", start: ago(1) }] }), null, undefined, NOW);
    expect(failed.problems).toContain("its last run failed");
    const old = deadmanCheck(health({ runs: [{ status: "succeeded", message: "x", start: ago(30) }] }), null, undefined, NOW);
    expect(old.problems).toContain("it has not run in the last 10 minutes");
    expect(deadmanCheck(health({ armed: false, runs: [] }), null, undefined, NOW).problems)
      .toEqual(["no paper keys stored", "it has not run yet"]);
  });

  it("R2-OPS-2: each job by its own newest finished run, and a run in progress is no result", () => {
    const at = (s: number) => new Date(NOW - s * 1000).toISOString();
    const run = (status: string, s: number, job?: string) => ({ ...(job ? { job } : {}), status, message: "x", start: at(s) });
    const problems = (...runs: ReturnType<typeof run>[]) => deadmanCheck(health({ runs }), null, undefined, NOW).problems.slice(1);
    // kb_health's runs name no job: the acting one fails, the alarm one succeeded a second later
    expect(problems(run("succeeded", 0), run("failed", 1), run("succeeded", 60), run("failed", 61))).toEqual(["its last run failed"]);
    expect(problems(run("succeeded", 0), run("succeeded", 1), run("succeeded", 60), run("failed", 61))).toEqual([]);
    expect(problems(run("running", 1), run("starting", 1), run("succeeded", 61), run("succeeded", 62))).toEqual([]);
    expect(problems(run("running", 1))).toEqual(["it has not run yet"]);
    // named runs: a job's own newest one, however long ago the other's is
    expect(problems(run("succeeded", 0, "a_watch"), run("succeeded", 60, "a_watch"), run("failed", 120, "a"))).toEqual(["its last run failed"]);
    // the time beside "Ready" is a finished run's
    expect(deadmanCheck(health(), state({ runs: [run("running", 1, "kaibot_deadman"), run("succeeded", 61, "kaibot_deadman")] }), (x) => x, NOW))
      .toMatchObject({ ok: true, line: `Ready · last check ${at(61)}` });
  });

  it("while kb_deadman_state loads: not green, said as being checked", () => {
    expect(deadmanCheck(health(), undefined, undefined, NOW))
      .toMatchObject({ ok: false, line: "Not ready · its paper keys are being checked with the broker" });
  });

  it("#1933: an answer of another shape is refused, a real one and null pass", () => {
    for (const odd of [{ ok: true, queued: true }, { ready: true, problems: [] }, []]) expect(() => readDeadmanState(odd as never)).toThrow();
    expect(readDeadmanState(null)).toBeNull();
    expect(readDeadmanState(state())).toEqual(state());
  });
});
