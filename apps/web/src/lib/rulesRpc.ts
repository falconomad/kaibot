// Decision 25, the rule-card builder (#1341 #1342): lane builder-store's owner-only functions (migration 0073, PR #1393;
// shapes in the comment on #1341). Each answer is null while its function is not in the database; lib/rulesApi.ts
// parses the answers and keeps drafts on the device until then. Kept out of lib/api.ts on purpose: only the builder's
// pages (loaded on demand) import this, so it is not in the first load (size budget, #297).
import { optionalRpc as call } from "./api";

export const rulesRpc = {
  rules: async () => call("kb_rules"),
  rule: async (id: string) => call("kb_rule_result", { p_id: Number(id) }),
  saveRule: async (id: string | null, rule: Record<string, unknown>) =>
    call("kb_rule_save", { p_rule: rule, p_id: id === null ? null : Number(id) }),
  freezeRule: async (id: string, planSha: string) => call("kb_rule_freeze", { p_id: Number(id), p_plan_sha256: planSha }),
  retireRule: async (id: string) => call("kb_rule_retire", { p_id: Number(id) }),
  /** R8 "show me, I confirm" (decision 25 point 6): this week's order list of a paper experiment, and the answer. */
  ruleOrders: async (id: string) => call("kb_rule_orders", { p_id: id }),
  answerRuleOrders: async (id: string, week: string, answer: "approve" | "skip", idem: string) =>
    call("kb_rule_orders_answer", { p_id: id, p_week: week, p_answer: answer, p_idem: idem }),
  /** R7: start a passed rule as a labelled paper experiment (end date; the retirement line comes from the level).
   *  Migration 0083 (#1474): refuses a rule that has not passed (KB412, hint = why); lib/rules.experimentRefusal words it. */
  startRuleExperiment: async (id: string, endsOn: string, idem: string, confirmFirst = 4) =>
    call("kb_rule_start_experiment", { p_id: Number(id), p_ends_on: endsOn, p_confirm_first: confirmFirst, p_idem: idem }),
};
