// @vitest-environment jsdom
// Audit loop, round 1 (the phones': apps/mobile/src/__tests__/auditloop1.test.tsx).
import { act } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { client, mount, reducedMotionOn, settle, unmount } from "./a11y/dom";
import { RuleExperiment } from "./pages/RuleExperiment";
import { Rules } from "./pages/Rules";

const db = vi.hoisted(() => ({ list: null as unknown, rule: null as unknown, runProfile: null as unknown }));
const said = async (x: unknown) => { if (x instanceof Error) throw x; return x; };
vi.mock("./lib/api", async () => ({ ...(await import("./pages/testkit-api")),
  optionalRpc: (fn: string) => said(fn === "kb_profile_list" ? db.list : fn === "kb_run_profile" ? db.runProfile : null) }));
vi.mock("./lib/rulesRpc", () => ({ rulesRpc: { rule: () => said(db.rule), rules: async () => ({ rules: [], budget: null, menu: null, lists: [], max_rules: 50 }), tickerLists: async () => null } }));
const page = () => (document.body.textContent ?? "").replace(/\s+/g, " ");
const again = () => [...document.querySelectorAll("button")].find((b) => b.textContent === "Try again");
const LOST = new Error("statement timeout");

beforeEach(() => { reducedMotionOn(); localStorage.clear(); Object.assign(db, { list: [], rule: null, runProfile: null }); });
afterEach(async () => { await unmount(); });

const steady = { id: 3, name: "Steady growers", kind: "custom", version: 2, active_run_id: null as number | null, nets_off: [], market_filter_off: false, settings: {}, effective: { level: "balanced" } };
it("R1-PHONE-3: one failed re-read keeps the saved rules on the page", async () => {
  db.list = [steady];
  await mount(<Rules />, {}); await settle(30);
  expect(page()).toContain("Steady growers");
  db.list = LOST;
  await act(async () => { await client.refetchQueries({ queryKey: ["profiles"] }); }); await settle(20);
  expect(client.getQueryState(["profiles"])?.status).toBe("error");
  expect(page()).toContain("Steady growers"); expect(page()).not.toContain("Couldn't load your rules");
});

it("R1-PHONE-4: a rule that could not be read is not \"not saved here\", and can be read again", async () => {
  db.rule = LOST;
  await mount(<RuleExperiment />, { path: "/rule/rules/7/experiment", route: "/rule/rules/:id/experiment" }); await settle(20);
  expect(page()).toContain("Couldn't load this rule. kaibo keeps trading."); expect(page()).not.toContain("not saved here");
  db.rule = null;
  await act(async () => { again()!.click(); }); await settle(20);
  expect(page()).toContain("This rule is not saved here.");
});
