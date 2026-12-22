import { type CheckState, LADDER, type LadderKey, NO_ROOM, TRADE_NOT_FOUND, TRADE_TABS, type TradeTab, fillRows, gateRows, ladder, noFills, notRecorded, tradeWhen, whyRows } from "../lib/tradeview";
import { RULE_WHAT } from "../lib/rulewhat";
import { NAME } from "../brand/brand";
import { useQuery } from "@tanstack/react-query";
import { Fragment, useEffect } from "react";
import { Link, useLocation, useParams, useSearchParams } from "react-router-dom";
import { RoomTranscript } from "../components/Room";
import type { Trade, TradeDetail } from "../lib/api";
import { clock, money, px, R, signedMoney, tone} from "../lib/fmt";
import { exitText, ruleName } from "../lib/explain";
import { ErrorState, RuleName } from "../components/States";
import { Accordion } from "../components/Accordion";
import { PageSkeleton } from "../components/PageSkeleton";
import { StockBadge } from "../components/StockBadge";
import { releaseTile, tradeQuery, useSharedName } from "../lib/sharedTile";
import { companyName } from "../lib/companies";
import { StockSummary } from "../components/StockSummary";
import { experimentsOf } from "../components/Experiment";
import { usePageName, useRunCtx } from "../components/Shell";
import { useDrawOnView } from "../lib/motion";
import { findExperiment } from "../lib/experiment";
import { Fact, resultTone, TChip, TONE_ICON } from "../components/Tone";
import { runFacts, useRunProfile } from "../profiles/runs";
import { KIND_COLOUR } from "../profiles/colour";
import "../profiles/badge.css";

const LADDER_INK: Record<LadderKey, string> = { target: "var(--gain)", entry: "var(--ink)", stop: "var(--loss)", exit: "var(--sea)" };
// Price ladder: entry, stop, target and exit on one vertical price scale (lib/tradeview.ts).
export function Ladder({ t }: { t: Trade }) {
  const l = ladder(t);
  // Drawn at about 1:1 on a phone (mobile audit, 4 Dec 2026): 260 units wide, so a 320 px screen shows the 13 px labels
  // at ~13 px (420 units drew them at ~7 px), and at most 320 px wide above, so they never grow past ~16 px.
  return (
    <svg viewBox={`0 0 ${LADDER.W} ${LADDER.H + 10}`} style={{ width: "100%", maxWidth: 320 }} role="img" aria-label={l.label}>
      {l.risk && <rect x="0" y={l.risk.y} width="100" height={l.risk.h} fill="var(--loss)" opacity="0.10" />}
      {l.reward && <rect x="0" y={l.reward.y} width="100" height={l.reward.h} fill="var(--gain)" opacity="0.10" />}
      {l.placed.map((p) => (
        <g key={p.k}>
          <line x1="0" x2="110" y1={p.y} y2={p.y} stroke={LADDER_INK[p.k]} strokeWidth={p.k === "exit" ? 2 : 1.5} strokeDasharray={p.k === "exit" ? "4 3" : undefined} />
          <path d={`M110,${p.y} L124,${p.ly}`} stroke="var(--rule)" fill="none" />
          <text x="128" y={p.ly + 4} fill="var(--ink)" className="num axis">{p.text}</text>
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

const TAB_ICON = { why: TONE_ICON.eye, gate: TONE_ICON.shield, room: TONE_ICON.news, fills: TONE_ICON.doc } as const;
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
      <Link to="/positions" className="back">‹ Portfolio</Link>
      {/* colour v6 (#1947): the result gives the card its tone; its sign and arrow say it too */}
      <section className={`card tfill t-${resultTone(t.pnl_usd)}`}>
        <div style={{ display: "flex", gap: "var(--sp-4)", flexWrap: "wrap", alignItems: "baseline" }}>
          <span style={{ display: "flex", alignItems: "center", gap: "var(--sp-4)" }}><StockBadge symbol={t.symbol} size={40} vt={tileVt} /><span style={{ display: "flex", flexDirection: "column" }}><h1 style={{ margin: 0, fontSize: "var(--t-lg)", fontWeight: 700 }}>{companyName(t.symbol)}</h1><span className="muted" style={{ fontSize: "var(--t-sm)" }}><span style={symVt}>{t.symbol}</span> · <span>{ruleName(t.strategy)}</span> · {t.exit_ts ? "closed" : "open"}</span></span></span>
          <span className={`num bigpill ${tone(t.pnl_usd)}`}>{signedMoney(t.pnl_usd)} · {R(t.pnl_usd, t.risk_usd)}</span>
        </div>
        <p className="muted num" style={{ margin: "var(--sp-1) 0 0" }}>
          {tradeWhen(d)}
        </p>
      </section>
      <section className="facts tfill t-blue" aria-label="This trade">
        <Fact icon={t.exit_ts ? "warn" : "clock"} tone={t.exit_ts && (t.pnl_usd ?? 0) < 0 ? "red" : undefined} k="Why it closed" title={t.exit_reason ? `code: ${t.exit_reason}` : undefined}>{exitText(t.exit_reason)}{t.exit_ts ? ` · ${clock(t.exit_ts)}` : ""}</Fact>
        <Fact icon="rule" k="Rule"><RuleName code={t.strategy} exp={exp} limits />{RULE_WHAT[t.strategy] && <div className="muted" style={{ fontSize: "var(--t-sm)", fontWeight: 400 }}>It {RULE_WHAT[t.strategy]}</div>}</Fact>
        <Fact icon="shield" k="Stop · target">{px(t.stop_px)} · {px(t.target_px)}</Fact>
        <Fact icon="gauge" k="Risk (1R)">{money(t.risk_usd)}</Fact>
        {rp.data !== undefined && d.run.kind === "paper" && (() => { const f = runFacts(d.run, rp.data);
          return <Fact icon="profile" k="Profile"><span className={`kb-pchip ${KIND_COLOUR[f.kind]}`}>{f.chip}</span></Fact>; })()}
      </section>
      <section className="card" aria-label="Its prices">
        {/* draws in on mount: zones and price lines grow from the left, labels fade in after them (app.css .ladder-in) */}
        <LadderIn t={t} />
      </section>
      <StockSummary symbol={t.symbol} level="h2" />
      {TRADE_TABS.map(([k, l]) => (
        <Accordion key={k} id={`trade-${k}`} className="tfill t-cyan" title={<><TChip d={TAB_ICON[k]} />{l}</>} open={initial === k && params.has("tab")}>
          <Tab id={k} d={d} />
        </Accordion>
      ))}
    </>
  );
}
