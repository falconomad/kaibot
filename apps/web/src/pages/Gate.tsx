// S41: the go/no-go review. Read-only: the verdict is computed by the engine from stored trades against the
// pre-registered bar (config/gate.yaml) and written to an append-only table. This page has no controls that change
// anything, and there is no live-trading switch anywhere in Kaibot (paper only).
import "./gate.css";
import { RULE_WHAT } from "../lib/rulewhat";
import { useQuery } from "@tanstack/react-query";
import { useRunCtx } from "../components/Shell";
import { api, type GateStrategy } from "../lib/api";
import { acrossReleases, gateOverallText, gateRows, gateStatusText } from "../lib/gateview";
import { dateEt, day, money, timeBoth } from "../lib/fmt";
import { V3_RULES, ruleName } from "../lib/explain";
import { engineDetail, experimentsOf } from "../components/Experiment";
import { baseRule, findExperiment, multiDayFrom, type Experiment } from "../lib/experiment";
import { Empty, ErrorState, RuleName } from "../components/States";
import { Skeleton } from "../components/Skeleton";
import { Accordion } from "../components/Accordion";
import { BAR } from "../lib/model";
import { STALE, poll } from "../lib/poll";
import { NAME } from "../brand/brand";

/** The review's overall word in the guide's words (content_guide.md 2.2). */
const overallWord = (o: string) => o === "keep collecting" ? "Still collecting: not enough weeks to judge yet." : o === "kill" ? "Failed" : o === "discuss" ? "Passed: a written discussion" : o;

const STATE_TEXT = { pass: "pass", fail: "fail", unknown: "unknown", provisional: "on track (provisional)", pending: "not yet" };

/** Third audit, W-8 (#885), production's report of 4 Dec 2026: the rule that trades now (a daily-path rule, in the
 *  heartbeat's multi_day.rules, or an Engine v3 rule) books no closed trades, so its card said "900 more needed before
 *  it can pass" and "bar ≥ 900" under a verdict card that says it can neither pass nor fail here. Such a rule's card
 *  leaves the closed-trade count out: no trades to go, no progress bar, no trade-count row. */
const bookless = (name: string, daily: ReadonlySet<string>) => daily.has(baseRule(name)) || (V3_RULES as readonly string[]).includes(baseRule(name));

