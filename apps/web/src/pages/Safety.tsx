import "./safety.css";
import { RunBadges } from "../profiles/RunBadges";
import { useQuery } from "@tanstack/react-query";
import { CheckTile } from "../components/CheckTile";
import { IconChip, TileButton, TileLink, type TileIcon, type Tone } from "../components/Tiles";
import { Ill } from "../profiles/Picker";
import { runFacts, useRunProfile } from "../profiles/runs";
import "../profiles/profiles.css";
import { SkLines } from "../components/PageShapes";
import { Fragment, useState, type ReactNode } from "react";
import { Accordion } from "../components/Accordion";
import { StatusRow, allRed, noDecisionRows } from "../components/StatusRows";
import { Sheet } from "../components/Sheet";
import { engineChip, useRunCtx } from "../components/Shell";
import { JournalSteps, TradingLine, tradingState } from "../components/TradingState";
import { api, type Heartbeat } from "../lib/api";
import { KEEP_MS, WHY_BEHIND, behindText, parseRunning, releaseBehind } from "../lib/release";
import { ruleName } from "../lib/explain";
import { Empty, ErrorState, RuleName } from "../components/States";
import { poll } from "../lib/poll";
import { clock, dateEt, day, timeBoth } from "../lib/fmt";
import { Skeleton } from "../components/Skeleton";
import { HaltTag, experimentsOf } from "../components/Experiment";
import { findExperiment } from "../lib/experiment";
import { NAME } from "../brand/brand";
import { type ShadowReview, shadowLine } from "../lib/engineevents";
import { refusedPayloadText } from "../lib/healthwords";
import { FreshNote } from "../components/Fresh";
import { HaltChip } from "../components/HaltChip";
import { lagFreshness } from "../lib/ownernotes";
import { ReconcileAccept } from "../components/ReconcileAccept";
import { readDeadmanState } from "../lib/deadman";
import { UNKNOWN_STOPS, holdingsLine } from "../lib/stopfacts";
import { safetyLine } from "../lib/safetyline";
import { type ShadowFailing } from "../lib/haltfeed";
import { KIND_TONE, LINE_TONE, NEWS, NO_RECON, PROC, budgetView, eventDetail, eventText, failingLine, failingText, procView, profileLine, safetyView, usd, versionView, type Kv } from "../lib/safetyview";
export { SAFETY_NET_TEXT, WATCHDOG_TEXT, procState, shortHost } from "../lib/safetyview";
import { Controls } from "./Controls";

function Proc({ h }: { h: Heartbeat }) {
  const p = procView(h);
  return (
    <tr>
      <td><div style={{ display: "flex", alignItems: "center", gap: "var(--sp-2)" }}>
          <svg width="10" height="10" aria-hidden="true"><circle cx="5" cy="5" r="4" fill={p.ok ? "var(--sea)" : p.stale ? "var(--stale)" : "var(--warn-text)"} /></svg>
          <b>{p.name}</b><span className="sr-only">{p.ok ? "healthy" : "not healthy"}</span></div>
        <div className="muted" style={{ fontSize: "var(--t-cap)" }}>{p.what}</div></td>
      <td title={p.code ? `code: ${p.code}` : undefined}>{p.state}</td>
      <td className="num">{p.age}</td>
      <td className="muted num" style={{ fontSize: "var(--t-cap)" }}>{p.detail}</td>
    </tr>
  );
}

/** A sheet's or a card's rows (.kv): the name, a gap, the value, and a bar under it when the row has one. */
function Rows({ rows, bar }: { rows: (Kv & { bar?: number })[]; bar?: (f: number) => ReactNode }) {
  return <>{rows.map((r) => <Fragment key={r.k}><span>{r.k}</span><span /><span className={`v${r.num ? " num" : ""}${r.tone && r.tone !== "warn" ? ` ${r.tone}` : ""}`} style={r.tone === "warn" ? { color: "var(--warn-text)" } : undefined}>{r.v}</span>{r.bar !== undefined && bar?.(r.bar)}</Fragment>)}</>;
}

