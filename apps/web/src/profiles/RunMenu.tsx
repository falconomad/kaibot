// F5 (#1915, profiles_v1.md 3.8): "Your paper runs". One row per paper run: the name, its profile chip, Main or Side
// run, its badge if any, today's change where known (arrow and sign, never colour alone). The current run has a check.
// At the bottom: "Add a profile" (the picker) and, for a Custom run, "Edit settings". A sheet on phones, centred on
// desktop. Loaded on first open.
import { useNavigate } from "react-router-dom";
import { NAME } from "../brand/brand";
import type { Run } from "../lib/api";
import { signedMoney, tone } from "../lib/fmt";
import "./runmenu.css";
import { isLazyRoute } from "../routes";
import { Sheet } from "../components/Sheet";
import { RunBadge } from "./Badge";
import { KIND_COLOUR } from "./colour";
import { kindChip, runFacts, useRunProfile } from "./runs";
import { useQuery } from "@tanstack/react-query";
import { PK, profilesRpc } from "./rpc";
import { pctWords, sideLive, sideWords, useSideRuns } from "./side";
import type { SideRun } from "./types";

const LIVE = new Set(["scheduled", "running", "paused", "halted"]);

export function RunMenu({ open, onClose, run, runs, pickRun, todayPnl }: { open: boolean; onClose: () => void; run: Run; runs: Run[];
  pickRun?: (id: number) => void; todayPnl: number | null }) {
  const nav = useNavigate();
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
      <p className="muted" style={{ marginTop: 0 }}>One main run trades on the Alpaca paper account. Side runs are simulated each evening with {NAME}&apos;s paper
        fill model, never sent to Alpaca.</p>
      <ul className="kb-runlist">
        {list.map((r) => <RunRow key={r.id} r={r} on={r.id === run.id} todayPnl={todayPnl} pick={() => { if (r.id !== run.id) pickRun?.(r.id); onClose(); }} />)}
        {active.map((r) => <SideRow key={`s${r.id}`} r={r} open={() => go(`/side/${r.id}`)} />)}
      </ul>
      {!live && <p className="muted kb-side-soon">{active.length ? "The evening simulation has not run for a week. These side runs keep their last figures until it runs again."
        : "Side runs, simulated each evening next to your main run: coming soon."}</p>}
      <div className="kb-runmenu-actions">
        <button type="button" className="primary" onClick={() => go("/start")}>+ Add a profile</button>
        {cur?.kind === "custom" && cur.profileId && isLazyRoute("/profiles/custom") && <button type="button" onClick={() => go(`/profiles/custom/${cur.profileId}`)}>Edit settings of {run.label ?? `Run ${run.id}`}</button>}
      </div>
    </Sheet>
  );
}

function RunRow({ r, on, todayPnl, pick }: { r: Run; on: boolean; todayPnl: number | null; pick: () => void }) {
  const f = runFacts(r, useRunProfile(r.id).data);
  return (
    <li>
      <button type="button" className="kb-runrow" aria-current={on ? "true" : undefined} onClick={pick}>
        <span className={on ? "kb-runrow-check on" : "kb-runrow-check"} aria-hidden="true">{on && <svg width="14" height="14" viewBox="0 0 24 24"><path d="M5 12 L10 17 L19 7" /></svg>}</span>
        <span className="kb-runrow-main"><b>{r.label ?? `Run ${r.id}`}</b>
          <span className="kb-runrow-tags"><span className={`kb-pchip ${KIND_COLOUR[f.kind]}`}>{f.chip}</span>
            <span className="kb-role">Main</span>
            {f.netsOff.length > 0 && <RunBadge kind="nets" count={f.netsOff.length} />}
            {f.filterOff && <RunBadge kind="filter" />}</span></span>
        <span className="kb-runrow-end num">{on && todayPnl !== null ? <span className={tone(todayPnl)}>{signedMoney(todayPnl)} today</span> : null}</span>
      </button>
    </li>
  );
}

/** A side run's row: its profile, "Side run", its badges, today's change or "First numbers after tonight", and always
 *  the words "Side run: simulated, not sent to Alpaca · simulated, not tested". */
function SideRow({ r, open }: { r: SideRun; open: () => void }) {
  const day = pctWords(r.day_change_pct);
  return (
    <li>
      <button type="button" className="kb-runrow" onClick={open}>
        <span className="kb-runrow-check" aria-hidden="true" />
        <span className="kb-runrow-main"><b>{r.profile.name}</b>
          <span className="kb-runrow-tags"><span className={`kb-pchip ${KIND_COLOUR[r.profile.kind]}`}>{kindChip(r.profile.kind, r.level)}</span>
            <span className="kb-role">Side run</span>
            {r.nets_off.length > 0 && <RunBadge kind="nets" count={r.nets_off.length} />}
            {r.market_filter_off && <RunBadge kind="filter" />}</span>
          <span className="kb-side-words">{sideWords(r)}</span></span>
        <span className="kb-runrow-end num">{r.last_session === null ? "First numbers after tonight"
          : day ? <span className={(r.day_change_pct ?? 0) >= 0 ? "gain" : "loss"}>{day} today</span> : null}</span>
      </button>
    </li>
  );
}
