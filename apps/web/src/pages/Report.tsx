import { useQuery } from "@tanstack/react-query";
import { Fragment, useState } from "react";
import { Link } from "react-router-dom";
import { useRunCtx } from "../components/Shell";
import { onTabKeys, tabProps } from "../lib/a11y";
import { api, type AttributionGroup } from "../lib/api";
import { DIM_LABEL, FLAG_TEXT, dayVsBenchmarks, etToday, evidenceVerdict, flagged, fmtR, haltResolved, haltText } from "../lib/derive";
import { MIN_VETOES, roomAbVerdict } from "../lib/roomview";
import { clock, day, money, pct, R, signedMoney, tone } from "../lib/fmt";
import { exitText, ruleLabel, ruleName, vetoText } from "../lib/explain";
import { Empty, ErrorState, RuleName } from "../components/States";
import { Accordion } from "../components/Accordion";
import { HaltTag } from "../components/Experiment";
import { STALE, poll } from "../lib/poll";
import type { Heartbeat } from "../lib/api";
import { Skeleton } from "../components/Skeleton";
import { StockBadge, StockCell } from "../components/StockBadge";
import { companyName } from "../lib/companies";
import { NAME } from "../brand/brand";
import { dayFills, dayResult, tapeBefore } from "../lib/reportday";
import { reasonText } from "../lib/multiday";
import { FAILSAFE_STOP, failsafeCoid } from "../lib/tapesales";

const strat = ruleName;

