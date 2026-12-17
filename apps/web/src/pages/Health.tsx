import { useQuery } from "@tanstack/react-query";
import { engineWords } from "../lib/enginewords";
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Accordion } from "../components/Accordion";
import { StatusRow, allRed, noDecisionRows } from "../components/Home";
import { Sheet } from "../components/Sheet";
import { engineChip, useRunCtx } from "../components/Shell";
import { JournalSteps, TradingLine, tradingState } from "../components/TradingState";
import { api, type Heartbeat } from "../lib/api";
import { ageS, haltResolved, haltText, scanSummary, sessionTime } from "../lib/derive";
import { engineVersion } from "../lib/engine";
import { KEEP_MS, WHY_BEHIND, behindText, parseRunning, releaseBehind } from "../lib/release";
import { commandText, ruleName } from "../lib/explain";
import { Empty, ErrorState, RuleName } from "../components/States";
import { poll } from "../lib/poll";
import { budgetText } from "../lib/roomview";
import { clock, dateEt, day, timeBoth } from "../lib/fmt";
import { Skeleton } from "../components/Skeleton";
import { ExperimentSheetBody, HaltTag, engineDetail, experimentsOf } from "../components/Experiment";
import { experimentTag, findExperiment, multiDayFrom } from "../lib/experiment";
import { NAME } from "../brand/brand";
import { caEvent } from "../lib/corpactions";
import { type ShadowReview, shadowLine, shadowReviews } from "../lib/engineevents";
import { clearedAt, clearedFrom, clockSkewText, commandEventText, dataLateText, haltClearedText, refusedPayloadText } from "../lib/healthwords";
import { FreshNote } from "../components/Fresh";
import { HaltChip } from "../components/HaltChip";
import { lagFreshness } from "../lib/ownernotes";
import { reconLine, reconcileFrom } from "../lib/reconcile";
import { ReconcileAccept } from "../components/ReconcileAccept";
import { EVENT_LABELS } from "../lib/eventNames";
import { UNKNOWN_STOPS, holdingsLine } from "../lib/stopfacts";
import { safetyLine } from "../lib/safetyline";
import { CHECK_DOT, CHECK_WORD, accountCheck, guardCheck, type CheckState } from "../lib/safetychecks";
import { nextAction } from "../lib/nextaction";
import { type RowState, type ShadowFailing, haltFeedFrom, haltFeedView, shadowFailing, shadowFailingText } from "../lib/haltfeed";
import { Controls } from "./Controls";

/** An age in words, for this page only (the dashboard shows no ages: stakeholder, 23 Nov 2026). Kept out of
 *  lib/derive.ts so it loads with this page, not with the first screen. */
const ageText = (s: number) =>
  s < 120 ? `${Math.round(s)} s ago` : s < 7200 ? `${Math.round(s / 60)} min ago` : s < 172800 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} d ago`;

const PROC: Record<string, { name: string; what: string; staleS: number }> = {
  engine: { name: NAME, what: "trades the run: reads prices, decides after a close, sends its orders in the last minutes of a session", staleS: 90 },
  // third audit, W-2: since #120 the watchdog never sells a multi-day stock (engine/watchdog.py, engine/failsafe.py)
  watchdog: { name: "Backup guard", what: `separate process: if ${NAME} goes quiet it cancels unfilled buys and puts an emergency stop under multi-day stocks that have none`, staleS: 60 },
};

/** #1334 c: a process's state in words ("market_closed" is "Market closed", as in the header); the code in the tooltip. */
const PROC_STATE: Record<string, string> = { trading: "Running", managing: "Running", market_closed: "Market closed", idle: "Idle", starting: "Starting",
  error: "Error, retrying", preparing: "Loading price history", waiting: "Waiting", stopped: "Stopped", check: "Checking" };
export const procState = (v: unknown) => (typeof v !== "string" || !v ? "—"
  : PROC_STATE[v] ?? v.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()));

function Proc({ h }: { h: Heartbeat }) {
  const p = PROC[h.process] ?? { name: h.process, what: "", staleS: 120 };
  const age = ageS(h.ts);
  const d = (h.detail ?? {}) as Record<string, unknown>;
  const ok = age <= p.staleS && d.state !== "stopped" && d.state !== "error";
  return (
    <tr>
      <td><div style={{ display: "flex", alignItems: "center", gap: 6 }}>
          <svg width="10" height="10" aria-hidden="true"><circle cx="5" cy="5" r="4" fill={ok ? "var(--sea)" : age > p.staleS ? "var(--stale)" : "var(--warn-text)"} /></svg>
          <b>{p.name}</b><span className="sr-only">{ok ? "healthy" : "not healthy"}</span></div>
        <div className="muted" style={{ fontSize: "var(--t-cap)" }}>{p.what}</div></td>
      <td title={typeof d.state === "string" ? `code: ${d.state}` : undefined}>{procState(d.state)}</td>
      <td className="num">{ageText(age)}</td>
      <td className="muted num" style={{ fontSize: "var(--t-cap)" }}>
        {d.code_sha ? `code version ${d.code_sha} · ` : ""}{d.host ? `host ${String(d.host).slice(0, 12)} · ` : ""}
        {d.account_clean === false ? "account NOT clean · " : ""}{d.halted ? "entries halted · " : ""}
        {typeof d.engine_heartbeat_age_s === "number" ? `sees engine ${Math.round(d.engine_heartbeat_age_s)} s` : ""}
      </td>
    </tr>
  );
}

/** What the two fail-safes do while the engine is silent (third audit, W-2: "flattens at 15:55 ET" and "closes every
 *  paper position" were the plan before #120). Since then neither sells a multi-day stock: they cancel unfilled buys,
 *  put an emergency stop order under each multi-day stock that has no stop order (10% below the last price:
 *  engine/failsafe.py EMERGENCY_STOP_PCT, migration 0019) and sell day-trade shares only before the close. What they
 *  would do, not an order that exists now: whether a holding has a stop order is the book's to say (lib/stopfacts.ts). */
export const WATCHDOG_TEXT = `A separate process on the same Mac. If ${NAME} goes quiet while the market is open, it cancels buys that have not filled `
  + "and puts an emergency stop order, 10% below the last price, under each multi-day stock that has no stop order. "
  + "At 15:55 ET it sells day-trade shares only. It does not sell the multi-day stocks.";
export const SAFETY_NET_TEXT = `If ${NAME} has not checked in for more than 3 minutes while the market is open, the database does the backup guard's job by itself, even if your Mac is off: `
  + "it cancels buys that have not filled and puts an emergency stop order under each multi-day stock that has none. "
  + "At 15:56 ET it sells day-trade shares only. It does not sell the multi-day stocks.";

