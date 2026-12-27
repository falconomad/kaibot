// @vitest-environment jsdom
// Audit loop, round 30, R30-APP-1: a buy that a limit holds back is said in Activity, and not promised before the orders (the phones':
// apps/mobile/src/__tests__/auditloop30.test.tsx; the pushes: tests/test_audit_loop_30_0133_sql.py).
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import { rowHas, sheetOf, viewOf } from "./lib/activityview";
import { setYearClock } from "./lib/fmt";
import { parsePlan } from "./lib/multiday";
import { withStop } from "./lib/planwords";
import { Tape } from "./pages/Activity";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";
import { HELD30, SENTENCE, withLimit } from "./testkit.auditloop30";

vi.mock("./lib/api", async () => ({ ...(await import("./pages/testkit-api")), optionalRpc: async () => null }));
beforeEach(() => { reducedMotionOn(); localStorage.clear(); vi.useFakeTimers({ toFake: ["Date"], now: new Date(HELD30[0].now) }); setYearClock(() => new Date()); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });
const row = (raw: unknown) => { const [p] = parsePlan(raw); return { kind: "plan" as const, p, ts: p.decidedAt! }; };
const said = (raw: unknown, now: string) => sheetOf(row(raw), new Date(now)).text.map((t) => t.t).join(" ");

it.each(HELD30.map((c) => [c.name, c] as const))("the decision's row and sheet: %s", async (_n, c) => {
  vi.setSystemTime(new Date(c.now));
  expect(viewOf(row(c.plan)).line).toBe(c.line);
  for (const s of c.sheet) expect(said(c.plan, c.now)).toContain(s);
  if (c.never) expect(`${c.line} ${said(c.plan, c.now)}`).not.toMatch(c.never);
  const run = paperRun({ id: 7 });
  await mount(<Tape />, { ctx: ctxFor(run, { overview: emptyOverview(run) }), seeds: [{ key: ["md-plan", 7], data: c.plan }, { key: ["tape", 7], data: { pages: [[]], pageParams: [undefined] } }] });
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  expect((document.body.textContent ?? "").replace(/\s+/g, " ")).toContain(c.line.charAt(0).toUpperCase() + c.line.slice(1));
});
it.each(SENTENCE)("the sentence of %s", (why, says) => { expect(said(withLimit(why), HELD30[1].now)).toContain(`Not bought: COST. ${says}`); });
it("a paused run and a run to be sold keep their own words beside it", () => {
  const evening = parsePlan(HELD30[0].plan), at = new Date(HELD30[0].now), of = (status: string, pending: { kind: string }[] = []) => { const [p] = withStop(evening, { status } as never, pending, at); return { kind: "plan" as const, p, ts: p.decidedAt! }; };
  expect(viewOf(of("paused")).line).toBe("sell none · no buys as it stands · orders at the close of Wed 13 Jan");
  expect(sheetOf(of("paused"), at).text.map((t) => t.t).join(" ")).not.toContain("Then it may buy");
  expect(viewOf(of("running", [{ kind: "flatten_and_stop" }])).line).toBe("everything is to be sold, as you asked · no buys");
  expect(sheetOf(of("running", [{ kind: "flatten_and_stop" }]), at).text.map((t) => t.t).join(" ")).not.toContain("COST");
});
it("a search for the stock finds the decision that did not buy it", () => { expect(rowHas(row(HELD30[1].plan), "COST")).toBe(true); expect(rowHas(row(HELD30[1].plan), "NEE")).toBe(false); });
