// The Rules tab's head (page map v6, #1600 and #1601; clean-up of 22 Dec 2026): the title and the Rules · Lists segments. What
// can be started (New rule, Describe an idea, New list) stands on the page below, under what already runs.
import { RulesSeg } from "./SegLinks";

export function RulesHead({ at }: { at: "rules" | "lists" }) {
  return <><h1 className="page-title">Rules</h1><RulesSeg at={at} /></>;
}
