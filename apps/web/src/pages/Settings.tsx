import "./settings.css";
import { Suspense, lazy, useEffect, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useRunCtx } from "../components/Shell";
import type { Level, Run } from "../lib/api";
import { levelPlan } from "../lib/derive";
import { BOOK_LEVELS, LEVELS } from "../lib/model";
import { bookLine } from "../lib/multiday";
import { runEnd } from "../lib/endline";
import { experimentsFrom } from "../lib/experiment";
import { engineDetail } from "../components/Experiment";
import { day, money } from "../lib/fmt";
import { InstallApp } from "../components/InstallApp";
import { InviteCard } from "../components/InviteCard";
import { MfaCard } from "../components/MfaCard";
import { MotionCard } from "../components/MotionCard";
import { ThemeCard } from "../components/ThemeCard";
import { NAME } from "../brand/brand";
import { DeviceSpeed } from "../components/DeviceSpeed";
import { CardHead, IconChip, Pic, TileLink, TILE_ICON } from "../components/Tiles";
import { Ill } from "../profiles/Picker";
import { ProfileList } from "../profiles/ProfileList";
import { RunBadge } from "../profiles/Badge";
import { runFacts, useRunProfile } from "../profiles/runs";
import "../profiles/profiles.css";
import { signOutHere } from "../lib/signout";
const PushCard = lazy(() => import("../components/PushCard").then((m) => ({ default: m.PushCard })));

const STATUS: Record<string, string> = {
  scheduled: "starts at the next open", running: "running", paused: "paused (no new entries)", stopped: "stopped by you",
  ended: "ended", halted: "halted",
};

const LIVE = ["scheduled", "running", "paused"];

/** "This run started on Mon 16 Nov with $95,000 at Hunter." (page_map_v5.md section 7) */
export function runSentence(run: Run, level: Level | null | undefined): string {
  const at = level ? ` at ${LEVELS[level].name}` : "";
  if (run.kind === "replay") return `A replay of past data, with ${money(run.amount_usd)}${at}.`;
  if (!run.started_on) return `This run starts at the next open with ${money(run.amount_usd)}${at}.`;
  const ended = !LIVE.includes(run.status) && run.ended_on ? ` and ended on ${day(run.ended_on)}` : "";
  return `This run started on ${day(run.started_on)}${ended} with ${money(run.amount_usd)}${at}.`;
}

/** #1335 a: the run's state and its scheduled level change in one sentence ("It is running; no level change is
 *  scheduled.", "It is paused: no new buys; it moves to Balanced from Mon 21 Dec."). */
export function runStateSentence(run: Run, next: { level: Level; from: string } | null): string {
  const change = next ? `it moves to ${LEVELS[next.level].name} from ${day(next.from)}` : "no level change is scheduled";
  if (run.kind === "replay") return "Replays are read-only: nothing in them can change.";
  if (run.status === "scheduled" || (run.status === "running" && !run.started_on)) return `It waits for the next open; ${change}.`;
  if (run.status === "running") return `It is running; ${change}.`;
  if (run.status === "paused") return `It is paused: no new buys; ${change}.`;
  return `It is ${STATUS[run.status] ?? run.status}${run.end_reason ? ` (${run.end_reason})` : ""}, and its record is read-only.`;
}

