// @vitest-environment jsdom
// Audit loop, round 46, R46-WEB-1: a run that its own end line ended after the decision sends nothing of it, though the run's row stays
// "running". Activity says so (the push: tests/test_notifications_run_0124_sql.py, migration 0134).
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import type { Overview, Run } from "./lib/api";
import { Tape } from "./pages/Activity";
import { Positions } from "./pages/Positions";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";
import { EVENING, PLAN23 } from "./testkit.auditloop23";

vi.mock("./lib/api", async () => ({ ...(await import("./pages/testkit-api")), optionalRpc: async () => null }));
beforeEach(() => { reducedMotionOn(); localStorage.clear(); vi.useFakeTimers({ toFake: ["Date"], now: new Date(EVENING) }); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const draw = async (el: React.ReactElement, book: string, of = 7, plan: object = PLAN23()) => {
  const run = paperRun({ id: 7, status: "running" }), detail = { run_id: of, multi_day: { book, strategies: [] } };
  const o = { ...emptyOverview(run), heartbeat: [{ process: "engine", ts: EVENING, detail }], pending_commands: [] } as unknown as Overview;
  await mount(el, { ctx: ctxFor(run as Run, { overview: o }), seeds: [{ key: ["md-plan", 7], data: plan }, { key: ["md-sold", 7, 50], data: [] },
    { key: ["tape", 7], data: { pages: [[]], pageParams: [undefined] } }, { key: ["health"], data: { events: [] } }] });
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
};

it("Activity: the decision of a run that has ended names no orders", async () => {
  await draw(<Tape />, "ended");
  expect(page()).toContain("The run has ended · no buys"); expect(page()).not.toMatch(/may buy|NEE/);
  await unmount(); await draw(<Tape />, "ended", 8); // another run's check-in
  expect(page()).toContain("may buy NEE");
  await unmount(); await draw(<Tape />, "active");
  expect(page()).toContain("may buy NEE");
});
it("Portfolio: a buy of the plan is not sent", async () => {
  const plan = PLAN23({ orders: [{ symbol: "NEE", shares_now: 0, shares_target: 3, action: "buy", state: "planned" }] }), not = /not sent so far: the run is paused or has ended/;
  await draw(<Positions />, "ended", 7, plan);
  expect(page()).toMatch(not);
  await unmount(); await draw(<Positions />, "active", 7, plan);
  expect(page()).toContain("NEE"); expect(page()).not.toMatch(not);
});