/** S30: the daily report card. Available once the engine closes the session (~16:00 ET, 22:00 CET). */
function DayCard({ runId, beat }: { runId: number; beat: Heartbeat | undefined }) {
  const [session, setSession] = useState<string | undefined>();
  // A past session's report card never changes once written; today's (or "latest") is refreshed after the close.
  const past = !!session && session < etToday();
  const q = useQuery({ queryKey: ["report", runId, session], queryFn: () => api.report(runId, session),
    staleTime: past ? STALE.immutable : STALE.daily });
  // W4-01 (#1184): the day's result is the ledger's close-to-close change (the series Home and Positions read, same
  // cache key as useBook); the multi-day path's fills of the session are its buys and sells
  // S7-1 (#1642): a second reader of Results' query; retryOnMount: false so mounting here never restarts a failed call
  // (that restart sent Results back to its skeleton, unmounted this card and failed again, about 9 calls a second)
  const series = useQuery({ queryKey: ["equity_series", runId], queryFn: () => api.equitySeries(runId), staleTime: STALE.daily, retry: false, retryOnMount: false });
  const shown = q.data?.session ?? null;
  const fillsQ = useQuery({ queryKey: ["report-fills", runId, shown], enabled: !!shown, retry: false,
    queryFn: () => api.tape(runId, 500, tapeBefore(shown!)), staleTime: shown && shown < etToday() ? STALE.immutable : STALE.daily });
  if (q.isPending) return <section className="card" aria-label="Daily report card"><Skeleton /></section>;
  if (q.isError) return <ErrorState what="The daily report card" error={q.error} retry={() => q.refetch()} />;
  const r = q.data;
  if (!r.session) return (
    <section className="card">
      <h2>Daily report card</h2>
      <p className="muted">No finished session yet. The first report appears after the engine closes a full session, about 16:00 ET (22:00 CET).</p>
    </section>
  );
  const res = dayResult(r, series.data);
  const b = dayVsBenchmarks(r, res.pct);
  const fills = dayFills(fillsQ.data, r.session);
  const trades = r.trades ?? [];
  const closed = trades.filter((t) => t.pnl_usd !== null);
  const best = [...closed].sort((a, c) => (c.pnl_usd ?? 0) - (a.pnl_usd ?? 0))[0];
  const worst = [...closed].sort((a, c) => (a.pnl_usd ?? 0) - (c.pnl_usd ?? 0))[0];
  const verdict = b.beatSpy && b.beatCash ? "ahead of the S&P 500 and cash" : b.beatCash ? "ahead of cash, behind the S&P 500"
    : b.beatSpy ? "ahead of the S&P 500, behind cash" : "behind the S&P 500 and cash";
  return (
    <section className="card" aria-labelledby="day-h">
      <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
        <h2 id="day-h" style={{ margin: 0 }}>{day(r.session)}</h2>
        <span className="spacer" />
        <label className="muted" style={{ fontSize: "var(--t-sm)" }}>Day{" "}
          <select value={r.session} onChange={(e) => setSession(e.target.value)}>
            {r.sessions.map((s) => <option key={s} value={s}>{day(s)}</option>)}
          </select>
        </label>
      </div>
      {series.isPending ? <p className="skeleton" role="status">Loading the day's result…</p> : (<>
      <p className="verdict" style={{ marginTop: 8 }}><span className={tone(res.pnl)}>{signedMoney(res.pnl)} · {pct(b.potPct)}</span>, {verdict}.</p>
      <p className="muted" style={{ fontSize: "var(--t-sm)", margin: "4px 0 0" }}>
        {res.marked ? "The pot at this close against the close before, holdings at their closing prices" : series.isError ? "Realised from sales only: the pot's closes could not be read" : "Realised from sales only: the ledger has no close for this day"}
        {" · "}S&amp;P 500 {pct(b.spyPct)} · cash {pct(b.cashPct, 3)}</p>
      {res.marked && <p className="muted" style={{ fontSize: "var(--t-sm)", margin: "2px 0 0" }}>Realised from sales that day: <span className={tone(res.realised)}>{signedMoney(res.realised)}</span></p>}
      </>)}
      {fills.length > 0 && (<>
        <h3 style={{ fontSize: "var(--t-sm)", margin: "16px 0 6px" }}>Buys and sells that day ({fills.length} fill{fills.length === 1 ? "" : "s"})</h3>
        <ul className="rows" aria-label="Buys and sells that day">{fills.map((f, i) => (
          <li key={`${f.coid ?? f.activity ?? ""}-${f.ts}-${i}`}><div className="row">
            <StockBadge symbol={f.symbol} size={36} />
            <span className="row-mid"><b>{f.side === "buy" ? "Bought" : "Sold"} {f.symbol}</b><span className="muted">{f.qty} share{f.qty === 1 ? "" : "s"} at {money(f.venue_px)}{f.side === "sell" ? ` · ${reasonText(failsafeCoid(f.coid) ? FAILSAFE_STOP : f.exit_reason)}` : ""} · {clock(f.filled_at ?? f.ts)}</span></span>
          </div></li>))}</ul>
      </>)}
      {fillsQ.isError && <ErrorState compact what="The day's buys and sells" error={fillsQ.error} retry={() => fillsQ.refetch()} />}
      {(trades.length > 0 || !fills.length) && <h3 style={{ fontSize: "var(--t-sm)", margin: "16px 0 6px" }}>{fills.length ? "Day trades (retired day rules)" : "Trades that day"}</h3>}
      {trades.length ? (
        <ul className="rows" aria-label="Trades that day">{trades.map((t) => (
          <li key={t.id}><Link to={`/positions/${t.id}`} className="row">
            <StockBadge symbol={t.symbol} size={36} />
            <span className="row-mid"><b>{t.symbol}</b><span className="muted">{strat(t.strategy)} · {exitText(t.exit_reason)} · {clock(t.entry_ts)}</span></span>
            <span className="row-end num"><b className={tone(t.pnl_usd)}>{signedMoney(t.pnl_usd)}</b><span className="muted">{R(t.pnl_usd, t.risk_usd)}</span></span>
          </Link></li>))}</ul>
      ) : fills.length ? null : fillsQ.isPending ? <p className="skeleton" role="status">Loading…</p>
        : <p className="muted">No buys or sells this session.</p>}
      <Accordion title="More about this day" hint="broker vs shadow, setups, shadow rules, halts">
      <div className="kv">
        <span>Broker vs shadow P&amp;L</span><span /><span className="v">{signedMoney(r.day?.pnl_venue)} / {signedMoney(r.day?.pnl_shadow)} <span className="muted">(the worse is reported)</span></span>
        <span>Setups seen / taken</span><span /><span className="v">{r.signals?.live ?? 0} / {r.signals?.approved ?? 0}</span>
      </div>
      {best && worst && best.id !== worst.id && (
        <p className="muted" style={{ fontSize: "var(--t-sm)", margin: 0 }}>Best {best.symbol} {signedMoney(best.pnl_usd)} · worst {worst.symbol} {signedMoney(worst.pnl_usd)}</p>
      )}
      <p className="muted" style={{ fontSize: "var(--t-cap)", margin: 0 }}>One day says almost nothing about an edge. Read the evidence counter, not the daily colour.</p>
      {(r.vetoes?.length ?? 0) > 0 && (<>
        <h3 style={{ fontSize: "var(--t-sm)", margin: "16px 0 6px" }}>Setups not taken, and why</h3>
        <div className="kv">{r.vetoes!.map((v) => (<Fragment key={v.reason}><span>{vetoText(v.reason)}</span><span /><span className="v">{v.n}</span></Fragment>))}</div>
      </>)}

      {(r.shadow?.length ?? 0) > 0 && (<>
        <h3 style={{ fontSize: "var(--t-sm)", margin: "16px 0 6px" }}>Shadow strategies (never traded, counterfactual after costs)</h3>
        <table className="list" tabIndex={0} aria-label="Shadow strategies (never traded, counterfactual after costs)">
          <thead><tr><th>Time (ET)</th><th>Strategy</th><th>Stock</th><th className="r">Would have made</th><th className="r">R</th></tr></thead>
          <tbody>{r.shadow!.map((s, i) => (
            <tr key={i}><td className="num">{clock(s.ts)}</td><td className="muted">{strat(s.strategy)}</td><td><StockCell symbol={s.symbol} sub={companyName(s.symbol)} /></td>
              <td className={`r num ${tone(s.pnl_usd)}`} title={s.veto ? `code: ${s.veto}` : undefined}>{s.pnl_usd === null ? (s.veto ? vetoText(s.veto) : "—") : signedMoney(s.pnl_usd)}</td>
              <td className="r num">{fmtR(s.r)}</td></tr>))}</tbody>
        </table>
      </>)}

      {(r.halts?.length ?? 0) > 0 && (<>
        <h3 style={{ fontSize: "var(--t-sm)", margin: "16px 0 6px" }}>Halts</h3>
        <ul style={{ margin: 0, paddingLeft: 18 }}>{r.halts!.map((h, i) => (
          <li key={i}><span className="num">{clock(h.ts)}</span> <span>{haltText(h)}</span><HaltTag x={h} all={r.halts!} />
            {haltResolved(h, beat?.ts) && <> <span className="tag allow" title="The engine's heartbeat came back after this halt">resolved</span></>}</li>))}</ul>
      </>)}
      </Accordion>
    </section>
  );
}

