import { RULE_WHAT } from "../lib/rulewhat";
import { NAME } from "../brand/brand";
import { useQuery } from "@tanstack/react-query";
import { Fragment, useEffect } from "react";
import { Link, useLocation, useParams, useSearchParams } from "react-router-dom";
import { RoomTranscript } from "../components/Room";
import type { Trade, TradeDetail } from "../lib/api";
import { clock, dateEt, money, px, R, signedMoney, timeBoth, tone, shares } from "../lib/fmt";
import { bindingText, checkText, exitText, ruleName } from "../lib/explain";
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
import { type Experiment, findExperiment } from "../lib/experiment";
import { Fact, resultTone, TChip, TONE_ICON } from "../components/Tone";
import { runFacts, useRunProfile } from "../profiles/runs";
import { KIND_COLOUR } from "../profiles/colour";
import "../profiles/badge.css";

// Price ladder: entry, stop, target and exit on one vertical price scale.
export function Ladder({ t }: { t: Trade }) {
  const pts = [
    { k: "target", v: t.target_px, c: "var(--gain)", l: "target" },
    { k: "entry", v: t.entry_px, c: "var(--ink)", l: "entry" },
    { k: "stop", v: t.stop_px, c: "var(--loss)", l: "stop" },
    { k: "exit", v: t.exit_px, c: "var(--sea)", l: "exit" },
  ].filter((p) => p.v !== null) as { k: string; v: number; c: string; l: string }[];
  const lo = Math.min(...pts.map((p) => p.v)), hi = Math.max(...pts.map((p) => p.v));
  // Drawn at about 1:1 on a phone (mobile audit, 4 Dec 2026): 260 units wide, so a 320 px screen shows the 13 px labels
  // at ~13 px (420 units drew them at ~7 px), and at most 320 px wide above, so they never grow past ~16 px.
  const H = 200, pad = 20, y = (v: number) => pad + (1 - (v - lo) / (hi - lo || 1)) * (H - 2 * pad);
  // stagger labels that would overlap
  const placed = [...pts].sort((a, b) => y(a.v) - y(b.v)).map((p) => ({ ...p, ly: y(p.v) }));
  for (let i = 1; i < placed.length; i++) if (placed[i].ly - placed[i - 1].ly < 16) placed[i].ly = placed[i - 1].ly + 16;
  return (
    <svg viewBox={`0 0 260 ${H + 10}`} style={{ width: "100%", maxWidth: 320 }} role="img"
      aria-label={`Entry ${px(t.entry_px)}, stop ${px(t.stop_px)}, target ${px(t.target_px)}, exit ${px(t.exit_px)}`}>
      {t.stop_px !== null && <rect x="0" y={Math.min(y(t.entry_px), y(t.stop_px))} width="100" height={Math.abs(y(t.stop_px) - y(t.entry_px))} fill="var(--loss)" opacity="0.10" />}
      {t.target_px !== null && <rect x="0" y={Math.min(y(t.entry_px), y(t.target_px))} width="100" height={Math.abs(y(t.target_px) - y(t.entry_px))} fill="var(--gain)" opacity="0.10" />}
      {placed.map((p) => (
        <g key={p.k}>
          <line x1="0" x2="110" y1={y(p.v)} y2={y(p.v)} stroke={p.c} strokeWidth={p.k === "exit" ? 2 : 1.5} strokeDasharray={p.k === "exit" ? "4 3" : undefined} />
          <path d={`M110,${y(p.v)} L124,${p.ly}`} stroke="var(--rule)" fill="none" />
          <text x="128" y={p.ly + 4} fill="var(--ink)" className="num axis">{p.l} {px(p.v)}</text>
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
const TABS = [["why", "Why: what the rule saw"], ["gate", "Checks before the order"], ["room", "News check"], ["fills", "Fills and costs"]] as const;

function NotRecorded({ what, replay }: { what: string; replay: boolean }) {
  return <p className="muted">{replay
    ? `Not part of the replay. ${what} only exists for live paper trades: the news check isn't replayed on past data, because a model trained on later news would see the future.`
    : `No ${what.toLowerCase()} was recorded for this trade.`}</p>;
}

function Tab({ id, d, exp }: { id: (typeof TABS)[number][0]; d: TradeDetail; exp?: Experiment | null }) {
  const t = d.trade, replay = d.run.kind === "replay";
  if (id === "why") {
    const LABELS: Record<string, string> = { z: "Drop since the open (σ)", resid_z: "Stock-specific part (σ)",
      turnover: "Volume vs normal for this time", news_24h: "News items in 24 h", vix: "VIX (previous close)",
      atr5: "5-minute ATR ($)", vwap: "VWAP ($)", quote_age_s: "Quote age (s)", room: "News check" };
    const f = Object.fromEntries(Object.entries(t.features ?? {}).filter(([k]) => k in LABELS)
      .map(([k, v]) => [LABELS[k], typeof v === "number" ? Number(v.toFixed(3)) : v]));
    return (
      <div className="kv" style={{ gridTemplateColumns: "1fr auto" }}>
        {Object.entries(f).map(([k, v]) => <Fragment key={k}><span>{k}</span><span className="v">{String(v)}</span></Fragment>)}
        {!Object.keys(f).length && !replay && <span className="muted" style={{ gridColumn: "1 / -1" }}>No rule inputs were stored for this trade.</span>}
        {replay && <span className="muted" style={{ gridColumn: "1 / -1", fontSize: "var(--t-cap)" }}>Replay trades store prices and the exit only. Live trades also store every feature the rules used (z-score, residual, turnover, news check, quality score).</span>}
      </div>
    );
  }
  if (id === "gate") {
    if (!d.gate) return <NotRecorded what="The record of the checks" replay={replay} />;
    const rows = Object.entries(d.gate.checks as Record<string, { state: string; actual: unknown; limit: unknown }>);
    return (
      <>
        <p className="muted" style={{ marginTop: 0, fontSize: "var(--t-sm)" }}>{d.gate.qty} shares; the size was limited by <span>{bindingText(d.gate.binding)}</span>.</p>
        <table className="list" tabIndex={0} aria-label="Checks before the order"><thead><tr><th>Check</th><th>Result</th><th className="r">Actual</th><th className="r">Limit</th></tr></thead>
          <tbody>{rows.map(([k, v]) => (
            <tr key={k}><td>{checkText(k)}</td>
              <td className={v.state === "pass" ? "" : v.state === "warn" ? "loss" : "loss"} style={{ color: v.state === "pass" ? "var(--pass)" : v.state === "warn" ? "var(--warn-text)" : "var(--fail)" }}>
                {v.state === "pass" ? "✓ pass" : v.state === "warn" ? "▲ warn" : "✕ fail"}</td>
              <td className="r num">{String(v.actual)}</td><td className="r num">{String(v.limit)}</td></tr>
          ))}</tbody>
        </table>
      </>
    );
  }
  if (id === "room") {
    if (!d.room) return replay ? <NotRecorded what="The news check" replay /> :
      <p className="muted">No news check for this trade. Only dip-rule trades that passed every rule were checked (the SPY late-day rule never was);
        earlier trades, or trades with the news check switched off, went ahead without it. The news check can only ever stop or halve a trade, never size or price it.</p>;
    return <RoomTranscript s={d.room} trade={{ id: t.id, qty: t.qty, pnl_usd: t.pnl_usd, risk_usd: t.risk_usd, exit_reason: t.exit_reason, exit_ts: t.exit_ts }} />;
  }
  if (!d.fills.length)
    return <p className="muted">{replay ? `Replay fills use ${NAME}'s stricter estimate only: next-bar open at the modelled bid/ask plus impact, and SEC/FINRA fees on sells. No broker fills exist for a replay.` : "No fills recorded."}</p>;
  return (
    <table className="list" tabIndex={0} aria-label="Fills and costs"><thead><tr><th>Time</th><th>Side</th><th className="r">Qty</th><th className="r">Broker</th><th className="r">{NAME}'s estimate</th><th className="r">Fees</th></tr></thead>
      <tbody>{d.fills.map((f, i) => <tr key={i}><td className="num">{clock(f.ts)}</td><td>{f.side}</td><td className="r num">{f.qty}</td>
        <td className="r num">{px(Number(f.venue_px))}</td><td className="r num">{px(Number(f.shadow_px))}</td><td className="r num">{money(Number(f.fees))}</td></tr>)}</tbody>
    </table>
  );
}

export function TradeDetailPage() {
  const { id } = useParams();
  const beats = useRunCtx()?.overview?.heartbeat;
  const [params] = useSearchParams();
  const initial = TABS.find(([k]) => k === params.get("tab"))?.[0] ?? "why";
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
  if (!q.data) return <section className="card"><p style={{ marginTop: 0 }}>Trade not found. It may belong to a run you can't see.</p><Link to="/positions">Portfolio</Link></section>;
  const d = q.data, t = d.trade;
  const exp = findExperiment(t.strategy, experimentsOf(beats));
  return (
    <>
      <Link to="/positions" className="back">‹ Portfolio</Link>
      {/* colour v6 (#1947): the result gives the card its tone; its sign and arrow say it too */}
      <section className={`card tfill t-${resultTone(t.pnl_usd)}`}>
        <div style={{ display: "flex", gap: "var(--sp-4)", flexWrap: "wrap", alignItems: "baseline" }}>
          <span style={{ display: "flex", alignItems: "center", gap: "var(--sp-4)" }}><StockBadge symbol={t.symbol} size={52} vt={tileVt} /><span style={{ display: "flex", flexDirection: "column" }}><h1 style={{ margin: 0, fontSize: "var(--t-xl)", fontWeight: 700, letterSpacing: "-0.02em" }}>{companyName(t.symbol)}</h1><span className="muted" style={{ fontSize: "var(--t-sm)" }}><span style={symVt}>{t.symbol}</span> · <span>{ruleName(t.strategy)}</span> · {t.exit_ts ? "closed" : "open"}</span></span></span>
          <span className={`num bigpill ${tone(t.pnl_usd)}`}>{signedMoney(t.pnl_usd)} · {R(t.pnl_usd, t.risk_usd)}</span>
        </div>
        <p className="muted num" style={{ margin: "var(--sp-1) 0 0" }}>
          {dateEt(t.entry_ts)} · in {timeBoth(t.entry_ts)}{t.exit_ts ? ` · out ${clock(t.exit_ts)}` : ""} · {shares(t.qty)} · {d.run.label ?? `run ${d.run.id}`}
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
      <StockSummary symbol={t.symbol} />
      {TABS.map(([k, l]) => (
        <Accordion key={k} id={`trade-${k}`} className="tfill t-cyan" title={<><TChip d={TAB_ICON[k]} />{l}</>} open={initial === k && params.has("tab")}>
          <Tab id={k} d={d} exp={exp} />
        </Accordion>
      ))}
    </>
  );
}