// M10 1.22 (#447): generated from src/kaibot/engine/event_names.py (one registry of event names)
const EV: Record<string, string> = EVENT_LABELS;


const STATE_TAG = { ok: ["allow", "ok"], rules_only: ["downgrade", "rules-only"], no_entries: ["veto", "no entries"] } as const;
const usd = (v: number) => `$${v.toFixed(v < 10 ? 3 : 2)}`;

/** S32/S36: today's LLM spend against the caps. */
function LlmBudgetCard() {
  const q = useQuery({ queryKey: ["llm_budget"], queryFn: api.llmBudget, ...poll(30_000) });
  // Stock summaries (0023): their own caps, spent by the dashboard's /api/summary. Null until 0023 is applied.
  const sq = useQuery({ queryKey: ["summary_spend"], queryFn: api.summarySpend, retry: false, ...poll(60_000) });
  if (q.isPending) return <section className="card"><h2>LLM budget</h2><p className="skeleton" role="status">Loading…</p></section>;
  if (q.isError) return <section className="card"><h2>LLM budget</h2><ErrorState compact what="The LLM budget" error={q.error} retry={() => q.refetch()} /></section>;
  const b = q.data, t = budgetText(b), [cls, label] = STATE_TAG[b.state] ?? STATE_TAG.ok;
  const bar = (frac: number) => <div className="prog bar-row" aria-hidden="true"><i style={{ width: `${Math.min(100, frac * 100)}%`,
    background: frac >= 1 ? "var(--fail)" : frac >= 0.8 ? "var(--warn)" : undefined }} /></div>;
  const purposes = Object.entries(b.by_purpose);
  const ss = sq.data;
  // 0026/0027: one $150 cap on every AI dollar (the engine's calls and the stock summaries together), all time
  const fin = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : null);
  const life = fin(b.lifetime_usd) ?? fin(ss?.lifetime_usd);
  const lifeCap = fin(b.caps.lifetime_hard) ?? fin(ss?.lifetime_cap) ?? 150;
  const lifeSumm = fin(b.lifetime_summaries_usd);
  const over = fin(ss?.over_reservation_calls) ?? 0;
  return (
    <section className="card" aria-labelledby="llm-h">
      <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
        <h2 id="llm-h" style={{ margin: 0 }}>LLM budget</h2><span className={`tag ${cls}`}>{label}</span>
      </div>
      <p style={{ fontSize: "var(--t-sm)" }} className={t.tone === "breach" ? "loss" : undefined}>{t.text}</p>
      <div className="kv">
        <span>Today</span><span /><span className="v">{usd(b.day_usd)} / ${b.caps.daily_soft}</span>{bar(b.day_usd / b.caps.daily_soft)}
        <span>This month</span><span /><span className="v">{usd(b.month_usd)} / ${b.caps.monthly_hard}</span>{bar(b.month_usd / b.caps.monthly_hard)}
        <span>Calls today</span><span /><span className="v">{b.calls_today}{b.open_reserved_usd > 0 ? ` · ${usd(b.open_reserved_usd)} reserved` : ""}</span>
        {purposes.length > 0 && (<><span>By purpose</span><span /><span className="v">{purposes.map(([k, v]) => `${k} ${usd(v)}`).join(" · ")}</span></>)}
        {ss && (<><span>Stock summaries</span><span /><span className="v">{usd(ss.day_usd)} / ${ss.day_cap.toFixed(2)} today · {usd(ss.month_usd)} / ${ss.month_cap.toFixed(2)} this month · {ss.cards_today} written today</span></>)}
        {life !== null && (<><span>All time</span><span /><span className="v">{usd(life)} / ${lifeCap}{lifeSumm !== null && lifeSumm > 0 ? ` · ${usd(lifeSumm)} of it stock summaries` : ""}</span>{bar(life / lifeCap)}</>)}
        {over > 0 && (<><span>Above reservation</span><span /><span className="v" style={{ color: "var(--warn-text)" }}>{over} summary call{over === 1 ? "" : "s"} cost more than {over === 1 ? "it" : "they"} reserved</span></>)}
      </div>
      <p className="muted" style={{ fontSize: "var(--t-cap)", marginBottom: 0 }}>Above ${b.caps.daily_soft} a day the rules decide alone; ${b.caps.monthly_alert} a month raises an alert;
        at ${b.caps.monthly_hard} no new entries{life !== null ? <>; at ${lifeCap} in all, no AI call at all</> : null}. Each call reserves its worst case first, so the caps can't be overshot.</p>
    </section>
  );
}