/** S29: the evidence counter with a confidence interval. */
function EvidenceCard({ runId }: { runId: number }) {
  const q = useQuery({ queryKey: ["evidence", runId], queryFn: () => api.evidence(runId), ...poll(60_000) });
  const v = evidenceVerdict(q.data);
  const e = q.data;
  return (
    <section className="card" aria-labelledby="ev-h" aria-busy={q.isPending}>
      <h2 id="ev-h">Day-trade evidence counter</h2>
      {/* W-8 (#885): kb_evidence counts closed day trades (kaibot.trade) of the retired day rules only */}
      <p className="muted" style={{ fontSize: "var(--t-sm)", marginTop: 0 }}>Closed day trades of the retired day rules. The rule that trades now holds stocks for
        weeks and is not counted here; whether any rule may trade real money is on <Link to="/rule#evidence">Rule › Evidence</Link>.</p>
      {q.isError && <ErrorState compact what="The evidence counter" error={q.error} retry={() => q.refetch()} />}
      {q.isPending && <p className="skeleton" role="status">Loading…</p>}
      {/* Only real numbers: while loading or after an error the counter would read "0 / 900" and "No closed trades yet". */}
      {e && (<>
      <div className="kv">
        <span>Closed day trades</span><span /><span className="v">{e?.n ?? 0}</span>
        <span>Average trade</span><span /><span className="v">{fmtR(e?.mean_r)}</span>
        <span>95% interval</span><span /><span className="v">{e?.ci_lo === null || e?.ci_lo === undefined ? "—" : `${fmtR(e.ci_lo)} … ${fmtR(e.ci_hi)}`}</span>
        <span>t-stat</span><span /><span className="v">{e?.t?.toFixed(2) ?? "—"}</span>
        <span>Sessions</span><span /><span className="v">{e?.sessions ?? 0}</span>
      </div>
      <p className={tone(v.tone === "gain" ? 1 : v.tone === "loss" ? -1 : 0)} style={{ fontSize: "var(--t-sm)", marginBottom: 0 }}>{v.text}</p>
      {e.by_strategy.length > 1 && (
        <p className="muted" style={{ fontSize: "var(--t-cap)" }}>{e.by_strategy.map((s) => `${ruleLabel(s.strategy)}: ${s.n} trades, ${fmtR(s.mean_r)}`).join(" · ")}</p>
      )}
      </>)}
    </section>
  );
}

