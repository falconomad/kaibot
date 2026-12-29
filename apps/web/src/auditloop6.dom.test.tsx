// @vitest-environment jsdom
// Audit loop, round 6 (the phones': apps/mobile/src/__tests__/auditloop6.test.tsx).
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import { nextAction, shortNext } from "./lib/nextaction";
import { pct } from "./lib/fmt";
import { Tape } from "./pages/Activity";
import { ctxFor, emptyOverview, paperRun } from "./pages/testkit";

vi.mock("./lib/api", async () => import("./pages/testkit-api"));
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });

// the auditor's runs (round 6, w-1229ev and n-1230mid): decided on Tue 29 Dec, sent on Wed 30 Dec
const plan = (buy: string[], decides = true) => ({ rules: [{ rule: "trend_momentum", decided_after_close_of: "2026-12-29", decided_at: "2026-12-30T03:00:00Z", fills_at_close_of: "2026-12-30", decides, sell: [], buy_candidates: buy, orders: [], skipped: 0, note: "sized at 09:00 ET on the fill session" }] });
it.each([["a stock it may buy", plan(["NEE"]), "Sell none · may buy NEE · orders at the close of Wed 30 Dec"],
  ["nothing", plan([]), "Nothing to sell or buy · sizes may be adjusted at the close of Wed 30 Dec"]])("R6-APP-1: a decision that names %s stands in Activity from the evening it is taken", async (_n, raw, line) => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date("2026-12-30T10:00:00Z") });
  const run = paperRun({ id: 7, status: "running" }), seeds = (p: unknown) => [{ key: ["tape", 7], data: { pages: [[]], pageParams: [undefined] } }, { key: ["md-plan", 7], data: p }, { key: ["health"], data: { events: [], heartbeat: [], pending_commands: [] } }];
  await mount(<Tape />, { ctx: ctxFor(run, { overview: emptyOverview(run) }), path: "/activity", route: "/activity", seeds: seeds(raw) });
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  expect(page()).toContain("Decided: Trend momentum"); expect(page()).toContain(line);
  // an evening on which the rule gave no list is no decision
  await mount(<Tape />, { ctx: ctxFor(run, { overview: emptyOverview(run) }), path: "/activity", route: "/activity", seeds: seeds(plan([], false)) });
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
  expect(page()).not.toContain("Decided:");
});

it("R6-APP-1: Home and Safety do not promise orders for a decision that may need none", () => {
  const text = nextAction({ run: { kind: "paper", status: "running" }, engine: { live: true, asleep: false }, now: Date.parse("2026-12-30T10:00:00Z"), tz: "Europe/Berlin", calendar: null,
    detail: { multi_day: { book: "open", rules: { trend_momentum: { standing: { state: "due", fill_session: "2026-12-30" } } } } } });
  expect(text).toBe("Next: any orders go out today at 15:50 ET (21:50 your time)"); expect(shortNext(text!)).toBe("Next: any orders go out today, 21:50");
});

it("small remark: a move that rounds to zero has no sign", () => {
  expect([pct(0.004), pct(-0.004), pct(-0.04, 1), pct(0.05, 1), pct(-1.2)]).toEqual(["0.00%", "0.00%", "0.0%", "+0.1%", "−1.20%"]);
});
