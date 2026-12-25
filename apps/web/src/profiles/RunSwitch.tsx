// F5 (#1915, profiles_v1.md 3.8): the run switcher in the header, after the logo and PAPER: the current run's name
// (without its amount) and its profile chip. The menu loads on first open (its own chunk).
import { lazy, Suspense, useState } from "react";
import { useLocation } from "react-router-dom";
import type { Overview, Run } from "../lib/api";
import { KIND_COLOUR } from "./colour";
import { headerName, runFacts, useRunProfile } from "./runs";
import "./badge.css";

const RunMenu = lazy(() => import("./RunMenu").then((m) => ({ default: m.RunMenu })));

export function RunSwitch({ run, runs, pickRun, overview }: { run: Run; runs: Run[]; pickRun?: (id: number) => void; overview?: Overview }) {
  const rp = useRunProfile(run.kind === "paper" ? run.id : null);
  const f = runFacts(run, rp.data);
  const [open, setOpen] = useState(false);
  const [asked, setAsked] = useState(false);
  const name = headerName(run.label ?? `Run ${run.id}`);
  // while the Custom wizard sets up a new profile, the pill says so ("Custom · new"); the menu still lists the runs
  const wizard = useLocation().pathname === "/profiles/custom";
  const kind = wizard ? "custom" : f.kind;
  const chip = wizard ? "Custom · new" : f.chip;
  return (
    <>
      <button type="button" className={`kb-runsw ${KIND_COLOUR[kind]}`} aria-haspopup="dialog"
        onClick={() => { setAsked(true); setOpen(true); }}>
        {/* the accessible name is the button's own text, never an aria-label the visible words could differ from (axe
            label-content-name-mismatch); below 1,100 px the profile is a dot and its words are for screen readers only */}
        <span className="sr-only">Run: </span><span className="kb-runsw-name">{name.short}</span>{name.rest && <span className="sr-only">{name.rest}</span>}{" "}
        <span className="kb-runsw-dot" aria-hidden="true" />
        {chip ? <span className="kb-runsw-chip">{chip}</span>
          // on its way: its room is kept, so the bar does not move when it comes; not read: no name of a profile
          : rp.isLoading && <span className="kb-runsw-chip" style={{ visibility: "hidden" }} aria-hidden="true">{"\u00a0".repeat(20)}</span>}<span className="sr-only">. Change run</span>
        <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9 L12 15 L18 9" /></svg>
      </button>
      {asked && <Suspense fallback={null}><RunMenu open={open} onClose={() => setOpen(false)} run={run} runs={runs} pickRun={pickRun} overview={overview} /></Suspense>}
    </>
  );
}
