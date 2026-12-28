// Audit loop, round 57: an ended run does not carry the label of the run in progress (R57-WEB-1), and a Custom rule's own limits stand
// beside its label (R57-PHONE-2).
import { describe, expect, it } from "vitest";
import { experimentsFrom, runExperiments } from "./lib/experiment";
import { parsePlan } from "./lib/multiday";
import { runEnd } from "./lib/endline";
import { nextAction, shortNext } from "./lib/nextaction";
import { nextDecisionShort } from "./lib/nextdecision";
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

describe("round 64", () => {
  const says = (last: string, iso: string, over: object = {}) => nextAction({ run: { kind: "paper", status: "running" }, detail: { state: "trading", multi_day: { book: "open", rules: { trend_momentum:
    { last_decision: last, next_fill: "2027-01-06", standing: { state: "sent", fill_session: "2026-12-30", short: [] }, ...over } } } }, engine: { live: true, asleep: false }, calendar: null, held: 0, now: Date.parse(iso), tz: "America/New_York" });
  it("R64-WEB-1: a decision day whose prices were late is made up at the next session, not 'not reported'", () => {
    const line = "Next: the decision missed for Wed 6 Jan is made up once its prices are in; any orders go out late, ", bare = (x: string | null) => x?.replace(/ 2027/g, "");
    expect(bare(says("2027-01-06", "2027-01-07T00:30:00Z"))).toBe(`${line}on Thu 7 Jan at 15:50 ET`);
    expect(bare(says("2027-01-06", "2027-01-07T13:30:00Z"))).toBe(`${line}today at 15:50 ET`);
    expect(shortNext(says("2027-01-06", "2027-01-07T00:30:00Z")!)).toBe("Next: missed decision, made up late");
    expect(says("2027-01-05", "2027-01-07T00:30:00Z")).toContain("the engine has not reported them yet");
  });
  it("nothing is promised of a day that comes from a changed rule, or that is too long ago (qa_64 B1, B2)", () => {
    const sent = (fill: string) => ({ standing: { state: "sent", fill_session: fill, short: [] } });
    expect(says("2027-01-07", "2027-01-08T00:30:00Z", { next_fill: "2027-01-07", ...sent("2027-01-06") })).toContain("not reported them yet"); // Wednesday's orders went out, then the day became Thursday
    for (const at of ["2027-01-15T00:30:00Z", "2027-01-15T17:00:00Z", "2027-01-21T00:30:00Z"])
      expect(says("2027-01-14", at, { rhythm: "monthly", next_fill: "2027-01-04", ...sent("2026-12-01") })).toContain("not reported them yet");
    expect(says("2027-01-06", "2027-01-07T17:30:00Z")).toContain("not reported them yet"); // the market is open: the engine has looked again
    expect(says("2027-01-11", "2027-01-12T00:30:00Z")).toContain("made up"); expect(says("2027-01-12", "2027-01-13T00:30:00Z")).toContain("not reported them yet");
  });
  it("R65-WEB-1: a late decision that only buys lists its buys, not the empty plan of the missed day", () => {
    const [p] = parsePlan({ rules: [{ rule: "trend_momentum", decides: true, decided_after_close_of: "2027-01-05", fills_at_close_of: "2027-01-06", orders: [], sell: [], buy_candidates: ["KO", "PG"], note: "no decision" }] });
    expect([p.sized, p.buySoon, p.note]).toEqual([false, ["KO", "PG"], null]);
  });
  it("R66-WEB-1: an order of the week before in the missed day's plan is not the late decision's", () => {
    const of = (decided_at: string) => parsePlan({ rules: [{ rule: "trend_momentum", decides: true, decided_at, decided_after_close_of: "2027-01-05", fills_at_close_of: "2027-01-06", sell: [{ symbol: "ABT", why: "rank" }], buy_candidates: ["PLD"], note: null,
      orders: [{ symbol: "SPG", action: "resize", shares_now: 9, shares_target: 8, state: "planned" }] }] })[0];
    const late = of("2027-01-07T14:31:00+00:00"), usual = of("2027-01-06T00:45:00+00:00"); // the usual one: Tuesday evening in New York
    expect([late.orders, late.sized, late.sellSoon]).toEqual([[], false, ["ABT"]]); expect([usual.orders.map((x) => x.symbol), usual.sized]).toEqual([["SPG"], true]);
  });
  it("R64-PHONE-1: the next decision's day is the viewer's, as its clock", () => {
    const of = (iso: string, tz: string) => nextDecisionShort({ multi_day: { book: "open", rules: { trend_momentum: { next_fill: "2027-01-06", standing: { state: "sent", fill_session: "2026-12-30" } } } } }, Date.parse(iso), tz);
    expect(of("2027-01-05T00:30:00Z", "Asia/Tokyo")).toBe("Wed after 06:00"); expect(of("2027-01-05T15:30:00Z", "Asia/Tokyo")).toBe("Today after 06:00");
    expect(of("2027-01-05T00:30:00Z", "Europe/Berlin")).toBe("Today after 22:00"); expect(of("2027-01-04T17:00:00Z", "Europe/Berlin")).toBe("Tue after 22:00");
    expect(of("2027-01-05T17:00:00Z", "America/Los_Angeles")).toBe("Today after 13:00");
  });
});
