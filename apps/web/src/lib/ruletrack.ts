// Audit 7 C7-4 (#1613): the road of a rule as one visible track: Draft (free) -> Frozen and tested (1 of 3 a month)
// -> Result -> Paper experiment. Pure: the rule's state gives each stage done / now / next / closed, and the one next
// step in words. The fourth stage says plainly that nothing runs paper experiments yet (W6-20, #1582).
import { NAME } from "../brand/brand";
import type { RuleState } from "./rules";

export type StageMark = "done" | "now" | "next" | "closed";
export interface Stage { title: string; note: string; mark: StageMark }

export const STAGES = [
  { title: "Draft", note: "free" },
  { title: "Frozen and tested", note: "uses 1 of 3 tests a month" },
  { title: "Result", note: "passed or not" },
  { title: "Paper experiment", note: "not run yet" },
] as const;

/** Which stage a state stands at (0-3), or null for a retired rule. */
export function stageOf(s: RuleState): number | null {
  switch (s) {
    case "draft": return 0;
    case "queued": case "testing": case "could_not_run": return 1;
    case "tested": case "did_not_pass": case "passed": return 2;
    case "experiment": return 3;
    case "retired": return null;
  }
}

/** The four stages, marked for this state. A rule that did not pass (or could not run) closes the road after it. */
export function track(s: RuleState): Stage[] {
  const at = stageOf(s);
  const stopped = s === "did_not_pass" || s === "could_not_run" || s === "retired";
  return STAGES.map((x, i): Stage => ({
    ...x,
    mark: at === null ? "closed" : i < at ? "done" : i === at ? "now" : stopped ? "closed" : "next",
  }));
}

/** The one next step in words (the screen's primary button says the same). */
export function nextStep(s: RuleState): string {
  switch (s) {
    case "draft": return "Next: freeze it and run its test.";
    case "queued": return "Next: the test runs; you are told when the result is in.";
    case "testing": return "Next: the result, when the test ends.";
    case "could_not_run": return "The test could not run. A changed rule is a new rule and a new test.";
    case "tested": return "Next: the result in words.";
    case "did_not_pass": return "The road ends here: only a rule that passed can run on paper. Copy it to try a changed idea.";
    case "passed": return "Next: run it as a paper experiment. Nothing runs paper experiments yet; a request is kept.";
    case "experiment": return "On paper. Nothing runs paper experiments yet: the request is kept.";
    case "retired": return "Retired: it stays here with what it reached.";
  }
}

/** Short form for a library row: "2 of 4 · Frozen and tested". */
export function trackChip(s: RuleState): string {
  const at = stageOf(s);
  return at === null ? "Retired" : `${at + 1} of 4 · ${STAGES[at].title}`;
}

/** First visit to Rules (C7-4): the same road as three short cards, and why a test is "spent". Words only. */
export const ROAD_CARDS = [
  { title: "Draft", text: "Pick what it looks for, how many it holds and how often it changes. A draft is free; change it as often as you like." },
  { title: "Frozen and tested", text: "Freezing locks the rule and runs its test. That uses 1 of 3 tests a month: every test makes a lucky result more likely, so tests are few." },
  { title: "Result, then paper", text: "The result says in words whether, after costs, it beat the same amount in SPY by more than luck would explain. Only a rule that passed can go on as a paper experiment." },
] as const;

const ROAD_KEY = "kb.rules.road";
export function roadSeen(): boolean {
  try { return localStorage.getItem(ROAD_KEY) === "1"; } catch { return false; }
}
export function setRoadSeen(): void {
  try { localStorage.setItem(ROAD_KEY, "1"); } catch { /* storage blocked: shown again next visit */ }
}

/** The four stages in full words, for the sheet that a rule's marks open. */
export const ROAD_DETAIL = [
  "The rule was free to change until you locked it.",
  `The rule and its written test plan cannot change now. ${NAME} tests the waiting rules once each weekday, up to 3 a day.`,
  "The result says in words whether, after costs, it beat the same amount in SPY by more than luck would explain.",
  "Only a rule that passed can go on as a paper experiment. Nothing runs paper experiments yet; a request is kept.",
];