function GroupTable({ rows }: { rows: AttributionGroup[] }) {
  return (
    <table className="list" tabIndex={0} aria-label="Evidence counter">
      <thead><tr><th>Group</th><th className="r">Trades</th><th className="r">P&amp;L</th><th className="r">Avg R</th><th className="r">Win rate</th><th className="r">t</th><th>Flag</th></tr></thead>
      <tbody>{rows.map((g) => (
        <tr key={g.dim + g.key}>
          <td title={g.dim === "strategy" || g.dim === "exit_reason" ? `code: ${g.key}` : undefined}>{g.dim === "strategy" ? <RuleName code={g.key} /> : g.dim === "exit_reason" ? exitText(g.key) : g.key}</td>
          <td className="r num">{g.n}</td><td className={`r num ${tone(g.pnl)}`}>{signedMoney(g.pnl)}</td>
          <td className="r num">{fmtR(g.mean_r)}</td><td className="r num">{(g.win * 100).toFixed(0)}%</td>
          <td className="r num">{g.t?.toFixed(2) ?? "—"}</td>
          <td>{g.flag && <span className={`tag ${g.flag === "kill" ? "veto" : "downgrade"}`} title={FLAG_TEXT[g.flag]}>{g.flag}</span>}</td>
        </tr>))}</tbody>
    </table>
  );
}

