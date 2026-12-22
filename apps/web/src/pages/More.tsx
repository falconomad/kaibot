// Page map v6 "More" (docs/design/page_map_v6.md section 2, #1600; the owner's decision of 17 Dec 2026): on phones,
// every destination that is not a tab: Results, Settings and Help, then Sign out. Rule is in the Rules tab now. The run picker lives in Settings › Runs, Start over in Settings ›
// Runs (#1319), the two limit meters on Home's chart and on Safety.
import { useQueryClient } from "@tanstack/react-query";
import { useRunCtx } from "../components/Shell";
import { IconChip, MiniChart, Pic, TILE_ICON, TileLink } from "../components/Tiles";
import type { SeriesPoint } from "../lib/book";
import { Ill } from "../profiles/Picker";
import { runFacts, useRunProfile } from "../profiles/runs";
import "../profiles/profiles.css";
import { signOutHere } from "../lib/signout";
import { NAME } from "../brand/brand";
import { DEST } from "../routes";

/** M38 colour v6 (owner-approved 22 Dec 2026): each destination is a tile with its own hue and picture: the pot's line
 *  from the figures Home already read (none is asked for here), this run's profile, the book. */
export function More() {
  const ctx = useRunCtx() as ReturnType<typeof useRunCtx> | undefined;
  const run = ctx?.run;
  const series = useQueryClient().getQueryData<SeriesPoint[]>(["equity_series", run?.id]);
  const values = Array.isArray(series) ? series.map((p) => p.closeEquity) : [];
  const kind = runFacts(run ?? ({} as never), useRunProfile(run?.id, run?.kind === "paper").data).kind;
  return (
    <>
      <h1 className="page-title">More</h1>
      <nav aria-label="More pages" className="ti-tiles big more-list-tiles">
        <TileLink to={DEST.results} tone="cyan" title="Results" sub="How it has done, week by week" pic={values.length > 1 ? <MiniChart values={values} /> : <IconChip icon="trend" size="l" />} />
        <TileLink to="/settings" tone="blue" title="Settings" sub="Appearance, devices, people, sign-in, runs and profiles" className={`pf-k-${kind}`} pic={<Ill kind={kind} />} />
        <TileLink to="/how" tone="violet" title="Help" sub={`How ${NAME} decides, and the words`} pic={<Pic kind="book" />} />
      </nav>
      <p className="muted" style={{ fontSize: "var(--t-sm)", margin: 0 }}>Paper trading only · simulated money</p>
      {/* W6-31 (#1599): also turns off this device's notifications */}
      <button type="button" className="more-signout" onClick={() => { void signOutHere(); }}>
        <svg className="ti-btn-ic" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d={TILE_ICON.out} /></svg>Sign out</button>
      <p className="muted" style={{ fontSize: "var(--t-cap)", margin: 0 }}>Signing out also turns off notifications on this device.</p>
    </>
  );
}
