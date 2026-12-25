// @vitest-environment jsdom
// Audit loop, round 4 (the phones': apps/mobile/src/__tests__/auditloop4.test.tsx; the sign-in: mfagate.dom.test.tsx; the
// notifications: push.dom.test.tsx, lib/pushcheck.test.ts).
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { mount, reducedMotionOn, unmount } from "./a11y/dom";
import { ruleFrom } from "./lib/rules";
import { safetyView } from "./lib/safetyview";
import { UNKNOWN_STOPS } from "./lib/stopfacts";
import { paperRun } from "./pages/testkit";
import { RuleResult } from "./pages/RuleScreen";

vi.mock("./lib/api", async () => import("./pages/testkit-api"));
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
beforeEach(() => { reducedMotionOn(); localStorage.clear(); });
afterEach(async () => { await unmount(); vi.useRealTimers(); });

const card = (state: string) => ruleFrom({ rule: { id: 2, name: "Quality dip", state, frozen_at: "2026-12-10T21:30:00Z", fields: {}, test: { state: "could_not_run", idea_no: 2, finished_at: "2026-12-11T12:00:00Z" } }, result: { missing: "prices for CRWV" } })!;
it("R4-APP-4: a rule whose test could not run can be retired, and nothing says that a result is coming or kept", async () => {
  await mount(<RuleResult rule={card("tested")} />, {});
  expect(page()).toContain("The test could not run"); expect(page()).toMatch(/Retire… ?It stays in Retired/);
  expect(page()).not.toMatch(/once its result is in|with its result|Tested /);
  await unmount(); await mount(<RuleResult rule={card("retired")} />, {});
  expect(page()).toContain("Its test could not run. Missing: prices for CRWV.");
  expect(page()).not.toMatch(/kept below|In numbers|Kept unseen|final check|Tested /);
  await unmount(); await mount(<RuleResult rule={{ ...card("frozen"), state: "testing" }} />, {});
  expect(page()).toContain("A rule in its test can be retired once its result is in."); expect(page()).not.toContain("Retire…");
});

it.each([["running", true], ["paused", true], ["scheduled", true], ["stopped", false], ["ended", false], ["halted", false]])("R4-APP-6: a %s run has a decision row: %s", (status, has) => {
  const beat = { process: "engine", ts: new Date().toISOString(), detail: { state: "idle", multi_day: { rules: { trend_momentum: {} } } } };
  const v = safetyView({ h: { now: new Date().toISOString(), heartbeat: [beat], halts: [], events: [], pending_commands: [], deadman: { armed: true, jobs: [], runs: [] } } as never, dm: null, run: paperRun({ status: status as never }), stops: UNKNOWN_STOPS, chip: { live: true, asleep: false, text: "Running", sub: "" } });
  expect(v.decision !== null).toBe(has);
});