/** S31: weekly attribution with automatic flags. Flags inform the quant; they never switch anything off. */
function Attribution({ runId }: { runId: number }) {
  const [weeks, setWeeks] = useState(4);
  const [dim, setDim] = useState("strategy");
  const q = useQuery({ queryKey: ["attribution", runId, weeks], queryFn: () => api.attribution(runId, weeks), staleTime: STALE.daily });
  const a = q.data;
  const flags = a ? flagged(a.groups) : [];
  const weeksList = a ? [...new Set(a.weekly.map((w) => w.week))] : [];
  return (
    <section className="card" aria-labelledby="attr-h">
      <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
        <h2 id="attr-h" style={{ margin: 0 }}>Where the P&amp;L comes from</h2>
        <span className="spacer" />
        <div className="tabs" role="tablist" onKeyDown={onTabKeys} aria-label="Period">
          {[[4, "4 weeks"], [13, "13 weeks"], [520, "All"]].map(([w, l]) => (
            <button key={w} {...tabProps(weeks === w)} onClick={() => setWeeks(Number(w))}>{l}</button>))}
        </div>
      </div>
      {q.isPending ? <Skeleton /> : q.isError ? <ErrorState compact what="Attribution" error={q.error} retry={() => q.refetch()} /> : !a || a.n === 0 ? (
        <Empty>No closed trades in this period. Try a longer period.</Empty>
      ) : (<>
        <p className="muted" style={{ fontSize: "var(--t-sm)" }}>{a.n} closed trades since {day(a.since.slice(0, 10))}. A <b>kill</b> flag means ≥ 20 trades with t ≤ −2;
          {" "}<b>watch</b> means losing on average over ≥ 10. Flags are prompts to investigate, never automatic changes.</p>
        {flags.length > 0 && (
          <div className="banner warn" role="status">
            <b>{flags.length} flagged:</b> {flags.slice(0, 6).map((f) => `${DIM_LABEL[f.dim] ?? f.dim} ${f.dim === "strategy" ? strat(f.key) : f.key} (${f.flag})`).join(", ")}
          </div>
        )}
        <div className="tabs" role="tablist" onKeyDown={onTabKeys} aria-label="Group by" style={{ margin: "12px 0" }}>
          {Object.entries(DIM_LABEL).map(([k, l]) => <button key={k} {...tabProps(dim === k)} onClick={() => setDim(k)}>{l}</button>)}
        </div>
        <GroupTable rows={a.groups.filter((g) => g.dim === dim)} />
        {weeksList.length > 1 && (<>
          <h3 style={{ fontSize: "var(--t-sm)", margin: "16px 0 6px" }}>By week</h3>
          <table className="list" tabIndex={0} aria-label="By week">
            <thead><tr><th>Week of</th>{[...new Set(a.weekly.map((w) => w.strategy))].map((s) => <th key={s} className="r">{strat(s)}</th>)}</tr></thead>
            <tbody>{weeksList.map((wk) => (
              <tr key={wk}><td className="num">{day(wk)}</td>
                {[...new Set(a.weekly.map((w) => w.strategy))].map((s) => {
                  const w = a.weekly.find((x) => x.week === wk && x.strategy === s);
                  return <td key={s} className={`r num ${tone(w?.pnl)}`}>{w ? `${signedMoney(w.pnl)} (${w.n})` : "—"}</td>;
                })}</tr>))}</tbody>
          </table>
        </>)}
      </>)}
    </section>
  );
}


const usd3 = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `$${v.toFixed(v < 10 ? 3 : 2)}`);

