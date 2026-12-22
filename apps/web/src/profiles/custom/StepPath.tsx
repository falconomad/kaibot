// The wizard's path (INTERACTIONS.md, Custom wizard): six 44 px buttons with the steps' icons on a line that grows by
// scaleX; the current node scales up (transform only). aria-current="step"; each says its step and whether it is done.
import { Icon, ICON } from "./icons";
import { STEPS } from "./model";

const STEP_ICON = [ICON.stocks, ICON.trend, ICON.sell, ICON.gauge, ICON.safety, ICON.check];

export function StepPath({ step, go }: { step: number; go: (i: number) => void }) {
  return (
    <nav className="cp-path" aria-label="Steps">
      <span className="cp-path-ln" aria-hidden="true"><i style={{ transform: `scaleX(${step / (STEPS.length - 1)})` }} /></span>
      {STEPS.map((s, i) => (
        <button key={s} type="button" aria-current={i === step ? "step" : undefined} className={i < step ? "done" : i === step ? "cur" : undefined}
          aria-label={`Step ${i + 1}: ${s}${i < step ? ", done" : ""}`} onClick={() => go(i)}>
          <span className="cp-path-nd"><Icon d={STEP_ICON[i]} size={16} /></span>
        </button>
      ))}
    </nav>
  );
}
