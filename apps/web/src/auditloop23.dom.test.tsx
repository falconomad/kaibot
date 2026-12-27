// @vitest-environment jsdom
// Audit loop, round 23, R23-APP-1: a plan names no buy while everything is to be sold (the phones':
// apps/mobile/src/__tests__/auditloop23.test.tsx; the push: tests/test_audit_loop_23_0131_sql.py).
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import { sheetOf, viewOf } from "./lib/activityview";
import type { Overview, Run } from "./lib/api";
import { parsePlan, rowTag } from "./lib/multiday";
import { planNotes } from "./lib/planlate";
import { withStop } from "./lib/planwords";
import { nextClose } from "./lib/portfolioview";
import { Tape } from "./pages/Activity";
import { chartGeometry } from "../../../packages/shared/src/chart";
import { PotChart } from "./components/PotChart";
import { Positions } from "./pages/Positions";
import { Rule } from "./pages/Rule";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";
import { DUE, EVENING, PLAN23, SAID } from "./testkit.auditloop23";

vi.mock("./lib/api", async () => ({ ...(await import("./pages/testkit-api")), optionalRpc: async () => null }));
beforeEach(() => { reducedMotionOn(); localStorage.clear(); vi.useFakeTimers({ toFake: ["Date"], now: new Date(EVENING) }); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const made = (status: string, pending: readonly string[], over: object = {}, now = EVENING) => withStop(parsePlan(PLAN23(over)), { status } as Run, pending.map((kind) => ({ kind })), new Date(now))[0];
const row = (p: ReturnType<typeof made>) => ({ kind: "plan" as const, p, ts: p.decidedAt! });
const draw = async (el: React.ReactElement, status: string, pending: readonly string[]) => {
  const run = paperRun({ id: 7, status }), o = { ...emptyOverview(run), heartbeat: [{ process: "engine", ts: EVENING, detail: DUE }], pending_commands: pending.map((kind) => ({ kind, ts: EVENING, payload: {} })) } as unknown as Overview;
  await mount(el, { ctx: ctxFor(run as Run, { overview: o }), seeds: [{ key: ["md-plan", 7], data: PLAN23() }, { key: ["md-sold", 7, 50], data: [] }, { key: ["tape", 7], data: { pages: [[]], pageParams: [undefined] } }, { key: ["health"], data: { now: EVENING, events: [], heartbeat: [], halts: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } }, { key: ["runProfile", 7], data: { run_id: 7, profile: null } }] });
  await settle();
};

it.each(SAID)("the evening's decision, %s", async (_what, status, pending, line, sheet, never) => {
  const p = made(status, pending), said = sheetOf(row(p), new Date(EVENING)).text.map((t) => t.t).join(" ");
  expect(viewOf(row(p)).line).toBe(line); expect(said).toContain(sheet); if (never) expect(`${line} ${said}`).not.toMatch(never);
  await draw(<Tape />, status, pending);
  expect(page()).toContain(line.charAt(0).toUpperCase() + line.slice(1));
});
it("a decision with no names does not promise to adjust sizes then", () => {
  const none = { sell: [], buy_candidates: [] };
  expect(viewOf(row(made("running", ["flatten_and_stop"], none))).line).toBe("everything is to be sold, as you asked · no buys");
  expect(viewOf(row(made("running", [], none))).line).toBe("nothing to sell or buy · sizes may be adjusted at the close of Wed 30 Dec");
});
it("a command of a later week says nothing about an old plan", () => {
  const later = "2027-01-06T01:00:00Z";
  for (const [status, pending] of [["running", ["flatten_and_stop"]], ["paused", []]] as const) expect(viewOf(row(made(status, pending, {}, later))).line).toBe(viewOf(row(made("running", [], {}, later))).line);
});
it("the plan card: a buy that is not at the broker yet does not go out; one that is stays what it is", () => {
  const orders = [["NEE", 0, 3, "buy", "deferred"], ["KO", 2, 4, "resize", "planned"], ["PFE", 5, 0, "sell", "planned"], ["XOM", 0, 1, "buy", "working"]].map(([symbol, shares_now, shares_target, action, state]) => ({ symbol, shares_now, shares_target, action, state }));
  const now = "2026-12-30T20:51:00Z", tags = (status: string, pending: string[]) => { const p = made(status, pending, { orders }, now); return [nextClose(p.orders.map((o) => ({ ...o, rule: p.rule, fillsAt: p.fillsAt })), [], "2026-12-30", new Date(now)).rows.map((r) => r.tag), rowTag([p], p.rule, "KO", "2026-12-30")]; };
  expect(tags("running", [])).toEqual([["waits for a sale first", "planned", "planned", "waiting for the close"], "Adding 2 tonight"]);
  for (const kind of ["flatten_and_stop", "new_run"]) expect(tags("running", [kind])).toEqual([["not sent so far: the holdings are being sold", "not sent so far: the holdings are being sold", "planned", "waiting for the close"], null]);
  expect(tags("stopped", [])[0]).toEqual(["not sent so far: the run is paused or has ended", "not sent so far: the run is paused or has ended", "planned", "waiting for the close"]);
});
it("a decision taken late does not promise its orders either", () => {
  const late = { decided_at: "2026-12-30T15:01:00Z" }, says = (status: string, pending: string[]) => planNotes([made(status, pending, late, "2026-12-30T15:05:00Z")], [], "2026-12-30")[0].text.split("instead. ")[1];
  expect(says("running", [])).toBe("Its orders go out at this close as usual.");
  expect(says("running", ["flatten_and_stop"])).toBe("As it stands no buy goes out at this close: everything is to be sold.");
  expect(says("stopped", [])).toBe("The run has ended, so its orders do not go out.");
  expect(says("paused", [])).toBe("Its sales go out at this close as usual; no buy goes out while the run is paused.");
});
it("Portfolio and the Rule page: the sale is said, and no orders of the plan", async () => {
  for (const kind of ["flatten_and_stop", "new_run"]) {
    await draw(<Rule />, "running", [kind]); expect(page()).toContain(kind === "new_run" ? "The sale of everything, for the new run." : "The sale of everything, as you asked."); expect(page()).not.toContain("any orders go out"); expect(document.querySelector(".rule-next")).toBeNull(); await unmount();
    await draw(<Positions />, "running", [kind]); expect(page()).not.toMatch(/may buy|NEE/i); await unmount();
  }
  await draw(<Rule />, "running", []); expect(page()).toContain("any orders go out"); await unmount();
  await draw(<Rule />, "paused", []); expect(page()).toContain("No new buys while the run is paused; sales still go out.");
});
it.each([["a few cents", 0.3], ["under a dollar", 0.8], ["a few dollars", 3], ["many", 900]])("round 23, remark: the pot chart's axis never repeats a label: %s", async (_what, up) => {
  const data = [0, 0.4, 1].map((f, i) => ({ session: `2026-12-${21 + i}`, pot: 10_000 + up * f, spy: 10_000 - up * f / 2 }));
  await mount(<PotChart data={data as never} start={10_000} views />, {}); await settle();
  for (const view of ["$", "%"]) {
    await act(async () => { [...document.querySelectorAll("button")].find((b) => b.textContent?.trim() === view)?.click(); });
    const labels = [...document.querySelectorAll("text.axis")].map((t) => t.textContent!);
    expect(labels.length).toBeGreaterThan(0); expect(new Set(labels).size, labels.join(" ")).toBe(labels.length);
    const phone = chartGeometry({ data: data as never, start: 10_000, view: view === "$" ? "usd" : "pct", width: 340, height: 170 }).ticks.map((t) => t.label);
    expect(new Set(phone).size, phone.join(" ")).toBe(phone.length);
  }
});