/** S36: room vs rules-only. The rules-only arm is every candidate traded at full size (counterfactual, scored at day end). */
function RoomAbCard({ runId }: { runId: number }) {
  const [weeks, setWeeks] = useState(13);
  const q = useQuery({ queryKey: ["room_ab", runId, weeks], queryFn: () => api.roomAb(runId, weeks), staleTime: STALE.daily, ...poll(300_000) });
  const ab = q.data;
  const v = roomAbVerdict(ab);
  const st = ab?.by_status ?? {};
  const noAnswer = (st.timeout ?? 0) + (st.invalid ?? 0) + (st.error ?? 0);
  return (
    <section className="card" aria-labelledby="ab-h">
      <div style={{ display: "flex", gap: 12, alignItems: "center", flexWrap: "wrap" }}>
        <h2 id="ab-h" style={{ margin: 0 }}>Room vs rules-only</h2>
        <span className="spacer" />
        <div className="tabs" role="tablist" onKeyDown={onTabKeys} aria-label="Period">
          {[[4, "4 weeks"], [13, "13 weeks"], [520, "All"]].map(([w, l]) => (
            <button key={w} {...tabProps(weeks === w)} onClick={() => setWeeks(Number(w))}>{l}</button>))}
        </div>
      </div>
      {q.isPending ? <p className="skeleton" role="status">Loading…</p> : q.isError ? <ErrorState compact what="Room vs rules-only" error={q.error} retry={() => q.refetch()} /> : !ab || ab.n === 0 ? (
        <p className="muted">No agent-room sessions in this period. Dip-reversal candidates that pass every rule go to the room from M3 on;
          until then every trade is rules-only.</p>
      ) : (<>
        <p className={tone(v.tone === "gain" ? 1 : v.tone === "loss" ? -1 : 0)} style={{ fontSize: "var(--t-sm)", marginTop: 10 }}>{v.text}</p>
        <div className="kv">
          <span>Candidates sent to the room</span><span /><span className="v">{ab.n}</span>
          <span className="muted">answered · no answer · rules-only</span><span /><span className="v muted">{st.done ?? 0} · {noAnswer} · {st.skipped ?? 0}</span>
          <span>Allowed (full size)</span><span /><span className="v">{ab.allow.n} · <span className={tone(ab.allow.pnl)}>{signedMoney(ab.allow.pnl)}</span> · {fmtR(ab.allow.mean_r)} avg</span>
          <span>Downgraded (half size)</span><span /><span className="v">{ab.downgrade.n} · <span className={tone(ab.downgrade.pnl)}>{signedMoney(ab.downgrade.pnl)}</span>
            <span className="muted"> vs full size {signedMoney(ab.downgrade.cf_pnl)}</span></span>
          <span>Vetoed: would have made</span><span /><span className="v">{ab.veto.n} · <span className={tone(ab.veto.cf_pnl)}>{signedMoney(ab.veto.cf_pnl)}</span> · {fmtR(ab.veto.mean_r)} avg</span>
          <span className="muted">losses avoided · winners missed</span><span /><span className="v muted">{ab.veto.n_loss_avoided} ({money(ab.veto.loss_avoided)}) · {ab.veto.n_win_missed} ({money(ab.veto.win_missed)})</span>
          {ab.no_answer.n > 0 && (<><span>No answer (no trade): would have made</span><span /><span className={`v ${tone(ab.no_answer.cf_pnl)}`}>{ab.no_answer.n} · {signedMoney(ab.no_answer.cf_pnl)}</span></>)}
          <span>Veto lift <span className="muted">(allowed R − vetoed R)</span></span><span />
          <span className="v">{v.lift ? `${fmtR(v.lift.diff)} [${fmtR(v.lift.lo)} … ${fmtR(v.lift.hi)}]` : "—"}
            <span className="muted"> n {ab.allow.n_closed}/{ab.veto.n_cf}</span></span>
          <span>Room arm vs rules-only arm</span><span />
          <span className="v"><span className={tone(ab.arms.room_pnl)}>{signedMoney(ab.arms.room_pnl)}</span> vs <span className={tone(ab.arms.rules_pnl)}>{signedMoney(ab.arms.rules_pnl)}</span>
            <span className="muted"> on {ab.arms.n}</span></span>
          <span>LLM spend <span className="muted">(triage + room, all runs)</span></span><span /><span className="v">{usd3(ab.spend.llm_usd)}</span>
          <span>Spend per avoided loss</span><span /><span className="v">{usd3(ab.spend.per_loss_avoided)}</span>
        </div>
        <div className="prog" aria-hidden="true" style={{ marginTop: 12 }}><i style={{ width: `${Math.min(1, ab.veto.n_cf / MIN_VETOES) * 100}%` }} /></div>
        <p className="muted" style={{ fontSize: "var(--t-cap)", marginBottom: 0 }}>{Math.min(ab.veto.n_cf, MIN_VETOES)} / {MIN_VETOES} vetoes with a known outcome before any verdict.
          Counterfactuals use the same cost model at full size, scored after the close. The room is never replayed: it is judged forward only.</p>
      </>)}
    </section>
  );
}

