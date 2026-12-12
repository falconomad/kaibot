import { Link } from "react-router-dom";
import { useRunCtx } from "../components/Shell";
import { supa } from "../lib/api";
import type { Level } from "../lib/api";
import { levelPlan } from "../lib/derive";
import { BOOK_LEVELS, LEVELS } from "../lib/model";
import { bookLine } from "../lib/multiday";
import { experimentsFrom } from "../lib/experiment";
import { engineDetail } from "../components/Experiment";
import { Accordion } from "../components/Accordion";
import { day, money } from "../lib/fmt";
import { ErrorState } from "../components/States";
import { Controls } from "./Controls";
import { InstallApp } from "../components/InstallApp";
import { InviteCard } from "../components/InviteCard";
import { MfaCard } from "../components/MfaCard";
import { MotionCard } from "../components/MotionCard";
import { ThemeCard } from "../components/ThemeCard";
import { runInProgress } from "../lib/startover";

const STATUS: Record<string, string> = {
  scheduled: "starts at the next open", running: "running", paused: "paused (no new entries)", stopped: "stopped by you",
  ended: "ended", halted: "halted",
};

export function Settings() {
  const { run, runs, overview, overviewError, retryOverview, pickRun } = useRunCtx();
  const plan = levelPlan(run, overview?.segments);
  const live = ["scheduled", "running", "paused"].includes(run.status);
  const inProgress = runInProgress(runs) !== null;
  const detail = engineDetail(overview?.heartbeat);
  const line = run.kind === "paper" ? bookLine((detail as { multi_day?: unknown } | null)?.multi_day, run.id) : null;
  const runRule = run.kind === "paper" ? experimentsFrom(detail).find((e) => e.level === plan.current && (e.capPct !== null || e.retirePct !== null)) ?? null : null;
  return (
    <>
      <section className="card" aria-labelledby="run-h">
        <h2 id="run-h">This run</h2>
        <div className="kv">
          {/* v4: the header no longer has the run picker, so it sits here, in the old "Run" line (stakeholder, 16 Nov 2026:
              the pre-v4 Run & settings stays as it was). */}
          <span>Run</span><span /><span className="v">{runs.length > 1 && pickRun
            ? <select aria-label="Run shown" value={run.id} onChange={(e) => pickRun(Number(e.target.value))} style={{ maxWidth: "100%" }}>
                {runs.map((r) => <option key={r.id} value={r.id}>{r.label ?? `Run ${r.id}`}</option>)}
              </select>
            : run.label ?? `Run ${run.id}`}</span>
          <span>Status</span><span /><span className="v">{STATUS[run.status] ?? run.status}{run.end_reason ? ` · ${run.end_reason}` : ""}</span>
          <span>Pot at start</span><span /><span className="v">{money(run.amount_usd)}</span>
          <span>Started / ended</span><span /><span className="v">{run.started_on ? day(run.started_on) : "—"} / {run.ended_on ? day(run.ended_on) : "—"}</span>
          <span>Level now</span><span /><span className="v">{plan.current ? LEVELS[plan.current].name : "—"}</span>
          <span>Scheduled change</span><span /><span className="v">{plan.next ? `${LEVELS[plan.next.level].name} from ${day(plan.next.from_session)}` : "none"}</span>
        </div>
        <p className="muted" style={{ fontSize: 13, marginBottom: 0 }}>A level change never applies mid-session: it starts a new segment at the next open, so each
          level's statistics stay clean.</p>
      </section>

      {/* The controls need the overview: say so while it loads or if it failed, rather than leaving them out without a word. */}
      {run.kind === "paper" && live && (overview ? <Controls run={run} overview={overview} />
        : overviewError ? <ErrorState what="The run controls" error={overviewError} retry={retryOverview} />
        : <section className="card" aria-labelledby="ctl-h"><h2 id="ctl-h">Controls</h2><p className="skeleton" role="status">Loading…</p></section>)}

      {/* W4-05 (#1188): the limits that govern the book that trades now (the multi-day rule), from config/profiles.yaml
          and, for this run, the engine's own figures from its heartbeat. The day-rule table below is the retired rules'. */}
      <section className="card" aria-labelledby="lv-h">
        <h2 id="lv-h">The levels</h2>
        <p className="muted" style={{ fontSize: 14, marginTop: 0 }}>What each level allows the book that trades now: it buys the strongest stocks of the
          S&amp;P 500 and holds them overnight, for weeks.</p>
        <table className="list" tabIndex={0} aria-label="The levels">
          <thead><tr><th>Level</th><th className="r">Most invested</th><th className="r">Largest stock</th><th className="r">Stocks</th>
            <th className="r">One sector</th><th className="r">Daily stop</th><th className="r">Book ends at</th></tr></thead>
          <tbody>{(Object.keys(LEVELS) as Level[]).map((k) => {
            const b = BOOK_LEVELS[k], cur = k === plan.current;
            const cap = cur && runRule?.capPct != null ? runRule.capPct : b.capPct;
            const end = cur && line ? line.endPct : cur && runRule?.retirePct != null ? runRule.retirePct : b.endPct;
            return (
              <tr key={k} style={cur ? { background: "var(--paper)" } : undefined}>
                <td><b>{LEVELS[k].name}</b>{cur && <span className="muted"> · current</span>}</td>
                <td className="r num">{cap}%</td><td className="r num">{b.namePct}%</td><td className="r num">{b.names}</td>
                <td className="r num">{b.sectorPct}%</td><td className="r num">−{LEVELS[k].stop}%</td>
                <td className="r num">−{end}% from peak</td>
              </tr>
            );
          })}</tbody>
        </table>
        {line && <p style={{ fontSize: 14, marginBottom: 0 }}>This run now: {line.drawdownPct < 0.05 ? "at its peak" : `${Number(line.drawdownPct.toFixed(1))}% below its peak`},
          ends at {Number(line.endPct.toFixed(1))}% (the engine&apos;s figure).</p>}
        <p className="muted" style={{ fontSize: 13, marginBottom: 0 }}>The engine enforces these from config/profiles.yaml; the dashboard only shows them.
          The book holds stocks overnight and for weeks. No level sells short or borrows: at most the whole pot is invested, and at
          least {BOOK_LEVELS.aggressive.cashPct}% stays in cash. The daily stop blocks new buys for the rest of the day when the pot falls that much
          in one day; the book keeps what it holds. At its end line the book sells everything and the run buys nothing more.</p>
        <Accordion title="Retired day rules" hint="switched off; not trading">
          <table className="list" tabIndex={0} aria-label="Retired day rules">
            <thead><tr><th>Level</th><th className="r">Risk per trade</th><th className="r">Largest position</th>
              <th className="r">Positions</th><th className="r">Run ends at</th><th>Strategies</th></tr></thead>
            <tbody>{(Object.keys(LEVELS) as Level[]).map((k) => {
              const l = LEVELS[k];
              return (
                <tr key={k}>
                  <td><b>{l.name}</b></td>
                  <td className="r num">{l.risk}% ({money((run.amount_usd * l.risk) / 100)})</td>
                  <td className="r num">{l.pos}%</td><td className="r num">{l.maxPositions}</td>
                  <td className="r num">−{l.runDd}%</td><td className="muted lv-strat">{l.strategies}</td>
                </tr>
              );
            })}</tbody>
          </table>
          <p className="muted" style={{ fontSize: 13, marginBottom: 0 }}>These applied to the intraday rules, which bought and sold within the day and are
            switched off. They do not limit the book above.</p>
        </Accordion>
      </section>

      <section className="card" aria-labelledby="runs-h">
        <h2 id="runs-h">All runs</h2>
        <p className="muted" style={{ fontSize: 14 }}>Every old run stays read-only, so its record can't change. Pick a run in the Run menu above to look at it.</p>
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
        {/* #1319 (UI-01): a plain row, not the page's primary button. With a run in progress it sells that run's stocks
            and ends it; the wizard opens on a screen that says what it holds. */}
        <Link to="/start" className="more-row startover-row">
          <span><b>{inProgress ? "Start over…" : "Start a new run…"}</b>
            <span className="muted">{inProgress
              ? "Sells every stock of the run in progress and ends it, then starts a new run" : "A new amount and level"}</span></span>
        </Link>
      </section>

      <InstallApp />

      <ThemeCard />

      <MotionCard />

      {/* 0045: the owner invites people (stakeholder, 24 Nov 2026) */}
      <InviteCard />

      {/* Two-factor sign-in (#892; owner steps Dec, step 18) */}
      <MfaCard />

      <section className="card" aria-labelledby="acct-h" style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 16 }}>
        <div style={{ flex: "1 1 300px" }}>
          <h2 id="acct-h" style={{ marginBottom: 4 }}>Account</h2>
          <span className="muted" style={{ fontSize: 15 }}>Signed in as the owner · Alpaca paper account · data on Supabase</span>
        </div>
        <button className="full-sm" onClick={() => supa.auth.signOut()}>Sign out</button>
      </section>
    </>
  );
}

