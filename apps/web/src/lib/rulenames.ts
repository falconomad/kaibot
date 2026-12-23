// The rules' names and their verdicts, apart from the other words for the engine's codes (lib/explain.ts, which passes them
// on): the first screen needs only these. Tests: explain.test.ts.

/** "retired": decision 15 retired the rule, it keeps trading on paper only as a systems (plumbing) test.
 *  "shadow": measured, never traded. "candidate": an Engine v3 rule in research (ten-year test), not on paper yet.
 *  #210 follow-up, the Engine v3 rules' honest verdicts (decision 15 sections 7 and 11):
 *  "experiment": failed the ten-year test (Gate B), trades on paper only as the stakeholder's labelled experiment;
 *  "failed": failed the ten-year test, off; "pending": the ten-year test waits for its run through the engine with
 *  the simulated broker (#202/#208); "waiting": tested only once another rule has its verdict. */
export type RuleStatus = "retired" | "shadow" | "candidate" | "experiment" | "failed" | "pending" | "waiting";
// W-8 (#885): the day rules are off the live loop (config/profiles.yaml intraday.enabled: false), not a systems test
export const RETIRED_TEXT = "retired, switched off";
/** The experiment badge's words when the engine heartbeat has no label row (market closed, older engine). */
// W4-11 (#1225): the engine's verdict as it stands (the re-run on the full stock list reproduced the fail); no date of
// the web's own softens it (lib/experiment.ts retesting)
export const EXPERIMENT_LABEL = "Experiment: failed the ten-year test";
export const RULES: Record<string, { name: string; status: RuleStatus }> = {
  dip_reversal: { name: "Dip rule", status: "retired" },
  spy_late_momentum: { name: "SPY late-day rule", status: "retired" },
  orb_stocks_in_play: { name: "Opening-breakout rule", status: "shadow" },
  news_continuation: { name: "News rule", status: "shadow" },
  trend_momentum: { name: "Trend momentum", status: "experiment" },
  mom_12_1_band: { name: "12-month momentum", status: "failed" },
  spy_trend_filter: { name: "SPY trend filter", status: "failed" },
  spy_noise_band: { name: "SPY outside its normal range", status: "pending" },
  spy_noise_band_carry: { name: "SPY outside its normal range, held overnight", status: "waiting" },
};
/** The Engine v3 rules, in the order the Gate page lists their ten-year verdicts. */
export const V3_RULES = ["trend_momentum", "mom_12_1_band", "spy_trend_filter", "spy_noise_band", "spy_noise_band_carry"] as const;
const STATUS_TEXT: Record<RuleStatus, string> = { retired: RETIRED_TEXT, shadow: "test only, never traded", candidate: "candidate, research only",
  experiment: "Experiment · failed the ten-year test · paper only", failed: "failed the ten-year test",
  pending: "ten-year test: waiting for its run", waiting: "waiting: tested after SPY outside its normal range" };
/** The tag class of each status: failed is the red of a failed gate, pending the info blue, the rest neutral or amber. */
export const STATUS_TAG: Record<RuleStatus, string> = { retired: "retired", shadow: "", candidate: "", experiment: "info",
  failed: "gate-fail", pending: "info", waiting: "gate-muted" };
const words = (code: string) => code.replace(/_/g, " ");
export const ruleName = (code: string) => RULES[code]?.name ?? words(code);
export const ruleStatus = (code: string): RuleStatus | null => RULES[code]?.status ?? null;
export const ruleStatusText = (code: string) => { const s = ruleStatus(code); return s ? STATUS_TEXT[s] : null; };