/** S48: results split by config version. A chapter is one applied version of the Strategy settings (0 = level defaults). */
function ChaptersCard({ runId }: { runId: number }) {
  const q = useQuery({ queryKey: ["chapters", runId], queryFn: () => api.chapters(runId), staleTime: STALE.daily });
  return (
    <section className="card" aria-labelledby="ch-h">
      <h2 id="ch-h">Chapters</h2>
      <p className="muted" style={{ fontSize: "var(--t-sm)", marginTop: 0 }}>Each time you apply new Strategy settings, a new chapter starts at the next open, so each setup is judged on its own trades.
        The go-live review judges one frozen setup only.</p>
      {q.isPending ? <Skeleton /> : q.isError ? <p className="muted" style={{ fontSize: "var(--t-sm)" }}>Chapters aren't available yet: {String((q.error as Error).message)}</p>
        : !q.data.length ? <Empty>No chapters yet. Everything so far ran on the level's defaults.</Empty> : (
        <table className="list" tabIndex={0} aria-label="Chapters">
          <thead><tr><th>Chapter</th><th>Dates</th><th className="r">Trades</th><th className="r">P&amp;L</th><th className="r">Mean R</th><th className="r">t</th><th>Verdict</th></tr></thead>
          <tbody>{q.data.map((c) => {
            const early = c.too_early || c.n_trades < 30;
            return (
              <tr key={c.version}>
                <td><b>{c.version === 0 ? "Level defaults" : `Version ${c.version}`}</b></td>
                <td className="num">{c.from ? day(c.from.slice(0, 10)) : "—"} – {c.to ? day(c.to.slice(0, 10)) : "now"}</td>
                <td className="r num">{c.n_trades}</td>
                <td className={`r num ${tone(c.pnl_usd)}`}>{signedMoney(c.pnl_usd)}</td>
                <td className="r num">{fmtR(c.mean_r)}</td>
                <td className="r num">{c.t_stat === null || c.t_stat === undefined ? "—" : c.t_stat.toFixed(2)}</td>
                <td>{early ? <span className="chapter-tag">too early to judge</span> : <span className="muted">{c.n_trades} trades</span>}</td>
              </tr>
            );
          })}</tbody>
        </table>
      )}
      <p className="muted" style={{ fontSize: "var(--t-cap)", marginBottom: 0 }}>Under 30 trades a chapter says nothing about an edge. Narrow settings slow the evidence a lot.</p>
    </section>
  );
}

/** #1321: the retired day-rule sections, as they were on Report. Results shows them in one closed fold ("Older"),
 *  owner's choice 2A: kept, not deleted, until the retired pages are gone. */
export function RetiredReport() {
  const { run, overview } = useRunCtx();
  return (
    <>
      {run.kind === "replay" && <p className="muted" style={{ margin: 0 }}>Replay: these numbers come from past data, not live paper trading.</p>}
      <DayCard runId={run.id} beat={overview?.heartbeat.find((h) => h.process === "engine")} />
      <Accordion title="Day-trade evidence counter" hint="retired day rules"><EvidenceCard runId={run.id} /></Accordion>
      <Accordion title="What worked, and what did not"><Attribution runId={run.id} /></Accordion>
      {run.kind === "paper" && <Accordion title="Agent room"><RoomAbCard runId={run.id} /></Accordion>}
      {run.kind === "paper" && <Accordion title="Chapters" hint="settings versions"><ChaptersCard runId={run.id} /></Accordion>}
      <Accordion title="How to read this">
        <p style={{ fontSize: "var(--t-sm)", margin: 0 }}>The report is ready after each session closes (16:00 ET, 22:00 CET). Every number is after costs and uses the
          worse of the broker's fills and {NAME}'s shadow cost model. Expect 4–5 losing days in 10. Whether a rule may ever trade real money is
          decided by the go / no-go test of its live paper record (<Link to="/rule#evidence">Rule › Evidence</Link>), not by one good day. Pot start {money(run.amount_usd)}.</p>
      </Accordion>
    </>
  );
}

/** The page as it was before Results (#1321). `/report` now opens Results; kept for its tests and for the fold. */
export function Report() {
  return (
    <>
      <h1 className="page-title">Report</h1>
      <RetiredReport />
    </>
  );
}
