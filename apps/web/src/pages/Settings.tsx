import { Suspense, lazy } from "react";
import { Link } from "react-router-dom";
import { useRunCtx } from "../components/Shell";
import { supa } from "../lib/api";
import type { Level, Run } from "../lib/api";
import { levelPlan } from "../lib/derive";
import { BOOK_LEVELS, LEVELS } from "../lib/model";
import { bookLine } from "../lib/multiday";
import { experimentsFrom } from "../lib/experiment";
import { engineDetail } from "../components/Experiment";
import { Accordion } from "../components/Accordion";
import { day, money } from "../lib/fmt";
import { InstallApp } from "../components/InstallApp";
import { InviteCard } from "../components/InviteCard";
import { MfaCard } from "../components/MfaCard";
import { MotionCard } from "../components/MotionCard";
import { ThemeCard } from "../components/ThemeCard";
import { NAME } from "../brand/brand";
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

export function Settings() {
  const { run, runs, overview, pickRun } = useRunCtx();
  const plan = levelPlan(run, overview?.segments);
  const detail = engineDetail(overview?.heartbeat);
  const line = run.kind === "paper" ? bookLine((detail as { multi_day?: unknown } | null)?.multi_day, run.id) : null;
  const inProgress = runs.some((r) => r.kind === "paper" && LIVE.includes(r.status));
  const runRule = run.kind === "paper" ? experimentsFrom(detail).find((e) => e.level === plan.current && (e.capPct !== null || e.retirePct !== null)) ?? null : null;
  return (
    <>
      <h1 className="page-title">Settings</h1>




      {/* page_map_v5.md section 7 (#1322): short sections in this order, each a heading over its cards */}
      <h2 className="section-h" id="set-appearance">Appearance</h2>
      <ThemeCard />
      <MotionCard />

      <h2 className="section-h" id="set-device">This device</h2>
      <InstallApp />
      {/* Web push (decision 28, #1233): lazy, nothing of it in the first load */}
      <Suspense fallback={null}><PushCard /></Suspense>

      {/* 0045: the owner invites people (stakeholder, 24 Nov 2026) */}
      <h2 className="section-h" id="set-people">People</h2>
      <InviteCard />

      {/* Two-factor sign-in (#892; owner steps Dec, step 18) */}
      <h2 className="section-h" id="set-signin">Sign-in</h2>
      <MfaCard />

      <h2 className="section-h" id="set-runs">Runs</h2>
      <section className="card" aria-labelledby="run-h">
        <h2 id="run-h">This run</h2>
        <p className="settings-lead" style={{ marginTop: 0 }}>{runSentence(run, plan.current)}</p>
        {/* #1335 a: two sentences, not a record card ("Status: running", "Started / ended: … / —", "Scheduled change: none") */}
        <p className="settings-lead" style={{ marginTop: 0 }}>{runStateSentence(run, plan.next ? { level: plan.next.level, from: plan.next.from_session } : null)}</p>
        {runs.length > 1 && pickRun && (
          <label className="run-pick" style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", marginBottom: 8 }}>
            <span>Run shown</span>
            <select aria-label="Run shown" value={run.id} onChange={(e) => pickRun(Number(e.target.value))} style={{ maxWidth: "100%" }}>
              {runs.map((r) => <option key={r.id} value={r.id}>{r.label ?? `Run ${r.id}`}</option>)}
            </select>
          </label>
        )}
        <p className="muted" style={{ fontSize: "var(--t-cap)", marginBottom: 0 }}>A level change never applies mid-session: it applies from the next open, and the results
          since your last change are shown on their own.</p>
      </section>
      {/* page_map_v5.md section 7: Pause and Sell everything moved to the Safety page (pages/Health.tsx) */}
      <p className="muted settings-safety" style={{ margin: 0 }}>Pause buying or sell everything on <Link to="/safety">Safety</Link>.</p>

      <section className="card" aria-labelledby="runs-h">
        <h2 id="runs-h">All runs ({runs.length})</h2>
        <p className="muted" style={{ fontSize: "var(--t-sm)" }}>Every old run stays read-only, so its record can't change. Pick one under "Run shown" above to look at it.</p>
        <table className="list" tabIndex={0} aria-label="All runs">
          <thead><tr><th>Run</th><th>Kind</th><th>Status</th><th className="r">Amount</th><th>From</th><th>To</th></tr></thead>
          <tbody>{runs.map((r) => (
            <tr key={r.id} style={r.id === run.id ? { background: "var(--paper)" } : undefined}>
              <td className="run-name"><b>{r.label ?? `Run ${r.id}`}</b></td><td className="muted">{r.kind}</td>
              <td className="run-status">{STATUS[r.status] ?? r.status}{["scheduled", "running", "paused"].includes(r.status) ? "" : <span className="muted"> · read-only</span>}</td>
              <td className="r num">{money(r.amount_usd)}</td>
              <td className="num">{r.started_on ? day(r.started_on) : "—"}</td><td className="num">{r.ended_on ? day(r.ended_on) : "—"}</td>
            </tr>))}</tbody>
        </table>
        {/* page_map_v5.md section 7 (#1319): Start over is a plain row here, never the page's primary button. With a run in
            progress it sells that run's stocks and ends it; the wizard opens on a screen that says what it holds. */}
        <Link to="/start" className="more-row startover-row">
          <span><b>Start over…</b>
            <span className="muted">{inProgress ? "Sells every stock of the run in progress and ends it, then starts a new run" : "A new amount and level"}</span></span>
          <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M9 6 L15 12 L9 18" /></svg>
        </Link>
      </section>

      {/* W4-05 (#1188): the limits that govern the book that trades now (the multi-day rule), from config/profiles.yaml
          and, for this run, the engine's own figures from its heartbeat. The day-rule table below is the retired rules'. */}
      <section className="card" aria-labelledby="lv-h">
        <h2 id="lv-h">The levels</h2>
        <p className="muted" style={{ fontSize: "var(--t-sm)", marginTop: 0 }}>What each level allows the rule that trades now: it buys the strongest stocks of the
          S&amp;P 500 and holds them overnight, for weeks.</p>
        <table className="list" tabIndex={0} aria-label="The levels">
          <thead><tr><th>Level</th><th className="r">Most invested</th><th className="r">Most in one stock</th><th className="r">Stocks</th>
            <th className="r">One sector</th><th className="r">Ends at</th></tr></thead>
          <tbody>{(Object.keys(LEVELS) as Level[]).map((k) => {
            const b = BOOK_LEVELS[k], cur = k === plan.current;
            const cap = cur && runRule?.capPct != null ? runRule.capPct : b.capPct;
            const end = cur && line ? line.endPct : cur && runRule?.retirePct != null ? runRule.retirePct : b.endPct;
            return (
              <tr key={k} style={cur ? { background: "var(--paper)" } : undefined}>
                <td><b>{LEVELS[k].name}</b>{cur && <span className="muted"> · current</span>}</td>
                <td className="r num">{cap}%</td><td className="r num">{b.namePct}%</td><td className="r num">{b.names}</td>
                <td className="r num">{b.sectorPct}%</td>
                <td className="r num">{end}% below peak</td>
              </tr>
            );
          })}</tbody>
        </table>
        {line && <p style={{ fontSize: "var(--t-sm)", marginBottom: 0 }}>This run now: {line.drawdownPct < 0.05 ? "at its peak" : `${Number(line.drawdownPct.toFixed(1))}% below its peak`},
          ends at {Number(line.endPct.toFixed(1))}% below its peak ({NAME}&apos;s own figure).</p>}
        <p className="muted" style={{ fontSize: "var(--t-cap)", marginBottom: 0 }}>{NAME} enforces these itself; the dashboard only shows them.
          The rule holds stocks overnight and for weeks. No level sells short or borrows: at most the whole pot is invested, and at
          least {BOOK_LEVELS.aggressive.cashPct}% stays in cash. At its end line, that far below the pot's peak, {NAME} sells everything and the run buys nothing more.</p>
        <Accordion title="Retired day rules" hint="switched off; not trading">
          <table className="list" tabIndex={0} aria-label="Retired day rules">
            <thead><tr><th>Level</th><th className="r">Risk per trade</th><th className="r">Most in one stock</th>
              <th className="r">Positions</th><th className="r">Ends at (below peak)</th><th>Rules</th></tr></thead>
            <tbody>{(Object.keys(LEVELS) as Level[]).map((k) => {
              const l = LEVELS[k];
              return (
                <tr key={k}>
                  <td><b>{l.name}</b></td>
                  <td className="r num">{l.risk}% ({money((run.amount_usd * l.risk) / 100)})</td>
                  <td className="r num">{l.pos}%</td><td className="r num">{l.maxPositions}</td>
                  <td className="r num">{l.runDd}%</td><td className="muted lv-strat">{l.strategies}</td>
                </tr>
              );
            })}</tbody>
          </table>
          <p className="muted" style={{ fontSize: "var(--t-cap)", marginBottom: 0 }}>These applied to the intraday rules, which bought and sold within the day and are
            switched off. They do not limit the rule above.</p>
        </Accordion>
      </section>

      <h2 className="section-h" id="set-account">Account</h2>
      <section className="card" aria-labelledby="acct-h" style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 16 }}>
        <div style={{ flex: "1 1 300px" }}>
          <h2 id="acct-h" style={{ marginBottom: 4 }}>Account</h2>
          <span className="muted" style={{ fontSize: "var(--t-sm)" }}>Signed in as the owner · Alpaca paper account · data on Supabase</span>
          <span className="muted" style={{ display: "block", fontSize: "var(--t-cap)", marginTop: 4 }}>Signing out also turns off notifications on this device.</span>
        </div>
        {/* W6-31 (#1599): signing out also stops this device's notifications (lib/pushcheck.pushSignOut) */}
        <button className="full-sm" onClick={() => { void import("../lib/pushcheck").then((m) => m.pushSignOut(), () => null).finally(() => supa.auth.signOut()); }}>Sign out</button>
      </section>
    </>
  );
}