function ScanCard({ beat }: { beat: Heartbeat | undefined }) {
  const d = beat?.detail ?? null;
  const { headline, lines } = scanSummary(d?.scan, d?.entries_today ?? 0);
  const near = d?.scan?.recent_near ?? [];
  return (
    <section className="card" aria-labelledby="scan-h">
      <h2 id="scan-h">Day scan (retired dip rule)</h2>
      <p style={{ fontWeight: 600, marginTop: 0 }}>{headline}</p>
      <ul style={{ fontSize: "var(--t-sm)", margin: "0 0 8px", paddingLeft: 18 }}>{lines.map((l) => <li key={l}>{l}</li>)}</ul>
      {near.length > 0 && (
        <div>
          <table className="list" tabIndex={0} aria-label="Today's scan">
            <thead><tr><th>Near-miss</th><th>Time (ET)</th><th>Dip (σ)</th><th>Why it didn't qualify</th></tr></thead>
            <tbody>{near.map((n, i) => <tr key={`${n.symbol}-${n.m}-${i}`}><td>{n.symbol}</td><td>{sessionTime(n.m)}</td><td>{n.z.toFixed(2)}</td><td>{n.why.replace(/ sigma/g, "σ")}</td></tr>)}</tbody>
          </table>
        </div>
      )}
      <p className="muted" style={{ fontSize: "var(--t-cap)", marginBottom: 0 }}>The dip rule (retired, switched off) buys only a fall of at least 1.5σ that its sector doesn't explain, on calm volume, with no company news in 24 h, after a 5-minute higher low. Quiet up-days often have none.</p>
    </section>
  );
}

