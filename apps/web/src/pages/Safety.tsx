import "./safety.css";
import { RunBadges } from "../profiles/RunBadges";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ListCard, ListLoading, ListRow, RowWait, SectionHead, StatusCard } from "../components/Cards";
import type { TileIcon, Tone } from "../components/Tiles";
import { runFacts, useRunProfile } from "../profiles/runs";
import { SkLines } from "../components/PageShapes";
import { Fragment, useContext, useEffect, useState, type ReactNode } from "react";
import { FoldsEager } from "../components/Accordion";
import { FactBody, allRed } from "../components/StatusRows";
import { stateDetail } from "../lib/blockdetail";
import { noDecisionFacts, retiredFacts } from "../lib/statusrows";
import { haltText } from "../lib/derive";
import { Sheet } from "../components/Sheet";
import { engineChip, useRunCtx } from "../components/Shell";
import { JournalSteps, TradingLine } from "../components/TradingState";
import { api, type Heartbeat } from "../lib/api";
import { KEEP_MS, WHY_BEHIND, behindText, parseRunning, releaseBehind } from "../lib/release";
import { ruleName } from "../lib/explain";
import { Empty, ErrorState } from "../components/States";
import { RuleName } from "../components/RuleName";
import { EVENT_LABELS } from "../lib/eventNames";
import { poll } from "../lib/poll";
import { clock, dateEt, day, timeBoth } from "../lib/fmt";
import { experimentsOf } from "../components/Experiment";
import { HaltTag } from "../components/HaltTag";
import { engineDetail, findExperiment } from "../lib/experiment";
import { NAME } from "../brand/brand";
import { type ShadowReview, shadowLine } from "../lib/shadowreview";
import { refusedPayloadText } from "../lib/healthwords";
import { Reserve } from "../components/Reserve";
import { FreshNote } from "../components/Fresh";
import { HaltChip, HaltSheetBody } from "../components/HaltChip";
import { lagFreshness } from "../lib/ownernotes";
import { ReconcileAccept } from "../components/ReconcileAccept";
import { readDeadmanState } from "../lib/deadman";
import { UNKNOWN_STOPS, holdingsLine } from "../lib/stopfacts";
import { LOADING_FIGURES, NET_OFF, UNKNOWN_HOLDINGS, UNREAD, checkTally, pauseCaption } from "../lib/safetycards";
import { newestBeats } from "../lib/engineseen";
import { healthLink, pageFacts, unsureItems } from "../lib/safetypage";
import { usePauseUnsure } from "../lib/commandstore";
import { useRunGone } from "../lib/rungone";
import { LEVELS } from "../lib/model";
import { type ShadowFailing } from "../lib/haltfeed";
import { macNotes } from "../lib/macreport";
import { KIND_TONE, NEWS, NO_RECON, PROC, budgetView, eventDetail, eventText, failingLine, failingText, procView, profileLine, type safetyView, usd, versionView, type Kv } from "../lib/safetyview";
export { SAFETY_NET_TEXT, WATCHDOG_TEXT, procState, shortHost } from "../lib/safetyview";
import { Controls } from "./Controls";
import { SafetyFallback } from "../components/SafetyFallback";
import { MAYBE_LIVE_RUN, NO_LIVE_RUN, controlsFor, goneRun, unreadRun } from "../lib/controlwords";

