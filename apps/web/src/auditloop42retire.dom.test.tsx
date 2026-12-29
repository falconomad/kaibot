// @vitest-environment jsdom
// Audit round 42: "Retire the rule" pressed on the website, the sheet closed while the answer is on its way, then the server refuses.
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import { ctxFor, paperRun } from "./pages/testkit";
import type { StoredRule } from "./lib/rules";
const db = vi.hoisted(() => ({ n: 0, no: null as null | ((e: unknown) => void) }));
vi.mock("./lib/api", async () => ({ ...(await import("./pages/testkit-api")) }));
vi.mock("./lib/rulesApi", async (orig) => ({ ...(await orig<object>()), retire: () => { db.n++; return new Promise((_r, no) => { db.no = no; }); } }));
import { RuleResult } from "./pages/RuleScreen";
const rule = { id: "7", name: "Quality dip", state: "did_not_pass", fields: { universe: "sp500", signals: ["mom_12_1"], holds: { top: 30, keep: 54 }, cadence: { every: "week", day: "tue" }, filter: "none" }, readback: [], ideaNo: 2, frozenAt: "2026-12-12T20:00:00Z", result: null, experiment: null } as unknown as StoredRule;
const wait = (ms: number) => act(async () => { await new Promise((r) => setTimeout(r, ms)); });
const b = (t: string) => [...document.querySelectorAll("button")].find((x) => (x.textContent ?? "").trim().startsWith(t))!;
beforeEach(() => { reducedMotionOn(); db.n = 0; }); afterEach(async () => { await unmount(); });
it("closed while under way, refused after: the owner is told", async () => {
  await mount(<RuleResult rule={rule} />, { ctx: ctxFor(paperRun({ level: "balanced" })) }); await wait(20);
  await act(async () => { b("Retire…").click(); }); await wait(20);
  await act(async () => { b("Retire the rule").click(); }); await wait(20);
  await act(async () => { b("Keep it").click(); }); await wait(300);
  await act(async () => { db.no!(Object.assign(new Error("a rule in its test cannot be retired"), { code: "55000" })); }); await wait(50);
  expect(document.body.textContent).toMatch(/Not done/);
  expect(db.n).toBe(1);
});
