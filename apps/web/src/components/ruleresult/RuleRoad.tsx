// #1943: the road of a rule that waits for its test, as four stages that open for their detail (the same stages and marks as
// RuleTrack, lib/ruletrack.ts). The current one is open.
import { HueIcon } from "../HueIcon";
import { track } from "../../lib/ruletrack";
import type { RuleState } from "../../lib/rules";
import { NAME } from "../../brand/brand";

const DETAIL = [
  "The rule was free to change until you locked it.",
  `The rule and its written test plan cannot change now. ${NAME} tests the waiting rules once each weekday, up to 3 a day.`,
  "The result says in words whether, after costs, it beat the same amount in SPY by more than luck would explain.",
  "Only a rule that passed can go on as a paper experiment. Nothing runs paper experiments yet; a request is kept.",
];
const WORD = { done: "done", now: "now", next: "later", closed: "closed" } as const;

export function RuleRoad({ state }: { state: RuleState }) {
  return (
    <section className="card rr-road" aria-label="Where this rule stands">
      {track(state).map((s, i) => (
        <details key={s.title} className={s.mark} open={s.mark === "now" || undefined}>
          <summary>
            <span className="rr-stage" aria-hidden="true">{s.mark === "done" ? "✓" : s.mark === "now" ? <HueIcon name="lock" size={16} /> : i + 1}</span>
            <span className="rr-markname"><b>{s.title}</b><span className="muted">{s.note}</span></span>
            <span className="rr-word">{WORD[s.mark]}</span>
          </summary>
          <p>{DETAIL[i]}</p>
        </details>
      ))}
    </section>
  );
}