// M38 colour v6 (owner-approved 22 Dec 2026, prototype Settings and D-Settings): one page of groups, each card in its hue,
// the runs with their profile's hue and picture; "Devices and notifications" and "Levels" are their own short pages. Every
// group's old address (/settings?s=<id>, S7-26 #1659) still opens it alone, with a way back. Nothing is a table.
export const SECTIONS = [
  { id: "appearance", label: "Appearance" },
  { id: "device", label: "Devices and notifications" },
  { id: "runs", label: "Runs and profiles" },
  { id: "levels", label: "Levels" },
  { id: "people", label: "People" },
  { id: "signin", label: "Sign-in" },
] as const;
export type SectionId = (typeof SECTIONS)[number]["id"];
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
  const f = runFacts(r, useRunProfile(r.id, r.kind === "paper").data);
  const live = LIVE.includes(r.status);
  return (
    <li className={`ti-tile set-run ${live && r.kind === "paper" ? "" : "old "}pf-k-${f.kind}`} aria-current={on ? "true" : undefined}>
      <Ill kind={f.kind} />
      <span className="ti-words"><b className="run-name">{r.label ?? `Run ${r.id}`}</b>
        <span className="ti-sub">{r.kind === "paper" ? <><span className="kb-pchip">{f.chip}</span> </> : "replay · "}{STATUS[r.status] ?? r.status}{live ? "" : " · read-only"}{on ? " · shown now" : ""}</span>
        <span className="ti-sub num">{r.started_on ? day(r.started_on) : "not started"}{r.ended_on ? ` to ${day(r.ended_on)}` : ""} · {money(r.amount_usd)}</span></span>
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
        <p className="muted" style={{ fontSize: "var(--t-cap)", marginBottom: 0 }}>A level change never applies mid-session: it applies from the next open, and the results
          since your last change are shown on their own. Pause buying or sell everything on <Link to="/safety">Safety</Link>.</p>
      </section>

      <section className="set-runs" aria-labelledby="runs-h">
        <h3 id="runs-h">All runs ({runs.length})</h3>
        <p className="muted" style={{ fontSize: "var(--t-sm)", margin: 0 }}>Every old run stays read-only, so its record can't change.{runs.length > 1 ? " Pick one under \"Run shown\" above to look at it." : ""}</p>
        <ul className="ti-tiles" aria-label="All runs">{runs.map((r) => <RunTile key={r.id} r={r} on={r.id === run.id} />)}</ul>
        {/* page_map_v5.md section 7 (#1319): Start over is never the page's primary button. With a run in progress it sells
            that run's stocks and ends it; the wizard opens on a screen that says what it holds. */}
        <TileLink to="/start" tone={inProgress ? "red" : "blue"} className="startover-row" title="Start a new paper run" lead={<IconChip icon="refresh" />}
          sub={inProgress ? "Pick a profile. As your main run it sells every stock of the run in progress and ends it" : `Pick a profile: ${NAME} default, Guided, Flexible or Custom`} />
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
  const detail = engineDetail(overview?.heartbeat);
  const line = run.kind === "paper" ? bookLine((detail as { multi_day?: unknown } | null)?.multi_day, run.id) : null;
  const runRule = run.kind === "paper" ? experimentsFrom(detail).find((e) => e.level === plan.current && (e.capPct !== null || e.retirePct !== null)) ?? null : null;
  return (
    <section className="card ti-card tn-blue" aria-labelledby="lv-h">
      <CardHead icon="gauge" id="lv-h">The levels</CardHead>
      <p className="muted" style={{ fontSize: "var(--t-sm)", marginTop: 0 }}>What each level allows the rule that trades now: it buys the strongest stocks of the
        S&amp;P 500 and holds them overnight, for weeks. You change the level on the <Link to="/rule">Rule</Link> page.</p>
      <ul className="set-levels" aria-label="The levels">
        {(Object.keys(LEVELS) as Level[]).map((k) => {
          const b = BOOK_LEVELS[k], cur = k === plan.current;
          const cap = cur && runRule?.capPct != null ? runRule.capPct : b.capPct;
          const end = cur ? runEnd(overview, run)?.pct ?? b.endPct : b.endPct; // S7-10 (#1650): lib/endline
          return (
            <li key={k} className={cur ? "on" : undefined}>
              <b>{LEVELS[k].name}</b>{cur && <span className="muted"> · current</span>}
              <dl className="num">
                <div><dt>Most invested</dt><dd>{cap}%</dd></div>
                <div><dt>Most in one stock</dt><dd>{b.namePct}%</dd></div>
                <div><dt>Stocks</dt><dd>{b.names}</dd></div>
                <div><dt>One sector</dt><dd>{b.sectorPct}%</dd></div>
                <div><dt>Ends at</dt><dd>{end}% below peak</dd></div>
              </dl>
            </li>
          );
        })}
      </ul>
      {line && <p style={{ fontSize: "var(--t-sm)", marginBottom: 0 }}>This run now: {line.drawdownPct < 0.05 ? "at its peak" : `${Number(line.drawdownPct.toFixed(1))}% below its peak`},
        ends at {Number(line.endPct.toFixed(1))}% below its peak ({NAME}&apos;s own figure).</p>}
      <p className="muted" style={{ fontSize: "var(--t-cap)", marginBottom: 0 }}>{NAME} enforces these itself; the dashboard only shows them.
        The rule holds stocks overnight and for weeks. No level sells short or borrows: at most the whole pot is invested, and at
        least {BOOK_LEVELS.aggressive.cashPct}% stays in cash. At its end line, that far below the pot's peak, {NAME} sells everything and the run buys nothing more.</p>
    </section>
  );
}
