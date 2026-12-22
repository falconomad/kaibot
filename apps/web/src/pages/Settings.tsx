import "./settings.css";
import { LIVE, RUNS_WORDS, SECTIONS, type SectionId, levelsView, runSentence, runStateSentence, runTile } from "../lib/settingsview";
import { Suspense, lazy, useEffect, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useRunCtx } from "../components/Shell";
import type { Run } from "../lib/api";
import { levelPlan } from "../lib/derive";
import { InstallApp } from "../components/InstallApp";
import { InviteCard } from "../components/InviteCard";
import { MfaCard } from "../components/MfaCard";
import { MotionCard } from "../components/MotionCard";
import { ThemeCard } from "../components/ThemeCard";
import { DeviceSpeed } from "../components/DeviceSpeed";
import { CardHead, IconChip, Pic, TileLink, TILE_ICON } from "../components/Tiles";
import { Ill } from "../profiles/Picker";
import { ProfileList } from "../profiles/ProfileList";
import { RunBadge } from "../profiles/Badge";
import { runFacts, useRunProfile } from "../profiles/runs";
import "../profiles/profiles.css";
import { signOutHere } from "../lib/signout";
const PushCard = lazy(() => import("../components/PushCard").then((m) => ({ default: m.PushCard })));

export { runSentence, runStateSentence } from "../lib/settingsview";

// M38 colour v6 (owner-approved 22 Dec 2026, prototype Settings and D-Settings): one page of groups, each card in its hue,
// the runs with their profile's hue and picture; "Devices and notifications" and "Levels" are their own short pages. Every
// group's old address (/settings?s=<id>, S7-26 #1659) still opens it alone, with a way back. Nothing is a table.
export { SECTIONS, type SectionId } from "../lib/settingsview";
const isSection = (v: string | null): v is SectionId => SECTIONS.some((x) => x.id === v);

export function Settings() {
  const [params] = useSearchParams();
  const s = params.get("s");
  const section = isSection(s) ? s : null;
  // a section opens at its top, and the list again where the page starts
  useEffect(() => { if (section) window.scrollTo?.(0, 0); }, [section]);
  if (!section) return (
    <>
      <h1 className="page-title">Settings</h1>
      <div className="set-cols">
        <Group label="Appearance"><ThemeCard /><MotionCard /></Group>
        <Group label="This device">
          <TileLink to="/settings?s=device" tone="cyan" title="Devices and notifications" sub="Install the app, notifications, speed" pic={<Pic kind="devices" />} />
        </Group>
        <Group label="Runs and profiles" wide>
          <RunsSection />
          <TileLink to="/settings?s=levels" tone="blue" title="Levels" sub="What each level allows" lead={<IconChip icon="gauge" />} />
        </Group>
        <Group label="People"><InviteCard /></Group>
        <Group label="Sign-in"><MfaCard /></Group>
        <Group label="Account">
          <section className="card ti-card tn-violet settings-account" aria-label="Account">
            <div className="ti-head"><IconChip icon="user" /><span className="muted" style={{ fontSize: "var(--t-sm)" }}>Signed in as the owner · paper money only, never real money</span></div>
            <button type="button" className="full-sm" onClick={() => { void signOutHere(); }}>
              <svg className="ti-btn-ic" width="18" height="18" viewBox="0 0 24 24" aria-hidden="true"><path d={TILE_ICON.out} /></svg>Sign out</button>
          </section>
        </Group>
      </div>
    </>
  );
  const label = SECTIONS.find((x) => x.id === section)!.label;
  return (
    <>
      <p className="rules-back settings-back"><Link to="/settings">‹ Settings</Link></p>
      <h1 className="page-title">{label}</h1>
      <SectionBody id={section} />
    </>
  );
}

function Group({ label, wide, children }: { label: string; wide?: boolean; children: ReactNode }) {
  return <section className={wide ? "set-group wide" : "set-group"} aria-label={label}><h2 className="section-h">{label}</h2>{children}</section>;
}

/** One run as a tile: its profile's hue and picture, its state, dates and pot, and its badge when a net is off. */
function RunTile({ r, on }: { r: Run; on: boolean }) {
  const f = runFacts(r, useRunProfile(r.id, r.kind === "paper").data), t = runTile(r, on);
  return (
    <li className={`ti-tile set-run ${t.live && r.kind === "paper" ? "" : "old "}pf-k-${f.kind}`} aria-current={on ? "true" : undefined}>
      <Ill kind={f.kind} />
      <span className="ti-words"><b className="run-name">{t.name}</b>
        <span className="ti-sub">{r.kind === "paper" && <><span className="kb-pchip">{f.chip}</span> </>}{t.state}</span>
        <span className="ti-sub num">{t.dates}</span></span>
      {f.netsOff.length > 0 && <RunBadge kind="nets" count={f.netsOff.length} />}
    </li>
  );
}