/** Which code the engine runs (heartbeat) and the strategy fingerprint it logged at its last start. */
function VersionCard({ h }: { h: HealthData }) {
  const v = engineVersion(h);
  const fp = v.start?.fingerprint;
  return (
    <section className="card" aria-labelledby="ver-h">
      <h2 id="ver-h">Engine version</h2>
      <div className="kv">
        <span>Code version running now</span><span /><span className="v num">{v.running ?? "not reported"}</span>
        <span>Last start</span><span /><span className="v num">{v.start ? `${dateEt(v.start.ts)} ${clock(v.start.ts)}${v.start.codeSha ? ` · code ${v.start.codeSha}` : ""}` : "not in the recent log"}</span>
        {fp && !fp.unknown && fp.all && (<><span>Strategy fingerprint</span><span /><span className="v num">{fp.all}</span></>)}
        {fp?.core && (<><span>Shared core</span><span /><span className="v num" title="code: core">{fp.core}</span></>)}
        {fp?.rules.map((p) => (
          <span key={p.key} style={{ display: "contents" }}><RuleName code={p.key} exp={findExperiment(p.key, experimentsOf(h.heartbeat))} /><span /><span className="v num">{p.hash}</span></span>
        ))}
      </div>
      {fp?.unknown && <p className="loss" style={{ fontSize: "var(--t-sm)" }}>The engine couldn't compute its fingerprint at start, so no trade from this start counts toward a verdict.</p>}
      <ReleaseBehind code={v.running} />
      {v.mismatch && <p className="muted" style={{ fontSize: "var(--t-sm)" }}>The running code differs from the code at the last logged start; the start may be older than this log.</p>}
      <p className="muted" style={{ fontSize: "var(--t-cap)", marginBottom: 0 }}>Evidence for a rule only counts while its part of the fingerprint (shared core plus the rule's own files) stays the same.
        Changing one rule doesn't restart another rule's count.</p>
    </section>
  );
}

type HealthData = Awaited<ReturnType<typeof api.health>>;

/** #1255 (O-6): how far main is ahead of the running release (lib/release.ts; GitHub's public API, kept 30 minutes). */
function ReleaseBehind({ code }: { code: string | null }) {
  const run = parseRunning(code);
  const ref = run?.sha ?? run?.label ?? null;
  const q = useQuery({ queryKey: ["release-behind", ref], queryFn: () => releaseBehind(ref!), enabled: !!ref, staleTime: KEEP_MS, gcTime: KEEP_MS, retry: false });
  if (!run || !ref) return null;
  return (
    <div className="release-behind">
      <p style={{ fontSize: "var(--t-sm)", margin: "8px 0 0" }}>{q.isPending ? "Asking GitHub how far main is ahead of the running release…" : behindText(run, q.data)}
        {q.data?.newest && q.data.newest !== run.label && <> Newest release: <span className="num">{q.data.newest}</span>.</>}</p>
      {!!q.data?.behind && <p className="muted" style={{ fontSize: "var(--t-cap)", margin: "4px 0 0" }}>{WHY_BEHIND}</p>}
    </div>
  );
}

const LINE_DOT = { ok: "var(--up)", calm: "var(--text-3)", warn: "var(--warn)", red: "var(--fail)" } as const;

/** v4 Engine (docs/design/mobile_first_v4.md, "Engine"): is it running, and is it safe. The status, a halt, four
 *  safety checks and today first; the technical detail (version, fingerprints, LLM budget, processes, halts, the
 *  operations log) behind one "Technical details" row. */
/** The engine's host on its row, whole ("kai-macbook.local"); only a very long one is cut, with an ellipsis, never
 *  silently mid-word (it was cut at 16 characters: "kai-macbook.loca"; mobile audit follow-up, 4 Dec 2026). */
export const shortHost = (h: unknown) => { const s = String(h ?? ""); return s.length > 24 ? `${s.slice(0, 23)}…` : s; };

export function Health() {
  const q = useQuery({ queryKey: ["health"], queryFn: api.health, ...poll(15_000) });
  const { run, overview, risk, red, stops = UNKNOWN_STOPS, overviewError, retryOverview } = useRunCtx();
  // N3: a refused broker answer links to the books sheet (the "Books and broker" check)
  const [books, setBooks] = useState(false);
  const openBooks = (ev: { preventDefault(): void }) => { ev.preventDefault(); setBooks(true); };
  // The run's controls (pages/Controls.tsx), moved from Run & settings: the first block under the status, and shown
  // also while the engine's health is loading or failed, so stopping never waits on it. They need the overview: say so
  // while it loads or if it failed, rather than leaving them out without a word.
  const live = run.kind === "paper" && ["scheduled", "running", "paused"].includes(run.status);
  const controls = live && (overview ? <Controls run={run} overview={overview} />
    : overviewError ? <ErrorState what="The run controls" error={overviewError} retry={retryOverview} />
    : <section className="card" aria-labelledby="ctl-h"><h2 id="ctl-h">Controls</h2><p className="skeleton" role="status">Loading…</p></section>);
  if (q.isPending || q.isError) return (
    <>
      <h1 className="page-title">Safety</h1>
      {/* #1340: the controls block also says a scheduled level change ("Balanced today; Hunter from …") until it applies */}
      {controls}
      {q.isPending ? <Skeleton /> : <ErrorState what="The engine's health" error={q.error} retry={() => q.refetch()} />}
    </>
  );
  const h = q.data;
  const procs = h.heartbeat.filter((b) => b.process in PROC);
  const lastDead = h.deadman.runs[0];
  const engine = h.heartbeat.find((b) => b.process === "engine");
  const watchdog = h.heartbeat.find((b) => b.process === "watchdog");
  const beatTs = engine?.ts;
  const recovered = h.events.filter((e) => e.type === "watchdog_recovered").map((e) => e.ts);
  const cleared = clearedFrom(h.events); // #483: a halt row stays on record after its halt was cleared
  const chip = engineChip({ ...(overview ?? {}), heartbeat: h.heartbeat } as never, run, h.events);
  const ts = run.kind === "paper" ? tradingState(run, { pending_commands: [], halts_today: [], ...(overview ?? {}), heartbeat: h.heartbeat }, h.events) : null;
  const d = (engine?.detail ?? {}) as Record<string, unknown>;
  // W6-7 (#1581): ok / problem / not known / asleep, the engine's asleep rule for the backup guard too
  const guard = guardCheck({ beat: watchdog, ageS: watchdog ? ageS(watchdog.ts) : null, asleep: chip.asleep && !chip.live,
    ageText: watchdog ? ageText(ageS(watchdog.ts)) : null, stateWord: procState });
  const account = accountCheck({ beat: engine, ageS: beatTs ? ageS(beatTs) : null, asleep: chip.asleep && !chip.live, at: beatTs ? clock(beatTs) : null });
  const exps = experimentsOf(h.heartbeat).filter((e) => e.experiment);
  const md = multiDayFrom(engineDetail(h.heartbeat));
  // #1334 b: the live (not retired) multi-day rule's last decision and the next step (lib/nextaction.ts, the Home line)
  const liveRule = md?.rules.find((r) => !r.retired) ?? null;
  const nextLine = run.kind === "paper" ? nextAction({ run, detail: engine?.detail, engine: chip, events: h.events }) : null;
  const decision = liveRule ? { rule: liveRule.rule, last: liveRule.lastDecision, next: nextLine,
    rhythm: liveRule.rule === "trend_momentum" ? "once a week" : liveRule.rule === "mom_12_1_band" ? "once a month" : null,
    line: nextLine ? nextLine.replace(/^Next: /, "Next: ") : liveRule.lastDecision ? `Last: after the close of ${day(liveRule.lastDecision)}` : "No decision yet" } : null;
  const recon = reconcileFrom(engine?.detail);
  const shadow = shadowReviews(md, h.events.filter((e) => e.run_id === null || e.run_id === run.id));
  // #1525 (D6-4, A6-4): the trade-halt list's health (heartbeat `halts`) and a news check that keeps failing
  const feed = haltFeedFrom(engine?.detail);
  const feedView = feed ? haltFeedView(feed, chip.live) : null;
  const failing = shadowFailing(h.events.filter((e) => e.run_id === null || e.run_id === run.id));
  // a breach is a halt even where the shell's red list has not got it (the risk strip's items)
  const line = safetyLine({ run, chip, red: red?.length ? red : risk?.severity === "breach" ? risk.items : [],
    warn: risk?.severity === "warn" ? risk.items : [] });
  return (
    <>
      {/* page_map_v5.md section 2 (#1322): Engine is now Safety: one status sentence, the two controls moved here from
          Run & settings, then the checks, today and the technical details */}
      <h1 className="page-title">Safety</h1>
      <div className={`headline safety-line ${line.tone}`} role={line.tone === "red" ? "alert" : undefined}>
        <i className={chip.live ? "ok-dot live-dot" : "ok-dot"} style={{ background: LINE_DOT[line.tone] }} aria-hidden="true" />
        <span><b>{line.state}</b> {line.next}
          <br /><span className="muted">{chip.text}{beatTs ? chip.fresh?.text && <> · <FreshNote f={chip.fresh} what={NAME} inline /></> : <> · has not checked in yet</>}</span></span>
      </div>
      {ts && <p className="trading-state" role={ts.tone === "red" ? "alert" : undefined}><span className="sr-only">Trading: </span><TradingLine s={ts} />
        {ts.halt && <> <HaltChip h={ts.halt} label="Why it halted" link={false} /></>}</p>}
      {/* W-3: what the engine's own block means, in a sentence (lib/entryblock.ts); never its code */}
      {ts?.detail && <p className="muted trading-detail" style={{ margin: "0 0 12px", fontSize: "var(--t-sm)" }}>{ts.detail}</p>}
      {/* N6 and N7 (#724): which machine to look at, and a record the dashboard has not caught up with */}
      {!chip.live && chip.host && <p className="muted last-seen" style={{ margin: 0 }}>Last seen on <span className="num">{chip.host}</span>{beatTs ? `, ${timeBoth(beatTs)}` : ""}</p>}
      <FreshNote f={lagFreshness(engine?.detail)} what="Figures" />
      {chip.journal && (
        <div className="status-rows">
          <StatusRow tone="breach" title="Stopped: its journal is damaged" text={<>{NAME} stopped because its journal is damaged · needs you at the Mac</>}>
            <JournalSteps stops={stops} />
          </StatusRow>
        </div>
      )}
      <div className="status-rows">
        {risk && risk.severity !== "ok" && (
          <StatusRow tone={risk.severity === "breach" || risk.red?.length ? "breach" : "warn"} phoneDup={allRed(risk)}
            title={risk.severity === "breach" || risk.red?.length ? "Limit or safety halt in force" : "Heads up"}
            text={<>{risk.items[0]}{risk.items.length > 1 ? <span className="muted"> · {risk.items.length - 1} more</span> : null}</>}>
            <ul className="sheet-list">{risk.items.map((t) => <li key={t}>{t}</li>)}</ul>
            <p className="muted">{NAME} applies its limits by itself. {holdingsLine(stops)}</p>
          </StatusRow>
        )}
        {noDecisionRows(md, chip.live ? null : h.events, stops)}
      </div>

      {controls}

      <h2 className="section-h">Safety checks</h2>
      <ul className="rows">
        {/* W-3: the row says whether the engine runs (the chip's word). The heartbeat's raw `state` ("trading" is the
            retired intraday entry window, whatever blocks buys) stays in the sheet, as the engine's own word. */}
        <CheckRow ok={chip.live ? "ok" : chip.asleep ? "asleep" : "problem"} name={NAME} line={!engine ? "never connected" : chip.asleep ? `${chip.text} · ${chip.sub}`
          : `${chip.text} · ${shortHost(d.host) || "host unknown"}`}>
          <p>{PROC.engine.what}.</p>
          <div className="kv"><span>State</span><span /><span className="v">{procState(d.state)}</span>
            <span>Last check-in</span><span /><span className="v">{beatTs ? ageText(ageS(beatTs)) : "never"}</span>
            </div>
        </CheckRow>
        <CheckRow ok={guard.state} name="Backup guard" line={guard.line}>
          <p>{WATCHDOG_TEXT}</p>
          {guard.state === "asleep" && <p className="muted">It runs on the same Mac as {NAME} and sleeps with it outside market hours. That is expected.</p>}
        </CheckRow>
        <CheckRow ok={h.deadman.armed} name="Last-resort stop" line={h.deadman.armed ? `Ready · ${lastDead ? `last check ${clock(lastDead.start)}` : "15:56 ET"}` : "Not ready"}>
          <p>{SAFETY_NET_TEXT}</p>
          <div className="kv">
            <span>Ready (paper keys in Vault)</span><span /><span className={`v ${h.deadman.armed ? "gain" : "loss"}`}>{h.deadman.armed ? "yes" : "no: see docs/ops/failsafe.md"}</span>
            <span>Schedules</span><span /><span className="v">{h.deadman.jobs.filter((j) => j.active).length} active</span>
            <span>Last check</span><span /><span className="v">{lastDead ? `${dateEt(lastDead.start)} ${clock(lastDead.start)} · ${lastDead.status}` : "not run yet"}</span>
          </div>
        </CheckRow>
        <CheckRow ok={account.state} name="Paper account" line={account.line}>
          <p>{account.state === "problem" ? `The paper account holds positions or orders ${NAME} didn't place. Buying stays off until it is clean.`
            : account.state === "ok" ? `The paper account holds only what ${NAME} placed.`
            : `${NAME} checks this at every check-in. The page cannot tell what the account holds right now.`}</p>
        </CheckRow>
        {feedView && (
          <CheckRow ok={feedView.state === "ok" || feedView.state === "asleep"} dot={FEED_DOT[feedView.state]} word={FEED_WORD[feedView.state]} name="Trade-halt list" line={feedView.line}>
            {feedView.body.map((t) => <p key={t}>{t}</p>)}
          </CheckRow>
        )}
        {recon ? (
          <CheckRow id="books" ok={recon.ok} name="Records and broker" line={reconLine(recon)} open={books} setOpen={setBooks}>
            <ReconcileAccept state={recon} engineLive={chip.live} waiting={h.pending_commands.some((c) => c.kind === "accept_reconcile")} />
          </CheckRow>
        ) : (
          <Sheet open={books} onClose={() => setBooks(false)} title="Records and broker">
            <p>{NAME} hasn't reported a check of its records against the broker yet. It checks again at its next start
              and shows any difference here.</p>
          </Sheet>
        )}
      </ul>

      <h2 className="section-h">Today</h2>
      <ul className="rows">
        {/* #1334 b: the weekly rule's decision (its last one and what comes next), not the retired dip rule's day scan,
            which moved into Technical details */}
        {decision && <SheetRow head="Weekly decision" line={decision.line}>
          <p>{ruleName(decision.rule)} decides after a close{decision.rhythm ? `, ${decision.rhythm}` : ""}, and its orders go out near the next close (15:50 ET).</p>
          <div className="kv">
            <span>Last decision</span><span /><span className="v">{decision.last ? `after the close of ${day(decision.last)}` : "none yet"}</span>
            {decision.next && <><span>Next</span><span /><span className="v">{decision.next.replace(/^Next: /, "")}</span></>}
          </div>
        </SheetRow>}
        {(shadow.length > 0 || failing.length > 0) && <ShadowRow reviews={shadow} failing={failing} />}
        {exps.length > 0 && (
          <SheetRow head={ruleName(exps[0].strategy)} line={experimentTag(exps[0])}><ExperimentSheetBody e={exps[0]} md={md} /></SheetRow>
        )}
        <li><Link to="/rule#evidence" className="row"><span className="row-mid"><b>Rule</b><span className="muted">The ten-year test and the pass mark for real money</span></span>
          <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M9 6 L15 12 L9 18" /></svg></Link></li>
      </ul>
      {h.pending_commands.length > 0 && <p className="muted" style={{ fontSize: "var(--t-sm)", margin: 0 }}>Waiting for {NAME}: {h.pending_commands.map((c) => commandText(c.kind)).join(", ")}</p>}

      <Accordion title="Technical details" hint="version, processes, AI cost, halts, log">
        <VersionCard h={h} />
        {engine?.detail?.scan ? <ScanCard beat={engine} /> : null}
        <section className="card" aria-labelledby="proc-h">
          <h2 id="proc-h">Processes</h2>
          <table className="list" tabIndex={0} aria-label="Processes">
            <thead><tr><th>Process</th><th>State</th><th>Last heartbeat</th><th>Detail</th></tr></thead>
            <tbody>{procs.length ? procs.map((b) => <Proc key={b.process} h={b} />) : <tr><td colSpan={4} className="muted">No process has reported yet.</td></tr>}</tbody>
          </table>
        </section>
        <LlmBudgetCard />
        <section className="card" aria-labelledby="halt-h">
          <h2 id="halt-h">Recent halts</h2>
          {h.halts.length ? (
            <ul style={{ margin: 0, paddingLeft: 18, fontSize: "var(--t-sm)" }}>{h.halts.slice(0, 12).map((x, i) => (
              <li key={i}><span className="num">{dateEt(x.ts)} {clock(x.ts)}</span> <HaltChip h={x} cleared={clearedAt(x, cleared)} resolved={haltResolved(x, beatTs, recovered)} /><HaltTag x={x} all={h.halts} />
                {haltResolved(x, beatTs, recovered) && <> <span className="tag allow" title="The engine's heartbeat came back after this halt">resolved</span></>}
                {clearedAt(x, cleared) && <> <span className="tag allow" title="This halt is over: the engine cleared it">cleared {clock(clearedAt(x, cleared)!)}</span></>}
                {x.reason && <div className="muted" style={{ fontSize: "var(--t-cap)" }}>{engineWords(x.reason)}</div>}</li>))}</ul>
          ) : <Empty>No halts recorded.</Empty>}
        </section>
        <section className="card" aria-labelledby="ev-h">
          <h2 id="ev-h">Operations log</h2>
          <table className="list" tabIndex={0} aria-label="Operations log">
            <thead><tr><th>When</th><th>What</th><th>Detail</th></tr></thead>
            <tbody>{!h.events.length && <tr><td colSpan={3} className="muted">Nothing logged yet.</td></tr>}{h.events.map((e, i) => (
              <tr key={i}>
                <td className="num" title={timeBoth(e.ts)}>{dateEt(e.ts)} {clock(e.ts)}</td>
                <td title={`code: ${e.type}`}>{eventText(e)}
                  {refusedPayloadText(e.type, e.payload) && <> <a href="#books" onClick={openBooks}>Check the records</a></>}</td>
                <td className="muted num" style={{ fontSize: "var(--t-cap)", maxWidth: 560, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {summary(e.payload)}</td>
              </tr>))}</tbody>
          </table>
        </section>
      </Accordion>
    </>
  );
}

/** #1525: the trade-halt list's row: green working, red after the alarm's time, amber unknown, grey when not in use. */
const FEED_DOT: Record<RowState, string> = { ok: "var(--up)", problem: "var(--down)", unknown: "var(--warn-text)", asleep: "var(--stale)" };
const FEED_WORD: Record<RowState, string> = { ok: "OK", problem: "Problem", unknown: "Not known", asleep: "Not in use" };

/** One safety check: a dot, the name, one line; the detail opens in a sheet. */
function CheckRow({ ok, name, line, children, id, dot, word, ...ctl }: { ok: boolean | CheckState; name: string; line: string; children: ReactNode; id?: string;
  /** #1525: a dot colour and its word for a row with more than two states (the trade-halt list) */ dot?: string; word?: string;
  open?: boolean; setOpen?: (v: boolean) => void }) {
  const [own, setOwn] = useState(false);
  const open = ctl.open ?? own, setOpen = ctl.setOpen ?? setOwn;
  const st: CheckState = ok === true ? "ok" : ok === false ? "problem" : ok;
  return (
    <li id={id}>
      <button type="button" className="row" aria-haspopup="dialog" onClick={() => setOpen(true)}>
        <i className="ok-dot" data-state={st} style={{ width: 10, height: 10, borderRadius: "var(--r-pill)", flex: "none", background: dot ?? CHECK_DOT[st] }} aria-hidden="true" />
        <span className="row-mid"><b>{name}</b><span className="muted">{line}</span></span>
        <span className="sr-only">{word ?? CHECK_WORD[st]}</span>
      </button>
      <Sheet open={open} onClose={() => setOpen(false)} title={name}>{children}</Sheet>
    </li>
  );
}

function SheetRow({ head, line, children }: { head: string; line: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <li>
      <button type="button" className="row" aria-haspopup="dialog" onClick={() => setOpen(true)}>
        <span className="row-mid"><b>{head}</b><span className="muted">{line}</span></span>
      </button>
      <Sheet open={open} onClose={() => setOpen(false)} title={head}>{children}</Sheet>
    </li>
  );
}

/** #310: the shadow pre-open reviewer. An observer only: what it would have said, never what happened. */
function ShadowRow({ reviews, failing = [] }: { reviews: ShadowReview[]; failing?: ShadowFailing[] }) {
  const [open, setOpen] = useState(false);
  const first = reviews[0] as ShadowReview | undefined;
  // A6-4 (#1525): the reviewer failed several sessions in a row and has not worked since
  const fail = failing[0];
  const failLine = fail ? `Failing: ${fail.inARow !== null && fail.inARow > 1 ? `${fail.inARow} sessions in a row` : `since ${fail.session ? day(fail.session) : "its last run"}`}` : null;
  const when = (r: ShadowReview) => (r.session ? ` · ${day(r.session)}` : "");
  return (
    <li>
      <button type="button" className="row" aria-haspopup="dialog" onClick={() => setOpen(true)}>
        <span className="row-mid"><b>News check</b>
          <span className="muted">{failLine ?? (first ? `${shadowLine(first)}${reviews.length > 1 ? ` · ${ruleName(first.rule)}` : ""}` : "")}</span>
          <span className="observer-tag">watching only · no effect on trades</span></span>
      </button>
      <Sheet open={open} onClose={() => setOpen(false)} title="News check (watching only)">
        <p><span className="observer-tag">watching only · no effect on trades</span></p>
        <p>Before the open an AI reviewer reads each multi-day plan and says what it would allow, halve or veto. It only
          watches: the plan, the orders and the fills are the same with it on or off. Its record is kept to judge it later.</p>
        {failing.map((f) => (
          <p key={f.rule} style={{ color: "var(--warn-text)" }}>{ruleName(f.rule)}: {shadowFailingText({ failures_in_a_row: f.inARow })}{f.session ? `, last on ${day(f.session)}` : ""}.
            {f.error ? ` Error: ${f.error}.` : ""} Nothing changes in the trades; it is worth a look at the AI key and budget.</p>))}
        <ul className="shadow-list">{reviews.map((r) => (
          <li key={r.rule}><b>{ruleName(r.rule)}</b><span className="muted">{when(r)}</span><br />{shadowLine(r)}
            {r.reasons.length > 0 && <ul className="sheet-list">{r.reasons.map((x) => (
              <li key={x.symbol}><b>{x.symbol}</b> · {x.verdict === "veto" ? "would veto" : "would halve"}: {x.why}</li>))}</ul>}
            {r.costUsd !== null && r.costUsd > 0 && <div className="muted" style={{ fontSize: "var(--t-cap)" }}>AI cost {usd(r.costUsd)}</div>}
          </li>))}</ul>
      </Sheet>
    </li>
  );
}

/** One event in plain words. Halts name their kind; commands say what was asked. */
function eventText(e: HealthData["events"][number]): string {
  if (e.type === "halt" && typeof e.payload?.kind === "string") return `Halt: ${haltText({ kind: e.payload.kind, reason: String(e.payload.reason ?? ""), ts: e.ts })}`;
  // by what they carry (lib/healthwords.ts): why a halt ended, the clock's start and end, a command waiting or refused
  if (e.type === "halt_cleared") return haltClearedText(e.payload);
  if (e.type === "clock_skew") return clockSkewText(e.payload);
  if (e.type === "preopen_shadow_failing") return shadowFailingText(e.payload);
  const cmd = commandEventText(e.type, e.payload);
  if (cmd) return cmd;
  if (e.type.startsWith("command_")) return `You asked to ${commandText(e.type.slice("command_".length))}`;
  const refused = refusedPayloadText(e.type, e.payload) ?? dataLateText(e.type, e.payload);
  if (refused) return refused;
  const ca = caEvent(e); // #266 corporate actions (kb_health lists them once 0021 is applied)
  if (ca) return ca.head;
  return EV[e.type] ?? e.type.replace(/_/g, " ");
}

/** Payload detail: engine_start's code version and fingerprint have their own card, so only their short form shows here. */
function summary(p: Record<string, unknown>) {
  return Object.entries(p ?? {}).filter(([k, v]) => v !== null && typeof v !== "object" && k !== "kind").slice(0, 6)
    .map(([k, v]) => k === "fingerprint" ? `fingerprint: ${String(v).split(";")[0]}` : `${k.replace(/_/g, " ")}: ${String(v)}`).join(" · ");
}
