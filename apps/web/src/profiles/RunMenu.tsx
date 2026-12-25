// F5 (#1915, profiles_v1.md 3.8; clean-up of 22 Dec 2026): "Your paper runs". The main run and the side runs in two groups,
// what they are said once over each. A row: the profile's picture, the name and profile, its badges, its newest change where
// known (arrow and sign, never colour alone); the run on screen says "Shown". Then "Add a profile" (the picker) and, for a
// Custom run, "Edit settings". A sheet on phones, centred on desktop. Loaded on first open.
import { useNavigate } from "react-router-dom";
import type { Overview, Run } from "../lib/api";
import type { Book, SeriesPoint } from "../lib/book";
import { dateWord, signedMoney, tone } from "../lib/fmt";
import type { Marks } from "../lib/marks";
import { type RunDay, runDay } from "../lib/runday";
import "./runmenu.css";
import { isLazyRoute } from "../routes";
import { ListCard, ListRow } from "../components/Cards";
import { Sheet } from "../components/Sheet";
import { RunBadge } from "./Badge";
import { KIND_COLOUR } from "./colour";
import { chipLine, kindChip, runFacts, useRunProfile } from "./runs";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { PK, profilesRpc } from "./rpc";
import { SIDE_HEAD, firstNumbers, pctWords, sideLive, sideWords, useSideRuns } from "./side";
import { Ill } from "./Picker";
import type { ProfileKind, SideRun } from "./types";
import "./profiles.css";

const LIVE = new Set(["scheduled", "running", "paused", "halted"]);

export function RunMenu({ open, onClose, run, runs, pickRun, overview }: { open: boolean; onClose: () => void; run: Run; runs: Run[];
  pickRun?: (id: number) => void; overview?: Overview }) {
  const nav = useNavigate(), qc = useQueryClient();
  // what the shell and Home have read already; nothing is asked for here
  const change = runDay(run, overview, qc.getQueryData<Book | null>(["book", run.id]), qc.getQueryData<SeriesPoint[] | null>(["equity_series", run.id]), qc.getQueryData<Marks | null>(["marks"]));
  // the runs that trade or are simulated now first, then the current one if it ended; replays are not runs of a profile
  const list = runs.filter((r) => r.kind === "paper" && (LIVE.has(r.status) || r.id === run.id));
  // useQuery per row, not useQueries: that would add useQueries to the first load's query chunk
  const cur = runFacts(run, useRunProfile(run.id).data);
  const go = (to: string) => { onClose(); nav(to); };
  const caps = useQuery({ queryKey: PK.caps, queryFn: profilesRpc.capabilities, retry: false, staleTime: 300_000 });
  const live = sideLive(caps.data);
  const sides = useSideRuns(caps.data);
  const active = (sides.data ?? []).filter((r) => r.status === "active");
  return (
    <Sheet open={open} onClose={onClose} title="Your paper runs">
      <div className="rm-page">
      <h3 className="rm-head">Main run · trades on the Alpaca paper account</h3>
      <ListCard label="Main run">
        {list.map((r) => <RunRow key={r.id} r={r} on={r.id === run.id} change={change} pick={() => { pickRun?.(r.id); /* the one on the screen too: Safety may show another run than the other pages */ onClose(); }} />)}
      </ListCard>
      {active.length > 0 && <><h3 className="rm-head">Side runs · {SIDE_HEAD}</h3>
        <ListCard label={`Side runs, ${SIDE_HEAD}`}>{active.map((r) => <SideRow key={r.id} r={r} open={() => go(`/side/${r.id}`)} />)}</ListCard></>}
      {!live && <p className="muted kb-side-soon">{active.length ? "The evening simulation has not run for a week. These side runs keep their last figures until it runs again."
        : "Side runs, simulated each evening next to your main run: coming soon."}</p>}
      <div className="kb-runmenu-actions">
        <button type="button" className="primary" onClick={() => go("/start")}><svg className="lc-ic" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5 V19 M5 12 H19" /></svg>Add a profile</button>
        {cur?.kind === "custom" && cur.profileId && isLazyRoute("/profiles/custom") && <button type="button" onClick={() => go(`/profiles/custom/${cur.profileId}`)}>Edit settings of {run.label ?? `Run ${run.id}`}</button>}
      </div>
      </div>
    </Sheet>
  );
}
const picture = (kind: ProfileKind) => <span className={`rm-ill ${KIND_COLOUR[kind]}`} aria-hidden="true"><Ill kind={kind} /></span>;

function RunRow({ r, on, change, pick }: { r: Run; on: boolean; change: RunDay | null; pick: () => void }) {
  const f = runFacts(r, useRunProfile(r.id).data);
  return <ListRow testID="run-row" selected={on} lead={picture(f.kind)} title={r.label ?? `Run ${r.id}`} onAct={pick}
    sub={<>{chipLine(f.chip, LIVE.has(r.status) ? null : r.status)}<span className="sr-only">. Main run.</span>
      {(f.netsOff.length > 0 || f.filterOff) && <span className="rm-badges">{f.netsOff.length > 0 && <RunBadge kind="nets" count={f.netsOff.length} />}{f.filterOff && <RunBadge kind="filter" />}</span>}</>}
    end={<span className="rm-end">{on && change && <span className={`rm-pill num ${tone(change.usd)}`}>{signedMoney(change.usd)} {change.label}</span>}
      {on && <span className="rm-shown"><svg width="14" height="14" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12 L10 17 L19 7" /></svg>Shown</span>}</span>} />;
}

/** A side run's row: its profile, its badges, and its last evening's change with its date, or when its first numbers come. */
function SideRow({ r, open }: { r: SideRun; open: () => void }) {
  const day = pctWords(r.day_change_pct);
  return <ListRow testID="run-row" lead={picture(r.profile.kind)} title={r.profile.name} onAct={open}
    sub={<>{kindChip(r.profile.kind, r.level)}<span className="sr-only">. {sideWords(r)}.</span>
      {(r.nets_off.length > 0 || r.market_filter_off) && <span className="rm-badges">{r.nets_off.length > 0 && <RunBadge kind="nets" count={r.nets_off.length} />}{r.market_filter_off && <RunBadge kind="filter" />}</span>}</>}
    end={<span className="rm-end">{r.last_session === null ? <span className="lc-sub">{firstNumbers(r)}</span>
      : day ? <span className={`rm-pill num ${(r.day_change_pct ?? 0) >= 0 ? "gain" : "loss"}`}>{day} on {dateWord(r.last_session)}</span> : null}</span>} />;
}
