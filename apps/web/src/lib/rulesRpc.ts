// Decision 25, the rule-card builder (#1341 #1342): lane builder-store's owner-only functions (migration 0073, PR #1393;
// shapes in the comment on #1341). Each answer is null while its function is not in the database; lib/rulesApi.ts
// parses the answers and keeps drafts on the device until then. Kept out of lib/api.ts on purpose: only the builder's
// pages (loaded on demand) import this, so it is not in the first load (size budget, #297).
import { optionalRpc as call, supa } from "./api";

/** The drafter's error as the sheet reads it (lib/ruleDraft.draftError): {code, message, hint?}. */
export interface DrafterError { code: string; message: string; hint?: string }

/** An error of supabase.functions.invoke("rule-draft") as null (the function is not deployed: the sheet says the
 *  drafter is not switched on) or the server's {code, message, hint} (supabase/functions/rule-draft/index.ts). The body
 *  of an HTTP error is in the error's `context` (a Response; FunctionsHttpError and FunctionsRelayError). */
export async function drafterError(error: unknown): Promise<DrafterError | null> {
  const ctx = (error as { context?: unknown })?.context;
  const res = ctx && typeof (ctx as Response).status === "number" ? ctx as Response : null;
  if (!res) return { code: "fetch", message: "the drafter could not be reached" };
  let body: Record<string, unknown> | null = null;
  try {
    const j: unknown = await res.clone().json();
    body = j && typeof j === "object" && !Array.isArray(j) ? j as Record<string, unknown> : null;
  } catch { /* not JSON: the gateway's own answer */ }
  const code = typeof body?.code === "string" ? body.code : null;
  // a 404 from the gateway (no such function) is "not switched on"; the function's own 404 carries a database code
  if (res.status === 404 && (code === null || !/^(P\d{4}|KB\d{3}|\d{5})$/.test(code))) return null;
  const message = typeof body?.message === "string" && body.message ? body.message : `HTTP ${res.status}`;
  const hint = typeof body?.hint === "string" && body.hint ? body.hint : undefined;
  return { code: code ?? String(res.status), message, ...(hint ? { hint } : {}) };
}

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
  /** #1582 (0087): cancel a paper-experiment request that nothing ran (requested -> stopped); a running one is refused (55000). */
  cancelRuleExperiment: async (id: string) => call("kb_rule_cancel_experiment", { p_id: Number(id) }),
  startRuleExperiment: async (id: string, endsOn: string, idem: string, confirmFirst = 4) =>
    call("kb_rule_start_experiment", { p_id: Number(id), p_ends_on: endsOn, p_confirm_first: confirmFirst, p_idem: idem }),
  /** R9 "Describe an idea" (#1457, decision 25 point 7): the drafter, the Edge Function rule-draft. Answers {draft | null,
   *  suggested, refused | null, logged_id}; creates no trial and spends no test. Read by lib/ruleDraft.draftFrom. Null
   *  while the function is not deployed (404); any other failure throws {code, message, hint?} for draftError. */
  draftRule: async (text: string): Promise<unknown> => {
    // The Edge Function rule-draft (PR #1505): the database cannot call the model, so the drafter is not an RPC.
    const { data, error } = await supa.functions.invoke("rule-draft", { body: { text } });
    if (!error) return data ?? null;
    const e = await drafterError(error);
    if (e === null) return null;
    throw e;
  },
  /** R9: tie the drafter's log row to the saved draft, so the written test plan says the drafter was used. Answers the
   *  rule (with its new plan text and hash). Null while not in the database: then the builder does not let it freeze. */
  linkDraft: async (id: string, loggedId: string) => call("kb_rule_draft_link", { p_id: Number(id), p_draft_id: Number(loggedId) }),
  /** B7-2 (#1619): "What it would pick today", kb_rule_preview(p_rule) (backend-quant): stocks only, from the last close;
   *  spends no test and logs no trial. Null while not in the database; lib/rulePreview.previewFrom reads the answer. */
  preview: async (rule: Record<string, unknown>) => call("kb_rule_preview", { p_rule: rule }),
};
