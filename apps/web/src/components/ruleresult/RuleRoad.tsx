// #1943: the road of a rule that waits for its test, as four stages that open for their detail (the same stages and marks as
// RuleTrack, lib/ruletrack.ts). The current one is open.
import { HueIcon } from "../HueIcon";
import { track } from "../../lib/ruletrack";
import type { RuleState } from "../../lib/rules";
import { ROAD_DETAIL, STAGE_WORD } from "../../lib/ruleWords";

export function RuleRoad({ state }: { state: RuleState }) {
  return (
    <section className="card rr-road" aria-label="Where this rule stands">
      {track(state).map((s, i) => (
        <details key={s.title} className={s.mark} open={s.mark === "now" || undefined}>
          <summary>
            <span className="rr-stage" aria-hidden="true">{s.mark === "done" ? "✓" : s.mark === "now" ? <HueIcon name="lock" size={16} /> : i + 1}</span>
            <span className="rr-markname"><b>{s.title}</b><span className="muted">{s.note}</span></span>
            <span className="rr-word">{STAGE_WORD[s.mark]}</span>
          </summary>
          <p>{ROAD_DETAIL[i]}</p>
        </details>
      ))}
    </section>
  );
}
