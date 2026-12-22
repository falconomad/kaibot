// F5 (#1915, profiles_v1.md 3.8): the run's badges where the run shows (Home under the pot line, Portfolio, Results,
// Safety, the run switcher). "Safety nets off · N" only when the server reports a net off; "Market filter off" when the
// filter is off; "Side run: simulated" on a side run. Profiles 1-2 never have a badge. Tapping the nets badge opens the
// list of nets that are off, each with what it risks and since when.
import { lazy, Suspense, useState } from "react";
import type { Run } from "../lib/api";
import { RunBadge } from "./Badge";
import { runFacts, useRunProfile } from "./runs";

// the list of nets is fetched when the badge is first tapped (first-load budget)
const NetsOffSheet = lazy(() => import("./NetsOffSheet").then((m) => ({ default: m.NetsOffSheet })));

export function RunBadges({ run }: { run: Run }) {
  const rp = useRunProfile(run.kind === "paper" ? run.id : null);
  const f = runFacts(run, rp.data);
  const [open, setOpen] = useState(false);
  const [asked, setAsked] = useState(false);
  if (!f.side && !f.netsOff.length && !f.filterOff) return null;
  return (
    <div className="kb-badges">
      {f.side && <RunBadge kind="side" />}
      {f.netsOff.length > 0 && <RunBadge kind="nets" count={f.netsOff.length} onOpen={() => { setAsked(true); setOpen(true); }} />}
      {f.filterOff && !f.netsOff.includes("market_filter") && <RunBadge kind="filter" />}
      {asked && f.netsOff.length > 0 && <Suspense fallback={null}><NetsOffSheet open={open} onClose={() => setOpen(false)} run={run} keys={f.netsOff} profileId={f.profileId} editable={f.kind === "custom"} /></Suspense>}
    </div>
  );
}
