import type { Halt } from "../lib/api";
import { haltTone, retirementUndone } from "../lib/experiment";

/** A halt row's tag (Engine, Report). Red stays for genuine breaches; the experiment's planned end (book stop line,
 *  retirement) is amber; switching a rule back on is info. Watchdog and dead-man notes keep no tag. */
export function HaltTag({ x, all }: { x: Halt; all: Halt[] }) {
  const t = haltTone(x.kind);
  if (t === "ended") return <> <span className="tag downgrade">{retirementUndone(x, all) ? "experiment ended · switched back on later" : "experiment ended"}</span></>;
  if (t === "info") return <> <span className="tag info">info</span></>;
  if (t === "breach") return <> <span className="tag veto">halt</span></>;
  return null;
}
