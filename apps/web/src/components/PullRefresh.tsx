// S7-7 (#1647): "check again now" in the installed app, which has no reload button.
// Pull to refresh (Home, Portfolio, Activity): a pull down on a touch screen while the page is at its top asks every
// question on screen again (react-query's active queries), then says "Updated just now". Nothing else changes: the
// figures are replaced where they stand. Never while a sheet is open (it holds the touch) or with a mouse.
// A chunk of its own, loaded by the shell on touch screens only. The tap on the open tab that goes back to the top is in
// components/tabtop.ts.
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";

/** How far the finger must pull (px) before a release refreshes. */
export const PULL_PX = 72;
type Phase = "idle" | "pull" | "ready" | "busy" | "done";
const WORDS: Record<Exclude<Phase, "idle">, string> = { pull: "Pull to refresh", ready: "Release to refresh", busy: "Updating…", done: "Updated just now" };

export function PullToRefresh({ on }: { on: boolean }) {
  const qc = useQueryClient();
  const [phase, setPhase] = useState<Phase>("idle");
  const [dist, setDist] = useState(0);
  const busy = useRef(false);
  useEffect(() => {
    if (!on) return;
    let y0: number | null = null, d = 0;
    const sheetOpen = () => !!document.querySelector(".sheet-root");
    const start = (e: TouchEvent) => {
      y0 = !busy.current && e.touches.length === 1 && window.scrollY <= 0 && !sheetOpen() ? e.touches[0].clientY : null;
      d = 0;
    };
    const move = (e: TouchEvent) => {
      if (y0 === null) return;
      if (window.scrollY > 0) { y0 = null; setPhase("idle"); setDist(0); return; }
      d = Math.max(0, e.touches[0].clientY - y0);
      if (d === 0) return;
      setDist(Math.min(d * 0.5, PULL_PX));
      setPhase(d >= PULL_PX ? "ready" : "pull");
    };
    const end = () => {
      if (y0 === null) return;
      y0 = null;
      setDist(0);
      if (d < PULL_PX) { setPhase("idle"); return; }
      busy.current = true;
      setPhase("busy");
      void qc.refetchQueries({ type: "active" }).catch(() => undefined).then(() => {
        busy.current = false;
        setPhase("done");
        setTimeout(() => setPhase((p) => (p === "done" ? "idle" : p)), 2_000);
      });
    };
    window.addEventListener("touchstart", start, { passive: true });
    window.addEventListener("touchmove", move, { passive: true });
    window.addEventListener("touchend", end);
    window.addEventListener("touchcancel", end);
    return () => {
      window.removeEventListener("touchstart", start); window.removeEventListener("touchmove", move);
      window.removeEventListener("touchend", end); window.removeEventListener("touchcancel", end);
    };
  }, [on, qc]);
  if (!on || phase === "idle") return null;
  return (
    <div className={`ptr ptr-${phase}`} role="status" style={{ height: phase === "pull" || phase === "ready" ? dist : undefined }}>
      <span>{WORDS[phase]}</span>
    </div>
  );
}
