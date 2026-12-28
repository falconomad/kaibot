// Audit loop, round 48 (test taken over from its review): "Back to <rule>" on the page of an experiment leads to that rule, also when
// the tab opened the page again.
import { at, go, mockMade, open, tab } from "../testkit/realapp";
import { fireEvent, screen } from "@testing-library/react-native";
import { router } from "expo-router";
const back = async (r: RegExp) => { const l = screen.getAllByLabelText(r); await go(() => { fireEvent.press(l.at(-1)!); }); return at(); };
const R = { verdict: "passed", marks: { s1_after_costs: true, s2_doubled_costs: true, s3_chance: true, s4_luck: true, s5_point_in_time: true }, after_costs_vs_spy: 1.1, doubled_costs_vs_spy: 0.2, luck_range: [1, 4.1], exposure_pct: 82, window: { from: "2016-01-01", to: "2025-06-30" }, deepest_fall: 18, spy_deepest_fall: 24, trades_week: 6, idea_no_user: 2, idea_no_programme: 31, holdout: { kept_unseen_from: "2025-07-01", final_check_used: false }, chart: [] };
const rule = { id: 5, name: "Quality dip", state: "tested", parent_id: null, fields: {}, created_at: "2026-12-12T19:00:00Z", updated_at: "2026-12-12T19:00:00Z", frozen_at: "2026-12-12T20:00:00Z", retired_at: null, readback: null, plan_sha256: null, prereg_sha256: null, blocked_by: [], can_freeze: false, test: { state: "done", idea_no: 2 }, result: R };
test("experiment", async () => {
  const c = mockMade.client as unknown as { rpc: (...a: unknown[]) => unknown }, was = c.rpc.bind(c);
  c.rpc = (...a: unknown[]) => a[0] === "kb_rule_result" ? Promise.resolve({ data: { rule, plan_text: "p", prereg_text: null, request: rule.test, result: R, result_note: null }, error: null }) : was(...a);
  await open(); await tab(/^Rules/); await go(() => router.push("/rule/rules/5?x=1" as never)); await go(() => router.push("/rule/rules/5/experiment" as never));
  expect(await back(/^Back to Quality/)).toMatch(/^\/rule\/rules\/5(\?|$)/); expect(await back(/^Back to/)).not.toMatch(/experiment/);
  await go(() => router.push("/rule/rules/5" as never)); await go(() => router.push("/rule/rules/5/experiment" as never)); await tab(/^Home/); await tab(/^Rules/);
  expect(await back(/^Back to Quality/)).toMatch(/^\/rule\/rules\/5(\?|$)/);
}, 60_000);
