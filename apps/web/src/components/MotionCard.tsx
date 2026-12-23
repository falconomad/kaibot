// Settings, "Reduce motion" (was "Pause animations", beside "Pause buying": #1335 c; audit, WCAG 2.2.2; lib/motion.ts).
import { ListRow } from "./Cards";
import { MOTION_WORDS } from "../lib/settingsview";
import "./toggle.css";
import { setAnimationsPaused, useAnimationsPaused } from "../lib/motion";

/** "Pause animations" (lib/motion.ts, WCAG 2.2.2): stops the logo's looping idle motion. Off by default. */
export function MotionCard() {
  const paused = useAnimationsPaused();
  return (
    <ListRow icon="motion" tone="cyan" title={<span id="motion-h">{MOTION_WORDS.title}</span>} sub={<span id="motion-d">{MOTION_WORDS.text}</span>}
      end={<button type="button" role="switch" aria-checked={paused} aria-labelledby="motion-h" aria-describedby="motion-d" className="kb-tog"
        onClick={() => setAnimationsPaused(!paused)}><span aria-hidden="true" /></button>} />
  );
}
