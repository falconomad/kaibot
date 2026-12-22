// Home's second file: what stands under the pot, the chart and the holdings ("What to know" with its details, a new run's
// banner, the daily note, a replay's last trades). Out of the first load (its size budget) and asked for beside the first
// figures (main.tsx, pages/Home.tsx loadLow), so on a phone it is there before the page is scrolled to it.
import { Link, useNavigate } from "react-router-dom";
import { NAME } from "../brand/brand";
import type { Level, Overview, Run, Trade } from "../lib/api";
import type { Book } from "../lib/book";
import type { HealthEvent } from "../lib/journalstop";
import { exitText, ruleName } from "../lib/explain";
import { R, clock, dateEt, money, pct, px, shares, signedMoney, timeBoth, tone } from "../lib/fmt";
import { SAME_AMOUNT_NOTE, vsSameText, vsSpyText } from "../lib/marks";
import { LEVELS } from "../lib/model";
import { PRICE_SOURCE } from "../lib/ownernotes";
import { SPY_PRICE_ONLY } from "../lib/spydividend";
import { type StartState, startState } from "../lib/startstate";
import { DEST } from "../routes";
import { RuleExperiment } from "./Experiment";
import { LimitMeters } from "./LimitMeters";
import { type EngineChip, type RunCtx, useRunCtx } from "./Shell";
import { HomeStatus, NewRunRow, StatusChip } from "./StatusRows";
import { StockCell } from "./StockBadge";

export { DailyNoteCard } from "./DailyNote";

const Chevron = () => (
  <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M9 6 L15 12 L9 18" /></svg>
);

/** "What to know": the facts of the day as rows, then Details. The figures are Home's own (pages/Home.tsx). */
export function Know({ run, overview, risk, meters, chip, book, events, newer, onShow, spyAt, spyPct, spyGap, vsSpy, vsSame, samePct, capPct, endPct }: {
  run: Run; overview: Overview; risk: RunCtx["risk"]; meters: RunCtx["meters"]; chip: EngineChip; book: Book | undefined; events: HealthEvent[] | undefined;
  newer: Run | null; onShow?: () => void; spyAt: Parameters<typeof vsSpyText>[1]; spyPct: number; spyGap: Parameters<typeof vsSpyText>[3];
  vsSpy: number; vsSame: number | null; samePct: number | null; capPct: number | null; endPct: number | null }) {
  return (
    <section className="home-know" aria-labelledby="know-h">
      <div className="home-head"><h2 id="know-h">What to know</h2></div>
      <div className="status-rows">
        {newer && <NewRunRow next={newer} overview={overview} onShow={onShow} />}
        <HomeStatus run={run} overview={overview} risk={risk} engineLive={chip.live} engine={chip} book={book} events={events} />
        <details className="home-details">
          <summary className="status-row"><StatusChip icon="bars" tone="info" /><span className="status-text"><b>Details</b><span className="muted">Against the S&amp;P 500, real money, the rule</span></span><Chevron /></summary>
          <div className="home-details-body">
            <div className="kv">
              <span title={SPY_PRICE_ONLY}>S&amp;P 500 (SPY) price, same start{spyAt === "close" ? " (last close)" : ""}</span><span /><span className="v num">{pct(spyPct)}</span>
              <span>{vsSpyText(vsSpy, spyAt, false, spyGap)}</span><span /><span className="v num">{money(Math.abs(vsSpy))}</span>
              {vsSame !== null && samePct !== null && <>
                <span title={SAME_AMOUNT_NOTE}>The same amount in SPY (at the pot&apos;s invested share){spyAt === "close" ? " (last close)" : ""}</span><span /><span className="v num">{pct(samePct)}</span>
                <span>{vsSameText(vsSame, spyAt, false, spyGap)}</span><span /><span className="v num">{money(Math.abs(vsSame))}</span>
              </>}
            </div>
            {vsSame !== null && <p className="muted" style={{ fontSize: "var(--t-cap)", margin: "var(--sp-2) 0 0" }}>The same amount in SPY: {SAME_AMOUNT_NOTE.split(": ")[0]}.</p>}
            {meters?.limits && run.kind === "paper" && (
              <div className="phone-only meters meters-home" aria-label="Limits">
                <LimitMeters meters={meters} />
              </div>
            )}
            {/* Third audit, W-8 (#885): the old "Evidence toward the go-live bar" counted the retired day rules' trades against
                900, 3 months and t 3, and "Rules for <level>" listed the day rules' risk per trade and daily stop. The rule
                that trades books no trade rows, so those figures never moved. The verdict is the engine's (Go / no-go), and
                the limits shown are the running rule's own, from the heartbeat. */}
            <section aria-labelledby="bar-h">
              <h3 id="bar-h">Good enough for real money?</h3>
              {/* W4-06 (audit 4, #1220): the true state. The gate counts closed trades on the current code; the rule that trades
                  books none and the count starts again at each release, so the gate cannot judge it. */}
              <p style={{ fontSize: "var(--t-sm)", margin: 0 }}>No rule trades real money unless it passes its pass mark. The test counts closed
                trades on the current version; the rule that trades now books none, so it can neither pass nor fail there, and real money
                stays barred for it. Its paper run is judged by how closely it tracks its replay instead. Details: <Link to="/rule#evidence">Rule › Evidence</Link>.</p>
            </section>
            {run.kind === "paper" && <p className="muted price-source" style={{ fontSize: "var(--t-sm)", margin: 0 }}>{PRICE_SOURCE}</p>}
            {/* Third audit, W-19 (#887): the pot is not the broker's account total */}
            {run.kind === "paper" && <p className="muted pot-inside" style={{ fontSize: "var(--t-sm)", margin: 0 }}>The pot is the {money(run.amount_usd).replace(/\.00$/, "")} this run
              started with, and what became of it. It sits inside a larger paper account at the broker, so the broker&apos;s own total is higher.</p>}
            <p className="muted" style={{ fontSize: "var(--t-sm)", margin: 0 }}>Reported P&amp;L is the worse of broker fills and the stricter cost model.
              {run.kind === "paper" && <> Pause buying or sell everything on <Link to="/safety">Safety</Link>.</>}</p>
            {/* #1332 d: the rule's limits live on the Rule page; the two places a new reader needs are rows, not links in text */}
            <ul className="rows home-detail-rows">
              <li><Link to={DEST.rule} className="row"><span className="row-mid"><b>Rule and its limits</b><span className="muted">
                {[capPct != null ? `up to ${capPct}% invested` : null,
                  endPct != null ? `ends at ${Number(endPct.toFixed(1))}% below its peak` : null].filter(Boolean).join(" · ")
                  || `what ${NAME} follows, and what you can change`}</span></span><Chevron /></Link></li>
              <li><Link to="/how" className="row"><span className="row-mid"><b>How {NAME} decides</b><span className="muted">Seven steps, in plain words</span></span><Chevron /></Link></li>
            </ul>
          </div>
        </details>
      </div>
    </section>
  );
}

