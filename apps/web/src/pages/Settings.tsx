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

// S7-26 (#1659): Settings is a short list of rows; each opens its own short page (/settings?s=<section>), with a way
// back. Nothing is a table any more: the runs and the levels are stacked rows that fit a 390 px phone. One Sign out:
// More's on phones, the account menu's (⚙) from 761 px.
export const SECTIONS = [
  { id: "appearance", label: "Appearance", line: "Theme and motion" },
  { id: "device", label: "This device", line: "Install the app, notifications, speed" },
  { id: "people", label: "People", line: "Invite someone" },
  { id: "signin", label: "Sign-in", line: "Two-factor sign-in" },
  { id: "runs", label: "Runs and profiles", line: "This run, all runs, start a new paper run" },
  { id: "levels", label: "Levels", line: "What each level allows" },
] as const;
export type SectionId = (typeof SECTIONS)[number]["id"];
const isSection = (v: string | null): v is SectionId => SECTIONS.some((x) => x.id === v);

const Chevron = () => <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M9 6 L15 12 L9 18" /></svg>;

export function Settings() {
  const [params] = useSearchParams();
  const s = params.get("s");
  const section = isSection(s) ? s : null;
  // a section opens at its top, and the list again where the page starts
  useEffect(() => { if (section) window.scrollTo?.(0, 0); }, [section]);
  if (!section) return (
    <>
      <h1 className="page-title">Settings</h1>
      <nav aria-label="Settings" className="card more-list settings-list">
        {SECTIONS.map((x) => (
          <Link key={x.id} to={`/settings?s=${x.id}`} className="more-row">
            <span><b>{x.label}</b><span className="muted">{x.line}</span></span><Chevron />
          </Link>
        ))}
      </nav>
      <p className="muted settings-account" style={{ fontSize: "var(--t-sm)", margin: 0 }}>Signed in as the owner · paper money only, never real money</p>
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
      <section className="card" aria-labelledby="run-h">
        <h2 id="run-h">This run</h2>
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

      <section className="card" aria-labelledby="runs-h">
        <h2 id="runs-h">All runs ({runs.length})</h2>
        <p className="muted" style={{ fontSize: "var(--t-sm)" }}>Every old run stays read-only, so its record can't change.{runs.length > 1 ? " Pick one under \"Run shown\" above to look at it." : ""}</p>
        {/* S7-26: stacked rows, not a six-column table, so nothing is cut at 390 px */}
        <ul className="set-rows" aria-label="All runs">
          {runs.map((r) => (
            <li key={r.id} className={r.id === run.id ? "on" : undefined} aria-current={r.id === run.id ? "true" : undefined}>
              <span className="set-row-main"><b className="run-name">{r.label ?? `Run ${r.id}`}</b>
                <span className="muted run-status">{r.kind} · {STATUS[r.status] ?? r.status}{LIVE.includes(r.status) ? "" : " · read-only"}</span>
                <span className="muted num">{r.started_on ? day(r.started_on) : "not started"}{r.ended_on ? ` to ${day(r.ended_on)}` : ""}</span></span>
              <span className="set-row-end num">{money(r.amount_usd)}</span>
            </li>))}
        </ul>
        {/* page_map_v5.md section 7 (#1319): Start over is a plain row here, never the page's primary button. With a run in
            progress it sells that run's stocks and ends it; the wizard opens on a screen that says what it holds. */}
        <Link to="/start" className="more-row startover-row">
          <span><b>Start a new paper run</b>
            <span className="muted">{inProgress ? "Pick a profile. As your main run it sells every stock of the run in progress and ends it" : `Pick a profile: ${NAME} default, Guided, Flexible or Custom`}</span></span>
          <Chevron />
        </Link>
      </section>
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
    <section className="card" aria-labelledby="lv-h">
      <h2 id="lv-h">The levels</h2>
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
