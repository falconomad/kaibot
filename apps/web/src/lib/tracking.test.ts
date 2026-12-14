import { describe, expect, it } from "vitest";
import { ageText, compared, gapText, hasTracking, parseTracking, trackingCurve, verdictText } from "./tracking";

// kb_tracking's answer for the report of 4 Dec 2026 (migration 0078), shortened to three sessions
const RAW = {
  run_id: 1, rule: "trend_momentum", computed_at: "2026-12-04T00:00:00+00:00", tolerance_bp: 10, rolling_sessions: 20,
  breach_sessions: 10, verdict: "not_judged", reason: "3 of 20 sessions so far since the stock list changed.", longest_breach: 0,
  compared: 3, newer_sessions: 5, first: "2026-12-01", last: "2026-12-04", mean_abs_bp: 70.79,
  sessions: [
    { session: "2026-12-04", live_ret: 0.00088, replay_ret: 0.009488, diff_bp: -86.08, mad_bp: null, segment: 2, targets_match: null, cause: null },
    { session: "2026-12-01", live_ret: -0.00117, replay_ret: -0.005655, diff_bp: 44.85, mad_bp: null, segment: 2, targets_match: false, cause: null },
    { session: "2026-12-03", live_ret: 0.006449, replay_ret: -0.001695, diff_bp: 81.44, mad_bp: null, segment: 2, targets_match: null, cause: null },
    { session: "bad" },
  ],
};

describe("parseTracking (#1363)", () => {
  it("reads the answer, oldest session first, and drops a row it cannot read", () => {
    const t = parseTracking(RAW)!;
    expect(t.sessions.map((s) => s.session)).toEqual(["2026-12-01", "2026-12-03", "2026-12-04"]);
    expect(t.sessions[0]).toEqual({ session: "2026-12-01", live: -0.00117, replay: -0.005655, diffBp: 44.85, madBp: null, segment: 2, targetsMatch: false });
    expect([t.verdict, t.newer, t.meanAbsBp, t.toleranceBp]).toEqual(["not_judged", 5, 70.79, 10]);
    expect(hasTracking(t)).toBe(true);
  });
  it("no report, not applied or nonsense: nothing to show", () => {
    expect(hasTracking(parseTracking(null))).toBe(false);
    expect(hasTracking(parseTracking({ verdict: "no_data", sessions: [] }))).toBe(false);
    expect(parseTracking({ verdict: "maybe", sessions: [] })!.verdict).toBe("no_data");
    // a session without a replay return is not a compared one
    expect(compared(parseTracking({ verdict: "not_judged", sessions: [{ session: "2026-12-02", live_ret: 0.01, replay_ret: null }] }))).toEqual([]);
  });
});

describe("the words", () => {
  const t = parseTracking(RAW)!;
  it("verdict, gap and the page's age", () => {
    expect(verdictText(t)).toBe("Not judged yet.");
    expect(verdictText({ ...t, verdict: "tracking" })).toBe("Live trading is tracking the test.");
    expect(verdictText({ ...t, verdict: "not_tracking" })).toBe("Live trading is not tracking the test.");
    expect(gapText(t)).toBe("Average gap 70.8 bp a session over 3 sessions (allowed: 10 bp).");
    expect(ageText(t, new Date("2026-12-11T12:00:00Z"))).toEqual({ stale: false, text: "From the report of Fri 4 Dec. 5 later sessions wait for the next weekly report." });
    expect(ageText({ ...t, newer: 1 }, new Date("2026-12-14T12:00:00Z"))).toEqual({ stale: true, text: "From the report of Fri 4 Dec, 10 days old. 1 later session waits for the next weekly report." });
  });
});

describe("trackingCurve (#1291)", () => {
  it("compounds both sides from the same start; a session not compared keeps both lines; the band widens by the tolerance", () => {
    const t = parseTracking({ ...RAW, sessions: [
      { session: "2026-12-01", live_ret: 0.01, replay_ret: 0.02 },
      { session: "2026-12-02", live_ret: null, replay_ret: null },
      { session: "2026-12-03", live_ret: -0.01, replay_ret: 0 }] })!;
    const { curve, band } = trackingCurve(t, 1000);
    expect(curve.map((c) => [c.session, Math.round(c.pot * 100) / 100, Math.round(c.spy * 100) / 100])).toEqual([
      ["2026-12-01", 1010, 1020], ["2026-12-02", 1010, 1020], ["2026-12-03", 999.9, 1020]]);
    expect(band[0].hi).toBeCloseTo(1020 * 1.001, 6);
    expect(band[2].lo).toBeCloseTo(1020 * 0.999 ** 2, 6);
  });
});