function StrategyCard({ name, st, exp, daily }: { name: string; st: GateStrategy; exp: Experiment | null; daily: ReadonlySet<string> }) {
  const s = gateStatusText(st.status);
  const done = Math.min(st.n_trades / Math.max(st.n_trades + st.trades_to_go, 1), 1);
  const noTrades = bookless(name, daily);
  return (
    <section className="card" aria-labelledby={`g-${name}`}>
      <div style={{ display: "flex", flexWrap: "wrap", gap: "var(--sp-2)", alignItems: "center", justifyContent: "space-between" }}>
        <h2 id={`g-${name}`} style={{ margin: 0 }}><RuleName code={name} exp={exp} /></h2>
        <span className={`tag gate-${s.tone}`}>{s.label}</span>
      </div>
      {noTrades
        ? <p className="muted" style={{ fontSize: "var(--t-sm)" }}>This rule holds stocks for weeks and books no closed trades in this report, so the trade count does not apply to it.</p>
        : <>
          <p className="muted" style={{ fontSize: "var(--t-sm)" }}>
            {st.n_trades.toLocaleString("en-US")} trades on the current code · {money(st.pnl_usd)} after costs
            {st.trades_to_go > 0 && <> · {st.trades_to_go.toLocaleString("en-US")} more needed before it can pass</>}
          </p>
          <div className="bar-track" role="img" aria-label={`${Math.round(done * 100)}% of the required trades`}><i style={{ width: `${done * 100}%` }} /></div>
        </>}
      {st.kills.length > 0 && <ul className="loss" style={{ fontSize: "var(--t-sm)" }}>{st.kills.map((k) => <li key={k}>Failed: {k}</li>)}</ul>}
      <ul className="check-list" aria-label="The pass mark, test by test">
        {gateRows(st).filter((r) => !(noTrades && r.key === "trades")).map((r) => (
          <li key={r.key}><span className={`st ${r.state}`}>{STATE_TEXT[r.state]}</span>
            <span><b style={{ fontWeight: 600 }}>{r.label}</b><br /><span className="muted num">now {r.value} · pass mark {r.limit}</span></span></li>
        ))}
      </ul>
      <p className="muted" style={{ fontSize: "var(--t-cap)", marginBottom: 0 }}>
        {st.excluded_older_code > 0 && <>{st.excluded_older_code} older trades on earlier code don't count. </>}
        {st.random_missing_days && st.random_missing_days.length > 0 && <>No random baseline for {st.random_missing_days.length} trading day(s), so that row stays unknown. </>}
        Every test raises the pass mark: {Math.max(st.n_trials, 1)} idea{Math.max(st.n_trials, 1) === 1 ? "" : "s"} tested so far.
      </p>
    </section>
  );
}

/** #210 follow-up: the Engine v3 rules' ten-year verdicts (decision 15), each with its honest tag. */
function V3Verdicts({ exps }: { exps: Experiment[] }) {
  return (
    <section className="card" aria-labelledby="v3-h">
      <h2 id="v3-h">The rules tested: the ten-year test</h2>
      <p className="muted desk-only" style={{ marginTop: 0, fontSize: "var(--t-sm)" }}>Each rule is tested on ten years of past prices, after costs, before it may trade on paper.
        A rule that fails never trades real money.</p>
      <ul className="v3-list">
        {V3_RULES.map((k) => (
          <li key={k}><b><RuleName code={k} exp={findExperiment(k, exps)} /></b>
            <div className="muted desk-only" style={{ fontSize: "var(--t-sm)" }}>{RULE_WHAT[k]}</div></li>
        ))}
      </ul>
    </section>
  );
}

/** The go / no-go report. #1339 (UI-15): no page of its own any more; the Rule page shows it under its closed row
 *  "Other rules tested" (`embedded`: no page title, the headings one level down). /gate redirects to the Rule page. */
export function Gate({ embedded = false }: { embedded?: boolean }) {
  const { run, overview } = useRunCtx();
  const exps = experimentsOf(overview?.heartbeat);
  const daily = new Set((multiDayFrom(engineDetail(overview?.heartbeat))?.rules ?? []).map((r) => baseRule(r.rule)));
  // The engine writes one report after each close: cache it for minutes, poll gently.
  const q = useQuery({ queryKey: ["gate", run.id], queryFn: () => api.gate(run.id), staleTime: STALE.daily, ...poll(300_000) });
  if (q.isPending) return <Skeleton />;
  if (q.isError) return <ErrorState what="The real-money review" error={q.error} retry={() => q.refetch()} />;
  const latest = q.data.latest;
  const strategies = Object.entries(latest?.report.strategies ?? {});
  const trades = strategies.reduce((n, [, st]) => n + st.n_trades, 0);
  const across = acrossReleases(overview?.daily ?? [], q.data.history, latest);
  return (
    <>
      {!embedded && <h1 className="page-title">Good enough for real money?</h1>}
      <section className="card" aria-labelledby="gate-h">
        <h2 id="gate-h" className="sr-only">The verdict</h2>
        <p className="verdict">{latest ? gateOverallText(latest.overall) : `No review yet. ${NAME} writes one after each session closes.`}</p>
        {/* W-8 (#885): no "N / 900" here: that bar counts closed trades, and the rule that trades now books none */}
        {latest && (
          <div className="kv" style={{ marginTop: "var(--sp-3)" }}>
            <span>Closed trades on the current code</span><span /><span className="v num">{trades.toLocaleString("en-US")}</span>
            {/* W4-06 (#1220): the counts above start again at each release; the run's own count does not */}
            {across && across.current !== null && <><span>Sessions on the current code</span><span /><span className="v num">
              {across.current}{across.frozenSince ? ` (since ${dateEt(across.frozenSince)})` : ""}</span></>}
            {across && across.sessions > 0 && <><span>Sessions in this run, all releases</span><span /><span className="v num" data-note="gate-across">
              {across.sessions}{across.since ? ` since ${day(across.since)}` : ""} · {across.releases} code version{across.releases === 1 ? "" : "s"}</span></>}
          </div>
        )}
        <p className="muted" style={{ fontSize: "var(--t-sm)" }}>This report counts closed trades. The rule that trades now holds stocks for weeks and books no
          trades in it, so it can neither pass nor fail here; real money stays barred for it (its ten-year verdict is below). The
          review's count starts again with each new version of {NAME}; the run's own sessions are counted across them.</p>
        <p style={{ fontSize: "var(--t-sm)", marginBottom: 0 }}><b>There is no go-live button.</b><span className="desk-only"> {NAME} trades paper only; passing the pass mark opens a written discussion.</span></p>
      </section>
      <V3Verdicts exps={exps} />
      {latest && (strategies.length
        ? strategies.map(([k, st]) => (
          <Accordion key={k} title={<RuleName code={k} exp={findExperiment(k, exps)} plain />} hint={gateStatusText(st.status).label}>
            <StrategyCard name={k} st={st} exp={findExperiment(k, exps)} daily={daily} />
          </Accordion>))
        : <section className="card"><Empty>The latest review judged no rule: none traded on the current version yet.</Empty></section>)}
      {q.data.history.length > 1 && (
        <Accordion title="Verdict history" hint={`${q.data.history.length} reports`}>
          <ul className="check-list">
            {q.data.history.slice(0, 20).map((h) => (
              <li key={h.id}><span className="st">{day(h.session)}</span>
                <span>{overallWord(h.overall)}<br /><span className="muted">{Object.entries(h.n_trades ?? {}).map(([k, n]) => `${ruleName(k)}: ${n}`).join(" · ")}</span></span></li>
            ))}
          </ul>
        </Accordion>
      )}
      <Accordion title="How the day rules' pass mark was fixed">
        <p style={{ margin: 0, fontSize: "var(--t-sm)" }}>The pass mark was fixed before any of these weeks were traded: ≥ {BAR.trades} trades over ≥ {BAR.months} months, t &gt; {BAR.t} after costs,
          deflated Sharpe &gt; 0, above the {BAR.randomPct}th percentile of 1,000 random entries, a higher Sharpe than SPY, and never further below peak than the level allows.{" "}
          {NAME} computes this report and it can't be edited afterwards.</p>
        {latest && (
          <p className="muted" style={{ fontSize: "var(--t-cap)", margin: 0 }}>
            Review for {day(latest.session)} · computed {timeBoth(latest.ts)}
            {latest.report.frozen_since && <> · this version since {dateEt(latest.report.frozen_since)}</>}
          </p>
        )}
      </Accordion>
    </>
  );
}