function SectionBody({ id }: { id: SectionId }): ReactNode {
  switch (id) {
    case "appearance": return <><ThemeCard /><MotionCard /></>;
    // Web push (decision 28, #1233): lazy, nothing of it in the first load
    case "device": return <><InstallApp /><Suspense fallback={null}><PushCard /></Suspense><DeviceSpeed /></>;
    // 0045: the owner invites people (stakeholder, 24 Nov 2026)
    case "people": return <InviteCard />;
    // Two-factor sign-in (#892; owner steps Dec, step 18)
    case "signin": return <MfaCard />;
    case "runs": return <RunsSection />;
    case "levels": return <LevelsSection />;
  }
}

function RunsSection() {
  const { run, runs, overview, pickRun } = useRunCtx();
  const plan = levelPlan(run, overview?.segments);
  const inProgress = runs.some((r) => r.kind === "paper" && LIVE.includes(r.status));
  return (
    <>
      <section className="card ti-card tn-blue" aria-labelledby="run-h">
        <CardHead icon="trend" id="run-h">This run</CardHead>
        <p className="settings-lead" style={{ marginTop: 0 }}>{runSentence(run, plan.current)}</p>
        {/* #1335 a: two sentences, not a record card ("Status: running", "Started / ended: … / —", "Scheduled change: none") */}
        <p className="settings-lead" style={{ marginTop: 0 }}>{runStateSentence(run, plan.next ? { level: plan.next.level, from: plan.next.from_session } : null)}</p>
        {runs.length > 1 && pickRun && (
          <label className="run-pick" style={{ display: "flex", gap: "var(--sp-2)", alignItems: "center", flexWrap: "wrap", marginBottom: "var(--sp-2)" }}>
            <span>Run shown</span>
            <select aria-label="Run shown" value={run.id} onChange={(e) => pickRun(Number(e.target.value))} style={{ maxWidth: "100%" }}>
              {runs.map((r) => <option key={r.id} value={r.id}>{r.label ?? `Run ${r.id}`}</option>)}
            </select>
          </label>
        )}
        <p className="muted" style={{ fontSize: "var(--t-cap)", marginBottom: 0 }}>{RUNS_WORDS.change} <Link to="/safety">Safety</Link>.</p>
      </section>

      <section className="set-runs" aria-labelledby="runs-h">
        <h3 id="runs-h">All runs ({runs.length})</h3>
        <p className="muted" style={{ fontSize: "var(--t-sm)", margin: 0 }}>{RUNS_WORDS.old(runs.length)}</p>
        <ul className="ti-tiles" aria-label="All runs">{runs.map((r) => <RunTile key={r.id} r={r} on={r.id === run.id} />)}</ul>
        {/* page_map_v5.md section 7 (#1319): Start over is never the page's primary button. With a run in progress it sells
            that run's stocks and ends it; the wizard opens on a screen that says what it holds. */}
        <TileLink to="/start" tone={inProgress ? "red" : "blue"} className="startover-row" title={RUNS_WORDS.start} lead={<IconChip icon="refresh" />}
          sub={RUNS_WORDS.startSub(inProgress)} />
      </section>
      <ProfileList />
    </>
  );
}

/** W4-05 (#1188): the limits that govern the book that trades now (the multi-day rule), from config/profiles.yaml and,
 *  for this run, the engine's own figures from its heartbeat. S7-26: one block per level, its figures as rows. */
function LevelsSection() {
  const { run, overview } = useRunCtx();
  const plan = levelPlan(run, overview?.segments);
  const v = levelsView(run, overview, plan.current, overview?.heartbeat);
  return (
    <section className="card ti-card tn-blue" aria-labelledby="lv-h">
      <CardHead icon="gauge" id="lv-h">The levels</CardHead>
      <p className="muted" style={{ fontSize: "var(--t-sm)", marginTop: 0 }}>{v.lead} <Link to="/rule">Rule</Link> page.</p>
      <ul className="set-levels" aria-label="The levels">
        {v.levels.map((l) => (
          <li key={l.key} className={l.current ? "on" : undefined}>
            <b>{l.name}</b>{l.current && <span className="muted"> · current</span>}
            <dl className="num">{l.rows.map(([k, x]) => <div key={k}><dt>{k}</dt><dd>{x}</dd></div>)}</dl>
          </li>
        ))}
      </ul>
      {v.now && <p style={{ fontSize: "var(--t-sm)", marginBottom: 0 }}>{v.now}</p>}
      <p className="muted" style={{ fontSize: "var(--t-cap)", marginBottom: 0 }}>{v.foot}</p>
    </section>
  );
}