/** S32/S36: today's LLM spend against the caps. */
function LlmBudgetCard() {
  const q = useQuery({ queryKey: ["llm_budget"], queryFn: api.llmBudget, ...poll(30_000) });
  // Stock summaries (0023): their own caps, spent by the dashboard's /api/summary. Null until 0023 is applied.
  const sq = useQuery({ queryKey: ["summary_spend"], queryFn: api.summarySpend, retry: false, ...poll(60_000) });
  if (q.isPending) return <section className="card"><h2>LLM budget</h2>{/* D7-10 (#1669): two .sk lines, never the word */}<SkLines label="Loading the LLM budget" /></section>;
  if (q.isError) return <section className="card"><h2>LLM budget</h2><ErrorState compact what="The LLM budget" error={q.error} retry={() => q.refetch()} /></section>;
  const v = budgetView(q.data, sq.data);
  const bar = (frac: number) => <div className="prog bar-row" aria-hidden="true"><i style={{ width: `${Math.min(100, frac * 100)}%`,
    background: frac >= 1 ? "var(--fail)" : frac >= 0.8 ? "var(--warn)" : undefined }} /></div>;
  return (
    <section className="card" aria-labelledby="llm-h">
      <div style={{ display: "flex", gap: "var(--sp-2)", alignItems: "center" }}>
        <h2 id="llm-h" style={{ margin: 0 }}>LLM budget</h2><span className={`tag ${v.cls}`}>{v.label}</span>
      </div>
      <p style={{ fontSize: "var(--t-sm)" }} className={v.breach ? "loss" : undefined}>{v.text}</p>
      <div className="kv"><Rows rows={v.rows} bar={bar} /></div>
      <p className="muted" style={{ fontSize: "var(--t-cap)", marginBottom: 0 }}>{v.foot}</p>
    </section>
  );
}

/** Which code the engine runs (heartbeat) and the strategy fingerprint it logged at its last start. */
function VersionCard({ h }: { h: HealthData }) {
  const v = versionView(h);
  return (
    <section className="card" aria-labelledby="ver-h">
      <h2 id="ver-h">Engine version</h2>
      <div className="kv">
        <Rows rows={v.rows} />
        {v.rules.map((p) => (
          <span key={p.key} style={{ display: "contents" }}><RuleName code={p.key} exp={findExperiment(p.key, experimentsOf(h.heartbeat))} /><span /><span className="v num">{p.hash}</span></span>
        ))}
      </div>
      {v.unknown && <p className="loss" style={{ fontSize: "var(--t-sm)" }}>{v.unknown}</p>}
      <ReleaseBehind code={v.running} />
      {v.mismatch && <p className="muted" style={{ fontSize: "var(--t-sm)" }}>{v.mismatch}</p>}
      <p className="muted" style={{ fontSize: "var(--t-cap)", marginBottom: 0 }}>{v.foot}</p>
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
      <p style={{ fontSize: "var(--t-sm)", margin: "var(--sp-2) 0 0" }}>{q.isPending ? "Asking GitHub how far main is ahead of the running release…" : behindText(run, q.data)}
        {q.data?.newest && q.data.newest !== run.label && <> Newest release: <span className="num">{q.data.newest}</span>.</>}</p>
      {!!q.data?.behind && <p className="muted" style={{ fontSize: "var(--t-cap)", margin: "var(--sp-1) 0 0" }}>{WHY_BEHIND}</p>}
    </div>
  );
}

/** v4 Engine (docs/design/mobile_first_v4.md, "Engine"): is it running, and is it safe. The status, a halt, four
 *  safety checks and today first; the technical detail (version, fingerprints, LLM budget, processes, halts, the
 *  operations log) behind one "Technical details" row. */
