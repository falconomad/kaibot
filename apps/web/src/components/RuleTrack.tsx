// Audit 7 C7-4 (#1613): the road "Draft -> Frozen and tested -> Result -> Paper experiment" at the top of a rule's
// screen, the current stage filled, with the one next step under it. Words only; no figure.
import type { RuleState } from "../lib/rules";
import { nextStep, track } from "../lib/ruletrack";
import "./ruletrack.css";

export function RuleTrack({ state, compact = false }: { state: RuleState; compact?: boolean }) {
  const stages = track(state);
  return (
    <nav className={`rule-track${compact ? " rule-track-sm" : ""}`} aria-label="Where this rule stands">
      <ol>
        {stages.map((s, i) => (
          <li key={s.title} className={`rt-${s.mark}`} aria-current={s.mark === "now" ? "step" : undefined}>
            <span className="rt-dot" aria-hidden="true">{s.mark === "done" ? "✓" : i + 1}</span>
            <span className="rt-words"><b>{s.title}</b>{!compact && <span className="muted">{s.note}</span>}</span>
            <span className="sr-only">{s.mark === "done" ? " (done)" : s.mark === "now" ? " (here now)" : s.mark === "closed" ? " (not reachable)" : ""}</span>
          </li>
        ))}
      </ol>
      {!compact && <p className="rt-step">{nextStep(state)}</p>}
    </nav>
  );
}
