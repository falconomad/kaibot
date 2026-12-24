import { Back } from "../components/Back";
import { type CheckState, LADDER, type LadderKey, NO_ROOM, TRADE_NOT_FOUND, TRADE_TABS, type TradeTab, fillRows, gateRows, ladder, noFills, notRecorded, nyTimes, partLine, sentence, tradeFacts, tradeWhen, whyRows } from "../lib/tradeview";
import { RULE_WHAT } from "../lib/rulewhat";
import { NAME } from "../brand/brand";
import { useQuery } from "@tanstack/react-query";
import { Fragment, useEffect } from "react";
import { Link, useLocation, useParams, useSearchParams } from "react-router-dom";
import { RoomTranscript } from "../components/Room";
import type { Trade, TradeDetail } from "../lib/api";
import { money, R, signedMoney, tone} from "../lib/fmt";
import { exitText, ruleName } from "../lib/explain";
import { ErrorState } from "../components/States";
import { RuleName } from "../components/RuleName";
import { PageSkeleton } from "../components/PageSkeleton";
import { StockBadge } from "../components/StockBadge";
import { releaseTile, tradeQuery, useSharedName } from "../lib/sharedTile";
import { StockSummary } from "../components/StockSummary";
import { experimentsOf } from "../components/Experiment";
import { usePageName, useRunCtx } from "../components/Shell";
import { useDrawOnView } from "../lib/motion";
import { findExperiment } from "../lib/experiment";
import { TONE_ICON } from "../components/Tone";
import { runFacts, useRunProfile } from "../profiles/runs";
import { KIND_COLOUR, KIND_ICON } from "../profiles/colour";
import type { Tone } from "../components/Tiles";
import { FactStrip, ListCard, ListRow, SectionHead } from "../components/Cards";
import { FoldRow } from "../components/StockParts";
import { stockName } from "../lib/portfolioview";
import "./trade.css";
import "../profiles/badge.css";

const LADDER_INK: Record<LadderKey, string> = { target: "var(--gain)", entry: "var(--ink)", stop: "var(--loss)", exit: "var(--sea)" };
// Price ladder: entry, stop, target and exit on one vertical price scale (lib/tradeview.ts): the zones as wide bands, the
// names and prices in a column at their right.
export function Ladder({ t }: { t: Trade }) {
  const l = ladder(t), w = LADDER.band;
  return (
    <svg viewBox={`0 0 ${LADDER.W} ${LADDER.H}`} style={{ width: "100%", maxWidth: 360, display: "block" }} role="img" aria-label={l.label}>
      {l.reward && <rect x="0" y={l.reward.y} width={w} height={l.reward.h} fill="var(--gain-tint)" />}
      {l.risk && <rect x="0" y={l.risk.y} width={w} height={l.risk.h} fill="var(--loss-tint)" />}
      {l.placed.map((p) => (
        <g key={p.k}>
          <line x1="0" x2={w} y1={p.y} y2={p.y} stroke={LADDER_INK[p.k]} strokeWidth="1.5" strokeDasharray={p.k === "exit" ? "4 3" : undefined} />
          <path d={`M${w + 2},${p.y} L${LADDER.label - 4},${p.ly}`} stroke="var(--rule-strong)" fill="none" />
          <text x={LADDER.label} y={p.ly + 4} fill="var(--slate)" className="num axis">{p.name} <tspan fill="var(--ink)" fontWeight="600">{p.text}</tspan></text>
        </g>
      ))}
    </svg>
  );
}

/** The ladder, drawn in once it is in view (owner, 4 Dec 2026; lib/motion.ts useDrawOnView; app.css .ladder-in). */
function LadderIn({ t }: { t: Trade }) {
  const [viewRef, drawState] = useDrawOnView<HTMLDivElement>();
  return <div className="ladder-in" ref={viewRef} data-draw={drawState}><Ladder t={t} /></div>;
}

const TAB_LOOK: Record<TradeTab, [icon: string, tone: Tone]> = { why: ["eye", "cyan"], gate: ["safety", "green"], room: ["book", "violet"], fills: [TONE_ICON.doc, "blue"] };
const CHECK_INK: Record<CheckState, string> = { pass: "var(--pass)", warn: "var(--warn-text)", fail: "var(--fail)" };