function Proc({ h, events }: { h: Heartbeat; events: HealthData["events"] }) {
  const p = procView(h, events);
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

// M10 1.22 (#447): generated from src/kaibot/engine/event_names.py (one registry of event names)
const EV: Record<string, string> = EVENT_LABELS;
interface Note { key: string; tone: "red" | "amber" | "blue"; title: string; sub?: string; head: string; body: ReactNode }
/** The ages on this page move on while no answer comes, so an old check-in never keeps its green. */
function useTick(ms: number) {
  const [, tick] = useState(0);
  useEffect(() => { const id = setInterval(() => { if (!document.hidden) tick((n) => n + 1); }, ms); return () => clearInterval(id); }, [ms]);
}

/** Safety (owner's page of 22 Dec 2026, work/ios/cleanup.md 2): the status card, what needs a look, the two controls, the
 *  checks, this run. The three parts keep their places whatever loads, fails or is missing, so a command being sent keeps
 *  its question and its error. The words of the card and the rows: lib/safetycards.ts. */
export function Health() {
  const q = useQuery({ queryKey: ["health"], queryFn: api.health, ...poll(15_000) });
  // W6-3 / B6-1 (#1577, #1517): the last-resort stop's readiness from migration 0093 (null until it is applied)
  const dm = useQuery({ queryKey: ["deadman_state"], queryFn: () => api.deadmanState().then(readDeadmanState), retry: false, ...poll(60_000) });
  const { run, viewed, runsUnread, overview, risk: found, red, close, link, stops = UNKNOWN_STOPS, filling, overviewError, retryOverview } = useRunCtx();
  const paper = run.kind === "paper", rp = useRunProfile(run.id, paper), profile = runFacts(run, rp.data);
  useTick(5_000);
  // one sheet at a time, by its row; N3: a refused broker answer links to the books' one
  const [sheet, setSheet] = useState<string | null>(null), [tech, setTech] = useState(false);
  const qc = useQueryClient(), unsure = usePauseUnsure(run, overview ?? null, qc.getQueryState(["overview", run.id])?.dataUpdatedAt ?? 0);
  const risk = found && unsure ? { ...found, items: unsureItems(found.items) } : found, [asking, setAsking] = useState(false); // a question is open in what stands in for the controls
  const eager = useContext(FoldsEager), gone = useRunGone(run);
  const openBooks = (ev: { preventDefault(): void }) => { ev.preventDefault(); setSheet("books"); };
  const live = paper && ["scheduled", "running", "paused"].includes(run.status), loading = !q.data && !q.isError;
  const seen = healthLink(link, q.isError, q.error, !!overview), h0 = q.data && { ...q.data, heartbeat: Array.isArray(q.data.heartbeat) ? newestBeats(q.data.heartbeat, overview?.heartbeat) : q.data.heartbeat };
  const p = h0 ? pageFacts({ unsure, h: h0, chipOf: () => engineChip({ ...(overview ?? {}), heartbeat: h0.heartbeat } as never, run, h0.events), run, viewed, overview, risk, red, close, link: seen, stops, dm: dm.data, dmFailed: dm.isError, netsOff: !paper || rp.isSuccess ? profile.netsOff : null, netsFailed: rp.isError, unread: q.isError }) : null, h = p ? h0 : undefined;
  const { hero, chip, view, ts, line, rows = [], lost } = p ?? {}, tally = checkTally(rows);
  const self = view?.checks.find((c) => c.key === "engine"), lag = view && lagFreshness(view.engine?.detail);
  const notes = !!risk && risk.severity !== "ok" && !allRed(risk), breach = risk?.severity === "breach" || !!risk?.red?.length;
  // what needs a look, as rows of one card between the status and the controls
  const list: Note[] = [
    ...(chip?.journal ? [{ key: "journal", tone: "red" as const, title: `${NAME} stopped because its journal is damaged`, sub: "Needs you at the Mac", head: "Stopped: its journal is damaged", body: <JournalSteps stops={stops} /> }] : []),
    ...(ts?.halt ? [{ key: "halt", tone: "red" as const, title: "Why it halted", sub: haltText(ts.halt), head: "Halt", body: <HaltSheetBody h={ts.halt} link={false} /> }] : []),
    ...(notes ? [{ key: "risk", tone: breach ? "red" as const : "amber" as const, title: risk.items[0], sub: risk.items.length > 1 ? `${risk.items.length - 1} more` : undefined, head: breach ? "Limit or safety halt in force" : "Heads up",
      body: <><ul className="sheet-list">{risk.items.map((t) => <li key={t}>{t}</li>)}</ul><p className="muted">{NAME} applies its limits by itself. {holdingsLine(stops)}</p></> }] : []),
    ...(view && chip ? [...p!.alarms, ...(live ? retiredFacts(view.md) : []), ...noDecisionFacts(view.md, chip.live ? null : h!.events, stops)].map((f) => ({ key: f.key, tone: f.tone === "breach" ? "red" as const : f.tone === "warn" ? "amber" as const : "blue" as const, title: f.head ?? f.title, sub: [f.text, f.more ?? f.review].filter(Boolean).join(" · "), head: f.title, body: <FactBody f={f} /> })) : []),
    // O8-4 (#2042): the Mac's alarms are off, or its nightly job failed
    ...macNotes(view?.engine?.detail).map((n) => ({ key: n.key, tone: "amber" as const, title: n.title, sub: n.sub, head: n.head,
      body: <>{n.text.map((t) => <p key={t}>{t}</p>)}{n.steps.length > 0 && <><p><b>What to do</b></p><ol className="sheet-list">{n.steps.map((t) => <li key={t}>{t}</li>)}</ol></>}</> })),
  ];
  return (
    <>
      <h1 className="page-title">Safety</h1>
      <div className="safety-cols"><div className="safety-state">
        {hero ? <StatusCard tone={hero.tone} icon={hero.icon} title={hero.title} line={hero.line} onPress={() => setSheet("engine")} facts={p!.facts} />
          : loading ? <StatusCard loading tone="grey" icon="safety" title="" label="Loading the status" facts={["Run started", "Next decision", "Last check-in"].map((label) => ({ label, value: "\u00a0" }))} />
          : <StatusCard tone="amber" icon="warn" title="Not known" line={UNREAD} />}
        {self && <Sheet open={sheet === "engine"} onClose={() => setSheet(null)} title={NAME}>
          {line && <p className="trading-state"><span className="sr-only">Trading: </span><TradingLine s={line} /></p>}
          {/* W-3: what the engine's own block means, in a sentence (lib/entryblock.ts); never its code */}
          {stateDetail(ts) && <p className="muted trading-detail">{stateDetail(ts)}</p>}
          {self.text.map((x) => <p key={x.t}>{x.t}</p>)}<div className="kv"><Rows rows={self.rows} /></div>
          {/* N6 (#724): which machine to look at */}
          {chip && !chip.live && chip.host && <p className="muted last-seen">Last seen on <span className="num">{chip.host}</span>{view?.beatTs ? `, ${timeBoth(view.beatTs)}` : ""}</p>}
        </Sheet>}
        <RunBadges run={run} />
        <Reserve id="safety-notes" waiting={loading || !!filling}>{list.length > 0 && <ListCard label="Needs a look">{list.map((n) => (
          <Fragment key={n.key}><ListRow icon="warn" tone={n.tone} title={n.title} sub={n.sub} onPress={() => setSheet(`note-${n.key}`)} />
            <Sheet open={sheet === `note-${n.key}`} onClose={() => setSheet(null)} title={n.head}>{n.body}</Sheet></Fragment>))}</ListCard>}</Reserve>
        {/* N7 (#724): a record the dashboard has not caught up with */}
        {lag && <FreshNote f={lag} what="Figures" />}
      </div>
      {/* the controls stand here in every state: Pause buying and Sell everything never wait for an answer (#1971, #1974) */}
      <div className="safety-controls">{asking || gone || (!live && runsUnread) ? <SafetyFallback text={gone ? goneRun(run) : MAYBE_LIVE_RUN} retry={() => { void qc.invalidateQueries({ queryKey: ["runs"] }); }} onHeld={setAsking} />
        : !live ? <p className="ctl-cap">{NO_LIVE_RUN}</p> : <>
        <p className="ctl-cap">{controlsFor(run, viewed)}{runsUnread && <span className="warn-text"> {unreadRun(run)}</span>}</p>
        <Controls unread={runsUnread} run={run} overview={overview} dbDown={link?.dbDown} caption={pauseCaption(!!hero?.sells, !hero || !!chip?.live, seen, lost)} />
        {!overview && (overviewError ? <><ErrorState compact what="The run's figures" error={overviewError} retry={retryOverview} /><p className="muted" style={{ margin: 0 }}>{UNKNOWN_HOLDINGS}</p></>
          : <p className="sr-only" role="status">{LOADING_FIGURES}</p>)}</>}</div>

      <div className="safety-checks">
        <SectionHead count={rows.length ? tally.text : undefined} countTone={tally.tone}>Safety checks</SectionHead>
        {!h ? loading ? <ListLoading rows={6} label="Loading the safety checks" /> : <ErrorState what="The engine's health" error={q.error ?? "an answer of another shape"} retry={() => q.refetch()} />
          : <ListCard>{rows.map((r) => { const c = view!.checks.find((x) => x.key === r.key); return (
            <Fragment key={r.key}><ListRow icon={r.icon} tone={r.state.tone} title={r.name} sub={r.sub} state={r.state} chevron={false} testID={`check-${r.key}`} onPress={() => setSheet(r.key)} />
              <Sheet open={sheet === r.key} onClose={() => setSheet(null)} title={r.name}>
                {r.state.word === "Switched off" && <p className="warn-text">{NET_OFF}</p>}
                {r.key === "books" ? view!.recon ? <ReconcileAccept state={view!.recon} unread={view!.unread} engineLive={!!chip?.live} lost={!!lost} waiting={h.pending_commands.some((x) => x.kind === "accept_reconcile")} /> : <p>{NO_RECON}</p>
                  : <>{c?.text.map((x) => <p key={x.t} className={x.muted ? "muted" : undefined}>{x.t}</p>)}{!!c?.rows.length && <div className="kv"><Rows rows={c.rows} /></div>}</>}
              </Sheet></Fragment>); })}
            {/* the stop orders' row comes with the book, after the others: its place is kept (owner, 24 Dec 2026) */}
            {filling && !rows.some((r) => r.key === "stops") && <RowWait />}</ListCard>}

        <SectionHead>This run</SectionHead>
        {/* three of its rows come with the engine's answer, in the middle: shown whole (owner, 24 Dec 2026) */}
        {loading ? <ListLoading rows={4} label="Loading this run" /> : <ListCard>
          {/* #1340: the level is changed on the Rule page, in a sheet with a confirmation and a receipt */}
          {live && run.level && <ListRow icon="gauge" tone="blue" title={`Level: ${LEVELS[run.level].name}`} sub="Changed on the Rule page" to="/rule" />}
          {/* #1334 b: the rule's decision (its last one and what comes next) */}
          {view?.decision && <SheetRow head={view.decision.head} line={view.decision.line} icon="cal" tone="cyan">
            <p>{view.decision.text}</p><div className="kv"><Rows rows={view.decision.rows} /></div></SheetRow>}
          {!!view && (view.shadow.length > 0 || view.failing.length > 0) && <ShadowRow reviews={view.shadow} failing={view.failing} />}
          {paper && <ListRow to="/settings?s=runs" icon="sliders" tone={KIND_TONE[profile.kind]} title={rp.isSuccess ? `Profile: ${profile.chip}` : "Profile"} sub={rp.isSuccess ? profileLine(profile) : rp.isError ? "It could not be read" : "Loading"} />}
          <ListRow to="/rule#evidence" icon="trend" tone="violet" title="Rule" sub="What it does and its record" />
          {h && <ListRow icon="list" title="Technical details" sub="Version, processes, AI cost, halts, log" expanded={tech} onPress={() => setTech(!tech)} />}
        </ListCard>}
        {h && !overview && view?.pending && <p className="muted" style={{ fontSize: "var(--t-sm)", margin: 0 }}>{view.pending}</p>}
        {h && (tech || eager) && <Technical h={h} view={view!} openBooks={openBooks} />}
      </div></div>
    </>
  );
}

/** Version, processes, AI cost, halts and the log: asked for and drawn only once it is opened. */
function Technical({ h, view, openBooks }: { h: HealthData; view: ReturnType<typeof safetyView>; openBooks: (ev: { preventDefault(): void }) => void }) {
  const { close } = useRunCtx(), procs = h.heartbeat.filter((b) => b.process in PROC);
  return (
    <article className="lc-tech" aria-label="Technical details">
        <VersionCard h={h} />
        <section className="card" aria-labelledby="proc-h">
          <h2 id="proc-h">Processes</h2>
          <table className="list" tabIndex={0} aria-label="Processes">
            <thead><tr><th>Process</th><th>State</th><th>Last heartbeat</th><th>Detail</th></tr></thead>
            <tbody>{procs.length ? procs.map((b) => <Proc key={b.process} h={b} events={h.events} />) : <tr><td colSpan={4} className="muted">No process has reported yet.</td></tr>}</tbody>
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
                <td title={`code: ${e.type}`}>{eventText(e, EV, { events: h.events, detail: engineDetail(h.heartbeat), told: close?.rec.told })}
                  {refusedPayloadText(e.type, e.payload) && <> <a href="#books" onClick={openBooks}>Check the records</a></>}</td>
                <td className="muted num" style={{ fontSize: "var(--t-cap)", maxWidth: 560, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                  {eventDetail(e.payload)}</td>
              </tr>))}</tbody>
          </table>
        </section>
    </article>
  );
}

function SheetRow({ head, line, icon, tone, children }: { head: string; line: string; icon: TileIcon; tone: Tone; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <ListRow icon={icon} tone={tone} title={head} sub={line} onPress={() => setOpen(true)} />
      <Sheet open={open} onClose={() => setOpen(false)} title={head}>{children}</Sheet>
    </>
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
    <>
      <ListRow tone="violet" icon="eye" title="News check" onPress={() => setOpen(true)}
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
    </>
  );
}

