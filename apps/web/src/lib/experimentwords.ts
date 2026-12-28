// What an experiment is called and said to be, on the pages that explain it: apart from lib/experiment.ts, which is in the first load.
import { type Experiment, fmtPct, retesting } from "./experiment";
import { dateWord } from "./fmt";

/** What the badge says, its one-line explanation (hover or tap), the cap and the stop line, in plain words. */
export function experimentView(e: Experiment) {
  // The engine's label is "Experiment: failed the ten-year test"; shown as "Experiment · failed the ten-year test", or,
  // when the engine says the test is being run again (W4-11), "Experiment · ten-year test being re-run".
  const again = retesting(e);
  const head = again ? "Experiment · ten-year test being re-run" : e.label.replace(/^\s*experiment\s*:\s*/i, "Experiment · ");
  const failed = e.evidence === "failed_gate_b";
  const text = e.realMoney ? head : `${head} · paper only`;
  const tip = (again ? "Its ten-year test of past prices failed, and the engine says the test is being run again; until a new "
      + "result is in, the rule counts as not passed. "
      : failed ? "This rule did not pass the ten-year test of past prices. " : "")
    + (e.experiment ? "It trades on paper to see how it behaves live; the result can't count as a pass. " : "")
    + (e.realMoney ? "" : "It never trades real money.");
  return {
    text, tip: tip.trim(),
    cap: e.capPct !== null ? `up to ${fmtPct(e.capPct)} invested` : null,
    stop: e.retirePct !== null ? `retires if it falls ${fmtPct(e.retirePct)} from its peak` : null,
  };
}

// ---------------------------------------------------------------- #1289: the review date

/** Days a review line shows before the end date (audit 4 P-9: from Sun 24 Jan for 31 Jan). */
export const REVIEW_LEAD_DAYS = 7;
/** Today's date in Berlin, "YYYY-MM-DD" (the owner's calendar day). */
export const berlinDate = (now: Date) => new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Berlin", year: "numeric", month: "2-digit", day: "2-digit" }).format(now);
const dayNo = (iso: string) => Math.round(Date.parse(`${iso}T00:00:00Z`) / 86_400_000);

/** #1289: Home's line under the experiment label. From 7 Berlin days before the end date: the date and that the review
 *  is due; after it, that the review is pending; nothing before, nothing without a date, nothing once a verdict is
 *  recorded (no such flag exists yet, so `verdictRecorded` is false today and the pending line stays). */
export function reviewLine(endsOn: string | null | undefined, now: Date, verdictRecorded = false): string | null {
  if (!endsOn || verdictRecorded || !/^\d{4}-\d{2}-\d{2}$/.test(endsOn)) return null;
  const left = dayNo(endsOn) - dayNo(berlinDate(now));
  if (left > REVIEW_LEAD_DAYS) return null;
  if (left >= 0) return `The experiment ends on ${dateWord(endsOn, new Date(`${endsOn}T12:00:00Z`))} ${endsOn.slice(0, 4)}. Your review is due.`;
  return "The experiment's end date has passed; your review is pending.";
}

/** One "no decision" note of the daily path (LiveDaily._no_decision) in plain words. */
export function noDecisionText(note: string): string {
  const n = note.toLowerCase();
  if (n.startsWith("no decision today: daily store not refreshed"))
    return "No decision today: the daily prices weren't refreshed after the last close, so the rule made no new choice.";
  if (n.startsWith("no decision today: the daily prices are held"))
    return "No decision today: the daily prices were held for your check, so the rule made no new choice.";
  if (n.startsWith("no decision yet")) return "No decision yet: the rule makes its first choice after a market close.";
  if (n.startsWith("no decision today: none was taken"))
    return "No decision today: none was made after the last close (was the engine off then?).";
  return note.charAt(0).toUpperCase() + note.slice(1);
}