export function Health() {
  const q = useQuery({ queryKey: ["health"], queryFn: api.health, ...poll(15_000) });
  // W6-3 / B6-1 (#1577, #1517): the last-resort stop's readiness from migration 0093 (null until it is applied)
  const dm = useQuery({ queryKey: ["deadman_state"], queryFn: () => api.deadmanState().then(readDeadmanState), retry: false, ...poll(60_000) });
  const { run, overview, risk, red, stops = UNKNOWN_STOPS, overviewError, retryOverview } = useRunCtx();
  const profile = runFacts(run, useRunProfile(run.id, run.kind === "paper").data);
  // N3: a refused broker answer links to the books sheet (the "Books and broker" check)
  const [books, setBooks] = useState(false);
  const openBooks = (ev: { preventDefault(): void }) => { ev.preventDefault(); setBooks(true); };
  // The run's controls (pages/Controls.tsx), moved from Run & settings: the first block under the status, and shown
  // also while the engine's health is loading or failed, so stopping never waits on it. They need the overview: say so
  // while it loads or if it failed, rather than leaving them out without a word.
  const live = run.kind === "paper" && ["scheduled", "running", "paused"].includes(run.status);
  const controls = live && (overview ? <Controls run={run} overview={overview} />
    : overviewError ? <ErrorState what="The run controls" error={overviewError} retry={retryOverview} />
    : <section className="card" aria-labelledby="ctl-h"><h2 id="ctl-h">Controls</h2><SkLines label="Loading the controls" /></section>);
  // The controls stand in the same place of the page whatever the health answer does (loading, failed, there): drawn in
  // another place React would start them again, and a command being sent would lose its question and its error.
  if (q.isPending || q.isError) return (
    <>
      <h1 className="page-title">Safety</h1>
      <RunBadges run={run} />
      <div className="safety-cols"><div className="safety-state" />
        {/* #1340: the controls block also says a scheduled level change ("Balanced today; Hunter from …") until it applies */}
        <div className="safety-controls">{controls}</div>
        <div className="safety-checks">{q.isPending ? <Skeleton /> : <ErrorState what="The engine's health" error={q.error} retry={() => q.refetch()} />}</div>
      </div>
    </>
  );
  const h = q.data;
  const procs = h.heartbeat.filter((b) => b.process in PROC);
  const chip = engineChip({ ...(overview ?? {}), heartbeat: h.heartbeat } as never, run, h.events);
  const view = safetyView({ h, dm: dm.data, run, stops, chip: chip as never });
  const { engine, beatTs, md, decision, recon, shadow, failing } = view;
  const ts = run.kind === "paper" ? tradingState(run, { pending_commands: [], halts_today: [], ...(overview ?? {}), heartbeat: h.heartbeat }, h.events) : null;
  // a breach is a halt even where the shell's red list has not got it (the risk strip's items)
  const line = safetyLine({ run, chip, red: red?.length ? red : risk?.severity === "breach" ? risk.items : [],
    warn: risk?.severity === "warn" ? risk.items : [] });
  return (
    <>
      {/* page_map_v5.md section 2 (#1322): Engine is now Safety: one status sentence, the two controls moved here from
          Run & settings, then the checks, today and the technical details */}
      <h1 className="page-title">Safety</h1>
      <RunBadges run={run} />
      <div className="safety-cols"><div className="safety-state">
      <div className={`ti-panel tn-${LINE_TONE[line.tone]} safety-line ${line.tone}`} role={line.tone === "red" ? "alert" : undefined}>
        <IconChip icon={line.tone === "ok" || line.tone === "calm" ? "safety" : "warn"} size="l" tick={line.tone === "ok"} />
        <span><b>{line.state}</b> {line.next}
          <br /><span className="muted">{chip.text}{beatTs ? chip.fresh?.text && <> · <FreshNote f={chip.fresh} what={NAME} inline /></> : <> · has not checked in yet</>}</span></span>
      </div>
      {ts && <p className="trading-state" role={ts.tone === "red" ? "alert" : undefined}><span className="sr-only">Trading: </span><TradingLine s={ts} />
        {ts.halt && <> <HaltChip h={ts.halt} label="Why it halted" link={false} /></>}</p>}
      {/* W-3: what the engine's own block means, in a sentence (lib/entryblock.ts); never its code */}
      {ts?.detail && <p className="muted trading-detail" style={{ margin: "0 0 var(--sp-3)", fontSize: "var(--t-sm)" }}>{ts.detail}</p>}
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

      </div>
      <div className="safety-controls">{controls}</div>

      <div className="safety-checks">
      <h2 className="section-h">Safety checks</h2>
      <ul className="ck-grid">
        {view.checks.map((c) => (
          <CheckTile key={c.key} id={c.key === "books" ? "books" : undefined} state={c.state} word={c.word} name={c.name} line={c.line} {...(c.key === "books" ? { open: books, setOpen: setBooks } : {})}>
            {c.key === "books" && recon ? <ReconcileAccept state={recon} engineLive={chip.live} waiting={h.pending_commands.some((x) => x.kind === "accept_reconcile")} />
              : <>{c.text.map((p) => <p key={p.t} className={p.muted ? "muted" : undefined}>{p.t}</p>)}{c.rows.length > 0 && <div className="kv"><Rows rows={c.rows} /></div>}</>}
          </CheckTile>
        ))}
        {!recon && (
          <Sheet open={books} onClose={() => setBooks(false)} title="Records and broker">
            <p>{NO_RECON}</p>
          </Sheet>
        )}
      </ul>

      <h2 className="section-h">Today</h2>
      <ul className="ti-tiles">
        {/* #1334 b: the weekly rule's decision (its last one and what comes next), not the retired dip rule's day scan,
            which moved into Technical details */}
        {decision && <SheetRow head="Weekly decision" line={decision.line} icon="cal" tone="cyan">
          <p>{decision.text}</p>
          <div className="kv"><Rows rows={decision.rows} /></div>
        </SheetRow>}
        {(shadow.length > 0 || failing.length > 0) && <ShadowRow reviews={shadow} failing={failing} />}
        <li><TileLink to="/rule#evidence" tone="blue" lead={<IconChip icon="trend" />} title="Rule" sub="The ten-year test and the pass mark for real money" /></li>
        {run.kind === "paper" && <li className={`pf-k-${profile.kind}`}><TileLink to="/settings?s=runs" tone={KIND_TONE[profile.kind]} lead={<Ill kind={profile.kind} />} title={`Profile: ${profile.chip}`}
          sub={profileLine(profile)} /></li>}
      </ul>
      {view.pending && <p className="muted" style={{ fontSize: "var(--t-sm)", margin: 0 }}>{view.pending}</p>}

      <Accordion title="Technical details" hint="version, processes, AI cost, halts, log">
        <VersionCard h={h} />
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
          {view.halts.length ? (
            <ul style={{ margin: 0, paddingLeft: "var(--sp-5)", fontSize: "var(--t-sm)" }}>{view.halts.map(({ x, at, why, resolved, cleared }, i) => (
              <li key={i}><span className="num">{at}</span> <HaltChip h={x} cleared={cleared} resolved={resolved} /><HaltTag x={x} all={h.halts} />
                {resolved && <> <span className="tag allow" title="The engine's heartbeat came back after this halt">resolved</span></>}
                {cleared && <> <span className="tag allow" title="This halt is over: the engine cleared it">cleared {clock(cleared)}</span></>}
                {why && <div className="muted" style={{ fontSize: "var(--t-cap)" }}>{why}</div>}</li>))}</ul>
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
                  {eventDetail(e.payload)}</td>
              </tr>))}</tbody>
          </table>
        </section>
      </Accordion>
      </div></div>
    </>
  );
}

function SheetRow({ head, line, icon, tone, children }: { head: string; line: string; icon: TileIcon; tone: Tone; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <li>
      <TileButton tone={tone} lead={<IconChip icon={icon} />} title={head} sub={line} onClick={() => setOpen(true)} />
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
  const failLine = fail ? failingLine(fail) : null;
  const when = (r: ShadowReview) => (r.session ? ` · ${day(r.session)}` : "");
  return (
    <li>
      <TileButton tone="violet" lead={<IconChip icon="eye" />} title="News check" onClick={() => setOpen(true)}
        sub={<>{failLine ?? (first ? `${shadowLine(first)}${reviews.length > 1 ? ` · ${ruleName(first.rule)}` : ""}` : "")}<br /><span className="observer-tag">{NEWS.tag}</span></>} />
      <Sheet open={open} onClose={() => setOpen(false)} title={NEWS.title}>
        <p><span className="observer-tag">{NEWS.tag}</span></p>
        <p>{NEWS.text}</p>
        {failing.map((f) => <p key={f.rule} style={{ color: "var(--warn-text)" }}>{failingText(f)}</p>)}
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

