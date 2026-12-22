// Settings, "Reduce motion" (was "Pause animations", beside "Pause buying": #1335 c; audit, WCAG 2.2.2; lib/motion.ts).
import "./toggle.css";
import { setAnimationsPaused, useAnimationsPaused } from "../lib/motion";

/** "Pause animations" (lib/motion.ts, WCAG 2.2.2): stops the logo's looping idle motion. Off by default. */
export function MotionCard() {
  const paused = useAnimationsPaused();
  return (
    <section className="card" aria-labelledby="motion-h" style={{ display: "flex", alignItems: "center", gap: "var(--sp-4)" }}>
      <div style={{ flex: "1 1 auto" }}>
        <h2 id="motion-h" style={{ marginBottom: "var(--sp-1)" }}>Reduce motion</h2>
        <span id="motion-d" className="muted" style={{ fontSize: "var(--t-sm)" }}>Stops the logo&apos;s repeating motion on this device. It also stays still when your system asks for reduced motion.</span>
      </div>
      <button type="button" role="switch" aria-checked={paused} aria-labelledby="motion-h" aria-describedby="motion-d" className="kb-tog"
        onClick={() => setAnimationsPaused(!paused)}>
        <span aria-hidden="true" />
      </button>
    </section>
  );
}