export const Starting = ({ run, overview }: { run: Run; overview: Overview }) => <StartBanner state={startState(run, overview)} />;

/** A new run between "Start paper run" and its first session: the true state, never "waits for the engine" while the
 *  engine's heartbeat is fresh. */
export function StartBanner({ state: s }: { state: StartState }) {
  if (s.kind === "none") return null;
  const what = s.kind !== "scheduled" && s.amount !== null
    ? <><b className="num">{money(s.amount)}</b>{s.level && LEVELS[s.level as Level] ? <> at <b>{LEVELS[s.level as Level].name}</b></> : null}</> : null;
  if (s.kind === "queued_waiting") return (
    <div className="banner warn" role="status">A new run{what ? <> of {what}</> : null} is queued. It waits for the engine: its last heartbeat is more than
      90 seconds old.</div>
  );
  if (s.kind === "queued_selling") return (
    <div className="banner" role="status">A new run{what ? <> of {what}</> : null} is waiting: the old run's sale is not complete yet, buys are blocked.</div>
  );
  if (s.kind === "queued_online") return (
    <div className="banner" role="status">A new run{what ? <> of {what}</> : null} is queued. The engine is online and picks it up within about 10 seconds.</div>
  );
  const when = s.marketOpen ? "the market is open, so it starts within a minute or two"
    : s.nextOpen ? `starts at the next open, ${dateEt(s.nextOpen)}, ${timeBoth(s.nextOpen)}` : "starts at the next open";
  return (
    <div className="banner" role="status">
      <b>The engine has accepted it.</b> {s.online ? <>Scheduled: {when}.</>
        : <>Scheduled: it starts at the next open, if the engine is running then (its last heartbeat is more than 90 seconds old).</>}
    </div>
  );
}

export function TradeRows({ rows }: { rows: Trade[] }) {
  const nav = useNavigate();
  const beats = useRunCtx()?.overview?.heartbeat;
  return (
    <table className="list" tabIndex={0} aria-label="Trades">
      <thead><tr><th>Stock</th><th>Time (ET)</th><th className="hide-sm">Why it closed</th><th className="r hide-sm">Entry → exit</th><th className="r">P&amp;L</th><th className="r">R</th><th className="hide-sm">Room</th></tr></thead>
      <tbody>
        {rows.map((t) => (
          <tr key={t.id} className="click" tabIndex={0} aria-label={`${t.symbol} trade on ${dateEt(t.entry_ts)}: open details`}
            onClick={() => nav(`/positions/${t.id}`)}
            onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); nav(`/positions/${t.id}`); } }}>
            <td title={`code: ${t.strategy}`}><StockCell symbol={t.symbol} sub={`${shares(t.qty)} · ${ruleName(t.strategy)}`} />
              <RuleExperiment code={t.strategy} beats={beats} /></td>
            <td className="num muted">{dateEt(t.entry_ts)} {clock(t.entry_ts)}</td>
            <td className="muted hide-sm" title={t.exit_reason ? `code: ${t.exit_reason}` : undefined}>{exitText(t.exit_reason)}</td>
            <td className="r num hide-sm">{px(t.entry_px)} → {t.exit_px === null ? "open" : px(t.exit_px)}</td>
            <td className={`r num ${tone(t.pnl_usd)}`}>{signedMoney(t.pnl_usd)}</td>
            <td className="r num">{R(t.pnl_usd, t.risk_usd)}</td>
            <td className="hide-sm">{t.verdict && <span className={`tag ${t.verdict}`}>{t.verdict}</span>}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
