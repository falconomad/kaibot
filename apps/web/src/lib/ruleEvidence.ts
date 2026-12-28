// The Rule page's Evidence in words (R1): what the ten-year test said and why the rule runs anyway. For both apps.
import { NAME } from "../brand/brand";
import { retesting, type Experiment } from "./experiment";
import { experimentView } from "./experimentwords";
import { dateWord } from "./fmt";
import { NOT_YET } from "./rule";

export function tenYearVerdict(exp: Experiment | null): string {
  if (!exp) return `${NOT_YET} (the engine sends it while it runs)`;
  if (exp.evidence !== "failed_gate_b") return experimentView(exp).text;
  return retesting(exp)
    ? `Being re-run on the full stock list${exp.decided ? `; the first test (${dateWord(exp.decided)}) did not pass` : ""}. Until a new result is in, it counts as not passed.`
    : `Did not pass${exp.decided ? ` (${dateWord(exp.decided)})` : ""}: on ten years of past prices, after costs, it did not reach the pass mark set before the test.`;
}
export const whyItRuns = (exp: Experiment | null) => `A paper experiment, to check that live trading matches the test. It never trades real money. Review date: ${exp?.endsOn ? `${dateWord(exp.endsOn, new Date(`${exp.endsOn}T12:00:00Z`))} ${exp.endsOn.slice(0, 4)}` : NOT_YET}.`;
/** The real-money review's own sentences ("Other rules tested"). */
export const REVIEW = {
  none: `No review yet. ${NAME} writes one after each session closes.`,
  counts: `This report counts closed trades. The rule that trades now holds stocks for weeks and books no trades in it, so it can neither pass nor fail here; real money stays barred for it (its ten-year verdict is below). The review's count starts again with each new version of ${NAME}; the run's own sessions are counted across them.`,
  noButton: "There is no go-live button.",
  bookless: "This rule holds stocks for weeks and books no closed trades in this report, so the trade count does not apply to it.",
  fixed: (b: { trades: number; months: number; t: number; randomPct: number }) => `The pass mark was fixed before any of these weeks were traded: ≥ ${b.trades} trades over ≥ ${b.months} months, t > ${b.t} after costs, deflated Sharpe > 0, above the ${b.randomPct}th percentile of 1,000 random entries, a higher Sharpe than SPY, and never further below peak than the level allows. ${NAME} computes this report and it can't be edited afterwards.`,
  empty: "The latest review judged no rule: none traded on the current version yet.",
  overall: (o: string) => (o === "keep collecting" ? "Still collecting: not enough weeks to judge yet." : o === "kill" ? "Failed" : o === "discuss" ? "Passed: a written discussion" : o),
  state: { pass: "pass", fail: "fail", unknown: "unknown", provisional: "on track (provisional)", pending: "not yet" } as const,
};