function Tab({ id, d }: { id: TradeTab; d: TradeDetail }) {
  const t = d.trade, replay = d.run.kind === "replay";
  if (id === "why") {
    const w = whyRows(t, replay);
    return (
      <div className="kv" style={{ gridTemplateColumns: "1fr auto" }}>
        {w.rows.map(([k, v]) => <Fragment key={k}><span>{k}</span><span className="v">{v}</span></Fragment>)}
        {w.none && <span className="muted" style={{ gridColumn: "1 / -1" }}>{w.none}</span>}
        {w.replay && <span className="muted" style={{ gridColumn: "1 / -1", fontSize: "var(--t-cap)" }}>{w.replay}</span>}
      </div>
    );
  }
  if (id === "gate") {
    const g = gateRows(d);
    if (!g) return <p className="muted">{notRecorded("The record of the checks", replay)}</p>;
    return (
      <>
        <p className="muted" style={{ marginTop: 0, fontSize: "var(--t-sm)" }}>{g.lead}</p>
        <table className="list" tabIndex={0} aria-label="Checks before the order"><thead><tr><th>Check</th><th>Result</th><th className="r">Actual</th><th className="r">Limit</th></tr></thead>
          <tbody>{g.rows.map((r) => (
            <tr key={r.k}><td>{r.name}</td><td className={r.state === "pass" ? "" : "loss"} style={{ color: CHECK_INK[r.state] }}>{r.text}</td>
              <td className="r num">{r.actual}</td><td className="r num">{r.limit}</td></tr>
          ))}</tbody>
        </table>
      </>
    );
  }
  if (id === "room") {
    if (!d.room) return <p className="muted">{replay ? notRecorded("The news check", true) : NO_ROOM}</p>;
    return <RoomTranscript s={d.room} trade={{ id: t.id, qty: t.qty, pnl_usd: t.pnl_usd, risk_usd: t.risk_usd, exit_reason: t.exit_reason, exit_ts: t.exit_ts }} />;
  }
  if (!d.fills.length) return <p className="muted">{noFills(replay)}</p>;
  return (
    <table className="list" tabIndex={0} aria-label="Fills and costs"><thead><tr><th>Time</th><th>Side</th><th className="r">Qty</th><th className="r">Broker</th><th className="r">{NAME}'s estimate</th><th className="r">Fees</th></tr></thead>
      <tbody>{fillRows(d).map((f, i) => <tr key={i}><td className="num">{f.time}</td><td>{f.side}</td><td className="r num">{f.qty}</td>
        <td className="r num">{f.venue}</td><td className="r num">{f.shadow}</td><td className="r num">{f.fees}</td></tr>)}</tbody>
    </table>
  );
}

export function TradeDetailPage() {
  const { id } = useParams();
  const beats = useRunCtx()?.overview?.heartbeat;
  const [params] = useSearchParams();
  const initial = TRADE_TABS.find(([k]) => k === params.get("tab"))?.[0] ?? "why";
  // A closed trade no longer changes: kept for minutes instead of refetching on every focus (lib/sharedTile.ts, shared with
  // the holding row that fetches it before it navigates)
  const q = useQuery(tradeQuery(id));
  // D7-1 (#1660): the shared tile and ticker, only when a holding row opened this page (lib/sharedTile.ts); released a
  // moment after the page is left, so Back pairs them with the same row
  const sym = q.data?.trade.symbol ?? "";
  const tileVt = useSharedName(sym, "tile"), symVt = useSharedName(sym, "sym");
  useEffect(() => (sym ? () => releaseTile(sym) : undefined), [sym]);
  usePageName(useLocation().pathname, sym ? `${sym} · Portfolio` : null); // the tab's title, and what a screen reader says
  const rp = useRunProfile(q.data?.run.kind === "paper" ? q.data.run.id : null);
  if (q.isPending) return <PageSkeleton page="position" />; // D7-10 (#1669)
  if (q.isError) return <ErrorState what="This trade" error={q.error} retry={() => q.refetch()} />;
  if (!q.data) return <section className="card"><p style={{ marginTop: 0 }}>{TRADE_NOT_FOUND}</p><Link to="/positions">Portfolio</Link></section>;
  const d = q.data, t = d.trade;
  const exp = findExperiment(t.strategy, experimentsOf(beats));
  return (
    <>
      <Back to="/positions" label="Portfolio" />
      <section className="lc" aria-label="This trade">
        <div className="lc-top td-head"><StockBadge symbol={t.symbol} size={44} vt={tileVt} />
          <span className="lc-words"><h1>{stockName(t.symbol)}</h1><span className="lc-line"><span style={symVt}>{t.symbol}</span> · {ruleName(t.strategy)} · {t.exit_ts ? "closed" : "open"}</span><span className="lc-sub num">{tradeWhen(d)}</span></span>
          <span className="td-result num"><b className={tone(t.pnl_usd)}>{signedMoney(t.pnl_usd)}</b><small>{R(t.pnl_usd, t.risk_usd)}</small></span></div>
        <FactStrip facts={tradeFacts(t)} />
      </section>
      <section className="lc sp-card" aria-label="Its prices">
        {/* draws in on mount: zones and price lines grow from the left, labels fade in after them (app.css .ladder-in) */}
        <LadderIn t={t} />
      </section>
      <SectionHead>The trade</SectionHead>
      <ListCard>
        <ListRow icon="clock" tone="amber" title="Why it closed" sub={<span title={t.exit_reason ? `code: ${t.exit_reason}` : undefined}>{sentence(exitText(t.exit_reason))} {nyTimes(t)}</span>} />
        <ListRow icon="sliders" tone="cyan" title={<RuleName code={t.strategy} exp={exp} limits />} sub={RULE_WHAT[t.strategy] ? `It ${RULE_WHAT[t.strategy]}` : undefined} />
        <ListRow icon="gauge" tone="red" title="Risk (1R)" end={<span className="sp-value num">{money(t.risk_usd)}</span>} />
        {rp.data !== undefined && d.run.kind === "paper" && (() => { const f = runFacts(d.run, rp.data);
          return <ListRow icon={KIND_ICON[f.kind]} tone="blue" title="Profile" end={<span className={`kb-pchip ${KIND_COLOUR[f.kind]}`}>{f.chip}</span>} />; })()}
      </ListCard>
      <SectionHead>How it was decided</SectionHead>
      <ListCard>{TRADE_TABS.map(([k, l]) => <FoldRow key={k} id={`trade-${k}`} icon={TAB_LOOK[k][0]} tone={TAB_LOOK[k][1]} title={l} sub={partLine(k, d)} open={initial === k && params.has("tab")}><Tab id={k} d={d} /></FoldRow>)}</ListCard>
      <StockSummary symbol={t.symbol} level="h2" />
    </>
  );
}
