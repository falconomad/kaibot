// #1363 / #1291: "Against the test", the pot beside the same rule replayed in SimBroker over the same sessions
// (docs/design/results_page.md block 6; kb_tracking, migration 0078). Shown only when the database holds a report with
// at least one compared session (the owner's choice 3B of the Results design: no empty box); never on a replay or a
// past run (section 4, "Past run or replay shown"). Numbers are the weekly tracking report's (evaluation/tracking.py).
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import type { Run } from "../lib/api";
import { STALE } from "../lib/poll";
import { ageText, bandShape, gapText, hasTracking, parseTracking, trackingCurve, verdictText, type Tracking } from "../lib/tracking";
import { PotChart } from "./PotChart";
import { resultsRpc } from "../lib/resultsRpc";

const LIVE_RUN = ["scheduled", "running", "paused"];
const BENCH = { legend: "Same rule replayed", short: "Replay", table: "Same rule replayed (SimBroker)" };

/** The report of the run, or null (not applied, no report, not a live paper run). */
export function useTracking(run: Run) {
  const on = run.kind === "paper" && LIVE_RUN.includes(run.status);
  const q = useQuery({ queryKey: ["tracking", run.id], queryFn: () => resultsRpc.tracking(run.id), enabled: on, staleTime: STALE.daily, retry: false });
  const t = on ? parseTracking(q.data) : null;
  return hasTracking(t) ? t : null;
}

/** Results, block 6. */
export function AgainstTest({ run }: { run: Run }) {
  const t = useTracking(run);
  if (!t) return null;
  return <AgainstTestCard t={t} start={run.amount_usd} />;
}

export function AgainstTestCard({ t, start, now = new Date() }: { t: Tracking; start: number; now?: Date }) {
  const { curve, band } = trackingCurve(t, start);
  const age = ageText(t, now);
  const gap = gapText(t);
  return (
    <section className="card res-test" aria-labelledby="test-h">
      <h2 id="test-h">Against the test</h2>
      <p className="res-test-verdict"><b>{verdictText(t)}</b> {t.reason}</p>
      {gap && <p className="res-note">{gap} The band shows where the pot would be if every session differed from the replay by that much.</p>}
      {curve.length >= 2
        ? <PotChart data={curve} start={start} base={{ pot: start, spy: start }} benchLabel={BENCH} band={bandShape(band, curve.length)} />
        : <p className="muted res-note">The chart starts after the second compared session.</p>}
      <p className={age.stale ? "res-note res-test-stale" : "muted res-note"} role={age.stale ? "status" : undefined}>{age.text}
        {age.stale ? " The weekly report is late." : ""}</p>
      <p className="muted res-note">Why the two differ (orders not filled, data timing, the stock list) is not split out yet.</p>
    </section>
  );
}

/** The Rule page's Evidence row: the verdict in words and a link to the chart on Results. Nothing without a report. */
export function TrackingEvidence({ run }: { run: Run }) {
  const t = useTracking(run);
  if (!t) return null;
  const gap = t.meanAbsBp === null ? "" : ` Average gap ${t.meanAbsBp.toFixed(1)} bp a session (allowed: ${t.toleranceBp} bp).`;
  return (
    <div><dt>Against the test</dt><dd>{verdictText(t)} {t.reason}{gap} <Link to="/results">Results ›</Link></dd></div>
  );
}
