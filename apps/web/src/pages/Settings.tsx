import "./settings.css";
import { Back } from "../components/Back";
import { ACCOUNT_LINE, DEVICE_ICON, LIVE, RUNS_WORDS, SECTIONS, type SectionId, levelsView, runSentence, runStateSentence, runTile } from "../lib/settingsview";
import { Suspense, lazy, useEffect, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ListCard, ListRow, SectionHead } from "../components/Cards";
import { useRunCtx } from "../components/Shell";
import type { Run } from "../lib/api";
import { levelPlan } from "../lib/derive";
import { InstallApp } from "../components/InstallApp";
import { InviteCard } from "../components/InviteCard";
import { MfaCard } from "../components/MfaCard";
import { MotionCard } from "../components/MotionCard";
import { ThemeCard } from "../components/ThemeCard";
import { DeviceSpeed } from "../components/DeviceSpeed";
import { CardHead } from "../components/Tiles";
import { Ill } from "../profiles/Picker";
import { ProfileList } from "../profiles/ProfileList";
import { RunBadge } from "../profiles/Badge";
import { SideRow } from "../profiles/SideRow";
import { SIDE_HEAD, SIDES_UNREAD, useSideList } from "../profiles/side";
import { chipLine, runFacts, useRunProfile } from "../profiles/runs";
import "../profiles/profiles.css";
import { SignOutRow } from "./More";
const PushCard = lazy(() => import("../components/PushCard").then((m) => ({ default: m.PushCard })));

export { runSentence, runStateSentence } from "../lib/settingsview";

// Clean-up (owner-approved 22 Dec 2026): four plain lists, the colour in the icons and the run's picture. A tap on a run
// shows it; an invite, a profile and two-factor open a sheet; "Devices and notifications" and "Levels" are their own short
// pages. Every group's old address (/settings?s=<id>, S7-26 #1659) still opens it alone, with a way back.
export { SECTIONS, type SectionId } from "../lib/settingsview";
const isSection = (v: string | null): v is SectionId => SECTIONS.some((x) => x.id === v);

export function Settings() {
  const [params] = useSearchParams(), { runs } = useRunCtx();
  const s = params.get("s");
  const section = isSection(s) ? s : null;
  // a section opens at its top, and the list again where the page starts
  useEffect(() => { if (section) window.scrollTo?.(0, 0); }, [section]);
  if (!section) return (
    <>
      <Back to="/more" label="More" phone><h1 className="page-title">Settings</h1></Back>
      <div className="set-cols">
        <Group label="Appearance"><ListCard><ThemeCard /><MotionCard />
          <ListRow to="/settings?s=device" icon={DEVICE_ICON} tone="blue" title="Devices and notifications" sub="Install the app, notifications, speed" /></ListCard></Group>
        <Group label="Runs and profiles" count={`${runs.length} run${runs.length === 1 ? "" : "s"}`} wide>
          <RunsSection levels />
        </Group>
        <Group label="People"><InviteCard /></Group>
        <Group label="Account"><ListCard><MfaCard /><SignOutRow sub={ACCOUNT_LINE} /></ListCard></Group>
      </div>
    </>
  );
  const label = SECTIONS.find((x) => x.id === section)!.label;
  return (
    <>
      <Back to="/settings" label="Settings"><h1 className="page-title">{label}</h1></Back>
      <SectionBody id={section} />
    </>
  );
}

function Group({ label, count, wide, children }: { label: string; count?: string; wide?: boolean; children: ReactNode }) {
  return <section className={wide ? "set-group wide" : "set-group"} aria-label={label}><SectionHead count={count}>{label}</SectionHead>{children}</section>;
}

/** One run: its profile's picture, its state, dates and pot, and its badge when a net is off. A tap shows it. */
function RunRow({ r, on, pick }: { r: Run; on: boolean; pick?: (id: number) => void }) {
  const f = runFacts(r, useRunProfile(r.id, r.kind === "paper").data), t = runTile(r);
  return (
    <ListRow lead={<span className={`pf-k-${f.kind}`}><Ill kind={f.kind} /></span>} title={t.name} onAct={pick && (() => pick(r.id))} selected={pick ? on : undefined}
      sub={<>{chipLine(r.kind === "paper" ? f.chip : null, t.state)}<br /><span className="num">{t.dates}</span>{f.netsOff.length > 0 && <><br /><RunBadge kind="nets" count={f.netsOff.length} /></>}</>}
      state={on ? { tone: "green", word: "Shown" } : undefined} />
  );
}

function SectionBody({ id }: { id: SectionId }): ReactNode {
  switch (id) {
    case "appearance": return <ListCard><ThemeCard /><MotionCard /></ListCard>;
    // Web push (decision 28, #1233): lazy, nothing of it in the first load
    case "device": return <><InstallApp /><Suspense fallback={null}><PushCard /></Suspense><DeviceSpeed /></>;
    // 0045: the owner invites people (stakeholder, 24 Nov 2026)
    case "people": return <InviteCard />;
    // Two-factor sign-in (#892; owner steps Dec, step 18)
    case "signin": return <ListCard><MfaCard /></ListCard>;
    case "runs": return <RunsSection />;
    case "levels": return <LevelsSection />;
  }
}

function RunsSection({ levels }: { levels?: boolean }) {
  const { run, runs, overview, pickRun } = useRunCtx();
  const plan = levelPlan(run, overview?.segments);
  const inProgress = runs.some((r) => r.kind === "paper" && LIVE.includes(r.status));
  return (
    <>
      <ListCard label="All runs">
        {runs.map((r) => <RunRow key={r.id} r={r} on={r.id === run.id} pick={runs.length > 1 ? pickRun : undefined} />)}
        {levels && <ListRow to="/settings?s=levels" icon="gauge" tone="blue" title="Levels" sub="What each level allows" />}
        {/* page_map_v5.md section 7 (#1319): Start over is never the page's primary button. With a run in progress it sells
            that run's stocks and ends it; the wizard opens on a screen that says what it holds. */}
        <ListRow to="/start" icon="refresh" tone={inProgress ? "red" : "blue"} title={RUNS_WORDS.start} sub={RUNS_WORDS.startSub(inProgress)} />
      </ListCard>
      {/* #1335 a: the run in two sentences, not a record card */}
      <p className="lc-note">{runSentence(run, plan.current, overview?.segments)} {runStateSentence(run, plan.next ? { level: plan.next.level, from: plan.next.from_session } : null)} {RUNS_WORDS.old(runs.length)}</p>
      {LIVE.includes(run.status) && <p className="lc-note">{RUNS_WORDS.change} <Link to="/safety">Safety</Link>.</p>}
      <ProfileList />
      <SideRuns />
    </>
  );
}

/** R8-APP-4: the side runs, the ones that are over too, each with why it ended. */
function SideRuns() {
  const nav = useNavigate(), all = useSideList();
  if (all.unread) return <p className="muted" role="status">{SIDES_UNREAD}</p>;
  return all.length > 0 && <><SectionHead>{`Side runs · ${SIDE_HEAD}`}</SectionHead><ListCard label="Side runs">{all.map((r) => <SideRow key={r.id} r={r} open={() => nav(`/side/${r.id}`)} />)}</ListCard></>;
}

/** W4-05 (#1188): the limits that govern the book that trades now (the multi-day rule), from config/profiles.yaml and,
 *  for this run, the engine's own figures from its heartbeat. S7-26: one block per level, its figures as rows. */
function LevelsSection() {
  const { run, overview } = useRunCtx();
  const plan = levelPlan(run, overview?.segments);
  const v = levelsView(run, plan.current, overview?.heartbeat);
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
