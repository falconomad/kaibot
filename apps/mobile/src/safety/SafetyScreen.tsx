// Safety (the web's pages/Safety.tsx): the status card, the two controls, the checks, this run, the technical details.
// Every sentence, check and figure comes from the web's lib/safetypage.ts; the controls from lib/useControls.ts. The
// controls are drawn as soon as the run is known, also while the engine's health loads or failed: stopping never waits.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useEffect, useState } from "react";
import { View } from "react-native";
import { stateDetail } from "@kaibot/shared/blockdetail";
import { haltText } from "@kaibot/shared/derive";
import { MAYBE_LIVE_RUN, NO_LIVE_RUN, controlsFor, goneRun, unreadRun } from "@kaibot/shared/controlwords";
import { readDeadmanState } from "@kaibot/shared/deadman";
import { shadowLine } from "@kaibot/shared/shadowreview";
import { engineDetail, experimentsFrom, findExperiment } from "@kaibot/shared/experiment";
import { engineWords } from "@kaibot/shared/enginewords";
import { ruleName } from "@kaibot/shared/explain";
import { clock, dateEt, day, timeBoth } from "@kaibot/shared/fmt";
import { type RunFacts, runFacts, useRunProfile } from "@kaibot/shared/profiles/runs";
import { poll } from "@kaibot/shared/poll";
import { KEEP_MS, WHY_BEHIND, behindText, parseRunning, releaseBehind } from "@kaibot/shared/release";
import { NEWS, NO_RECON, PROC, budgetView, eventDetail, eventText, failingLine, failingText, procView, profileLine, type safetyView, usd, versionView } from "@kaibot/shared/safetyview";
import { refusedPayloadText } from "@kaibot/shared/healthwords";
import { macNotes } from "@kaibot/shared/macreport";
import { noDecisionFacts, retiredFacts } from "@kaibot/shared/statusrows";
import { LEVELS } from "@kaibot/shared/model";
import { LOADING_FIGURES, NET_OFF, UNKNOWN_HOLDINGS, UNREAD, checkTally, pauseCaption } from "@kaibot/shared/safetycards";
import { newestBeats } from "@kaibot/shared/engineseen";
import { healthLink, pageFacts, unsureItems } from "@kaibot/shared/safetypage";
import { usePauseUnsure } from "@kaibot/shared/commandstore";
import { useRunGone } from "@kaibot/shared/rungone";
import { engineChip } from "@kaibot/shared/shellstate";
import { UNKNOWN_STOPS, holdingsLine } from "@kaibot/shared/stopfacts";
import { NAME } from "@kaibot/shared/brand";
import { lagFreshness } from "@kaibot/shared/ownernotes";
import type { Health, Run } from "@kaibot/shared/types";
import { useRunCtx } from "../run";
import { useTheme } from "../theme";
import { api } from "../webapi";
import { RunBadges } from "../profiles/RunBadges";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { ErrorBoundary } from "../ui/ErrorBoundary";
import { FactBody } from "../ui/FactRow";
import { KV } from "../ui/KV";
import { Tag } from "../ui/Pill";
import { IconChip } from "../ui/Tile";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { ErrorState, Loading } from "../ui/States";
import { T } from "../ui/Text";
import { ListCard, ListLoading, RowWait, ListRow, SectionHead, StatusCard } from "../ui/Cards";
import { Controls } from "./Controls";
import { HaltBody, HaltChip } from "./HaltSheet";
import { Reconcile } from "./Reconcile";
import { StandIn } from "./StandIn";

/** A sheet's or a card's rows; a bar under a row that has one. */
export function KvRows({ rows }: { rows: { k: string; v: string; tone?: string; bar?: number }[] }) {
  const t = useTheme();
  return (
    <View>{rows.map((r, i) => (
      <View key={r.k}>
        <KV k={r.k} first={!i}><T size="sm" weight="600" tone={r.tone === "gain" ? "up" : r.tone === "loss" ? "down" : r.tone === "warn" ? "amber" : "text"} style={{ textAlign: "right", flexShrink: 1 }}>{r.v}</T></KV>
        {r.bar !== undefined && <View style={{ height: 6, borderRadius: 3, backgroundColor: t.c.surface2, overflow: "hidden", marginBottom: t.space[1] }}><View style={{ height: 6, borderRadius: 3, width: `${Math.min(100, Math.max(0, r.bar * 100))}%`, backgroundColor: r.bar >= 1 ? t.c.fail : r.bar >= 0.8 ? t.c.warn : t.c.sea }} /></View>}
      </View>))}</View>
  );
}
/** The ages on this page move on while no answer comes, so an old check-in never keeps its green. */
function useTick(ms: number) {
  const [, tick] = useState(0);
  useEffect(() => { const id = setInterval(() => tick((n) => n + 1), ms); return () => clearInterval(id); }, [ms]);
}
const WAITING = ["Run started", "Next decision", "Last check-in"].map((label) => ({ label, value: " " }));

/** The owner's page of 22 Dec 2026 (work/ios/cleanup.md 2): the status card, what needs a look, the two controls, the
 *  checks, this run. The words of the card and the rows: the web's lib/safetycards.ts. */
export function SafetyScreen() {
  const { run, viewed, runsUnread, overview: told, asOf, risk: found, red, close, link, stops = UNKNOWN_STOPS, overviewError, retryOverview } = useRunCtx(), t = useTheme();
  const qc = useQueryClient(), gone = useRunGone(run), [asking, setAsking] = useState(false); // a question is open in what stands in for the controls
  const overview = asOf ? undefined : told; // the last visit's figures are never Safety's
  const unsure = usePauseUnsure(run, overview ?? null, qc.getQueryState(["overview", run.id])?.dataUpdatedAt ?? 0), risk = found && unsure ? { ...found, items: unsureItems(found.items) } : found;
  const q = useQuery({ queryKey: ["health"], queryFn: api.health, ...poll(15_000) });
  // W6-3 / B6-1: the last-resort stop's readiness from migration 0093 (null until it is applied)
  const dm = useQuery({ queryKey: ["deadman_state"], queryFn: () => api.deadmanState().then(readDeadmanState), retry: false, ...poll(60_000) });
  const paper = run.kind === "paper", rp = useRunProfile(run.id, paper), profile = runFacts(run, rp.data);
  useTick(5_000);
  const live = paper && ["scheduled", "running", "paused"].includes(run.status), refresh = () => Promise.all([q.refetch(), dm.refetch(), retryOverview?.()]);
  const seen = healthLink(link, q.isError, q.error, !!overview);
  const h = q.data && { ...q.data, heartbeat: Array.isArray(q.data.heartbeat) ? newestBeats(q.data.heartbeat, overview?.heartbeat) : q.data.heartbeat };
  const p = h ? pageFacts({ unsure, h, chipOf: () => engineChip({ ...(overview ?? {}), heartbeat: h.heartbeat } as never, run, h.events), run, viewed, overview, risk, red, close, link: seen, stops, dm: dm.data, dmFailed: dm.isError, netsOff: !paper || rp.isSuccess ? profile.netsOff : null, netsFailed: rp.isError, unread: q.isError }) : null;
  const part = p && h ? { h, p, run, risk, stops } : null, loading = !q.data && !q.isError;
  // Three parts, each on its own feet, in places that never change: an answer that lands, fails or breaks a part leaves the
  // controls where they are, with the command they are sending, its question and its error.
  return (
    <Screen anchor="engine" title="Safety" onRefresh={refresh} testID="safety" fallback={(retry) => <StandIn run={run} retry={retry} />}>
      <View style={{ gap: t.space[4] }}><ErrorBoundary name="Safety status">
        {part ? <Status {...part} /> : loading ? <StatusCard loading tone="grey" icon="safety" title="" label="Loading the status" facts={WAITING} /> : <StatusCard tone="amber" icon="warn" title="Not known" line={UNREAD} testID="status" />}
        <RunBadges run={run} />
        {part && <Notes {...part} />}
      </ErrorBoundary></View>
      <View style={{ gap: t.space[4] }}>
        {asking || gone || (!live && runsUnread) ? <StandIn run={null} title={gone ? goneRun(run) : MAYBE_LIVE_RUN} retry={() => { void qc.invalidateQueries({ queryKey: ["runs"] }); }} onHeld={setAsking} />
          : !live ? <T size="cap" tone="text2" style={{ textAlign: "center" }} testID="no-live-run">{NO_LIVE_RUN}</T> : <ErrorBoundary name="Safety controls" fallback={(retry) => <StandIn run={run} retry={retry} />}>
          <T size="cap" tone="text2" style={{ textAlign: "center" }} testID="controls-for">{controlsFor(run, viewed)}{runsUnread ? <T size="cap" tone="amber">{` ${unreadRun(run)}`}</T> : null}</T>
          <Controls unread={runsUnread} run={run} overview={overview} dbDown={link?.dbDown} caption={pauseCaption(!!p?.hero.sells, !p || p.chip.live, seen, p?.lost)} />
          {!overview && (overviewError ? <ErrorState compact what="The run's figures" error={overviewError} retry={retryOverview} /> : <T size="cap" tone="text2" style={{ textAlign: "center" }}>{LOADING_FIGURES}</T>)}
          {!overview && overviewError ? <T size="sm" tone="text2">{UNKNOWN_HOLDINGS}</T> : null}
        </ErrorBoundary>}
      </View>
      <View style={{ gap: t.space[4] }}><ErrorBoundary name="Safety checks">
        {part ? <Checks {...part} /> : <><SectionHead>Safety checks</SectionHead>{loading ? <ListLoading rows={6} label="Loading the safety checks" /> : <ErrorState what="The engine's health" error={q.error ?? "an answer of another shape"} retry={() => void q.refetch()} />}</>}
      </ErrorBoundary>
        <ErrorBoundary name="This run"><ThisRun loading={loading} part={part} run={run} live={live} profile={rp.isSuccess ? profile : null} failed={rp.isError} overview={!!overview} /></ErrorBoundary></View>
    </Screen>
  );
}

type Page = NonNullable<ReturnType<typeof pageFacts>>;
interface PartProps { h: Health; p: Page; run: Run; risk: ReturnType<typeof useRunCtx>["risk"]; stops: typeof UNKNOWN_STOPS }

/** Whether it is running and safe; a tap opens kaibo's own check. */
function Status({ p }: PartProps) {
  const { hero, view: v, ts, line, chip } = p, [open, setOpen] = useState(false), self = v.checks.find((c) => c.key === "engine");
  return (
    <>
      <StatusCard tone={hero.tone} icon={hero.icon} title={hero.title} line={hero.line} facts={p.facts} onPress={() => setOpen(true)} testID="status" />
      <Sheet open={open} onClose={() => setOpen(false)} title={NAME}>
        {line && <T weight="600">{`${line.label} — ${engineWords(line.reason)}`}</T>}
        {stateDetail(ts) ? <T tone="text2">{stateDetail(ts)}</T> : null}
        {self?.text.map((x) => <T key={x.t}>{x.t}</T>)}
        {self && <KvRows rows={self.rows} />}
        {!chip.live && chip.host ? <T size="sm" tone="text2">{`Last seen on ${chip.host}${v.beatTs ? `, ${timeBoth(v.beatTs)}` : ""}`}</T> : null}
      </Sheet>
    </>
  );
}
/** What needs a look, as rows of one card between the status and the controls. */
function Notes({ h, p, run, risk, stops }: PartProps) {
  const { view: v, chip, ts } = p, [open, setOpen] = useState(false), [which, setWhich] = useState(""), breach = risk?.severity === "breach" || !!risk?.red?.length, lag = lagFreshness(v.engine?.detail), close = () => setOpen(false);
  // the red halt bar above the page already says a red one, as on the web's phone layout
  const note = !!risk && risk.severity !== "ok" && !(risk.items.length > 0 && risk.items.every((x) => risk.red?.includes(x)));
  const list: { key: string; tone: "red" | "amber" | "blue"; title: string; sub?: string; head: string; body: ReactNode }[] = [
    ...(chip.journal ? [{ key: "journal", tone: "red" as const, title: `${NAME} stopped because its journal is damaged`, sub: "Needs you at the Mac", head: "Stopped: its journal is damaged", body: <FactBody f={{ body: [{ journal: stops }] }} close={close} /> }] : []),
    ...(ts?.halt ? [{ key: "halt", tone: "red" as const, title: "Why it halted", sub: haltText(ts.halt), head: "Halt", body: <HaltBody h={ts.halt} /> }] : []),
    ...(note && risk ? [{ key: "risk", tone: breach ? "red" as const : "amber" as const, title: risk.items[0], sub: risk.items.length > 1 ? `${risk.items.length - 1} more` : undefined, head: breach ? "Limit or safety halt in force" : "Heads up",
      body: <>{risk.items.map((x) => <T key={x}>{`• ${x}`}</T>)}<T tone="text2">{`${NAME} applies its limits by itself. ${holdingsLine(stops)}`}</T></> }] : []),
    ...[...p.alarms, ...(["scheduled", "running", "paused"].includes(run.status) ? retiredFacts(v.md) : []), ...noDecisionFacts(v.md, chip.live ? null : h.events, stops)].map((f) => ({ key: f.key, tone: f.tone === "breach" ? "red" as const : f.tone === "warn" ? "amber" as const : "blue" as const, title: f.head ?? f.title, sub: [f.text, f.more ?? f.review].filter(Boolean).join(" · "), head: f.title, body: <FactBody f={f} close={close} /> })),
    // O8-4 (#2042): the Mac's alarms are off, or its nightly job failed
    ...macNotes(v.engine?.detail).map((n) => ({ key: n.key, tone: "amber" as const, title: n.title, sub: n.sub, head: n.head,
      body: <>{n.text.map((x) => <T key={x}>{x}</T>)}{n.steps.length > 0 && <><Head>What to do</Head>{n.steps.map((x, i) => <T key={x} selectable>{`${i + 1}. ${x}`}</T>)}</>}</> })),
  ], at = list.find((n) => n.key === which);
  return (
    <>
      {list.length > 0 && <ListCard label="Needs a look">{list.map((n) => <ListRow key={n.key} icon="warn" tone={n.tone} title={n.title} sub={n.sub} onPress={() => { setWhich(n.key); setOpen(true); }} />)}</ListCard>}
      <Sheet open={open && !!at} onClose={close} title={at?.head ?? ""}>{at?.body}</Sheet>
      {lag && lag.state !== "live" && lag.text ? <T size="cap" tone={lag.state === "stale" ? "amber" : "text2"}>{lag.text}</T> : null}
    </>
  );
}
function Checks({ h, p }: PartProps) {
  const { filling } = useRunCtx(), { view: v, rows, chip } = p, [open, setOpen] = useState(false), [sheet, setSheet] = useState(""), tally = checkTally(rows);
  const r = rows.find((x) => x.key === sheet), c = v.checks.find((x) => x.key === sheet);
  return (
    <>
      <SectionHead count={tally.text} countTone={tally.tone}>Safety checks</SectionHead>
      <ListCard>{rows.map((x) => <ListRow key={x.key} icon={x.icon} tone={x.state.tone} title={x.name} sub={x.sub} state={x.state} chevron={false} onPress={() => { setSheet(x.key); setOpen(true); }} testID={`check-${x.key}`} />)}
        {/* the stop orders' row comes with the book, after the others: its place is kept */}
        {filling && !rows.some((x) => x.key === "stops") && <RowWait />}</ListCard>
      <Sheet open={open && !!r} onClose={() => setOpen(false)} title={r?.name ?? ""}>
        {r?.state.word === "Switched off" && <T tone="amber">{NET_OFF}</T>}
        {r?.key === "books" ? v.recon ? <Reconcile state={v.recon} unread={v.unread} engineLive={chip.live} lost={p.lost} waiting={h.pending_commands.some((x) => x.kind === "accept_reconcile")} /> : <T>{NO_RECON}</T>
          : c && <>{c.text.map((x) => <T key={x.t} tone={x.muted ? "text2" : "text"}>{x.t}</T>)}{c.rows.length > 0 && <KvRows rows={c.rows} />}</>}
      </Sheet>
    </>
  );
}
function ThisRun({ loading, part, run, live, profile, failed, overview }: { loading: boolean; part: PartProps | null; run: Run; live: boolean; profile: RunFacts | null; failed: boolean; overview: boolean }) {
  const [sheet, setSheet] = useState<"decision" | "news" | "books" | null>(null), [tech, setTech] = useState(false), v = part?.p.view, close = () => setSheet(null);
  const t = useTheme(), hue = profile && t.profile(profile.kind);
  const news = !!v && (v.shadow.length > 0 || v.failing.length > 0);
  return (
    <>
      <SectionHead>This run</SectionHead>
      {loading ? <ListLoading rows={4} label="Loading this run" /> : <ListCard>
        {live && run.level && <ListRow icon="gauge" tone="blue" title={`Level: ${LEVELS[run.level].name}`} sub="Changed on the Rule page" to="/rule" />}
        {v?.decision && <ListRow icon="cal" tone="cyan" title={v.decision.head} sub={v.decision.line} onPress={() => setSheet("decision")} />}
        {news && <ListRow icon="eye" tone="violet" title="News check" onPress={() => setSheet("news")}
          sub={<><T size="cap" tone="text2">{v.failing[0] ? failingLine(v.failing[0]) : v.shadow[0] ? `${shadowLine(v.shadow[0])}${v.shadow.length > 1 ? ` · ${ruleName(v.shadow[0].rule)}` : ""}` : ""}</T><T size="cap" tone="text2" weight="600">{NEWS.tag}</T></>} />}
        {run.kind === "paper" && <ListRow icon="sliders" lead={hue && <IconChip icon="sliders" colors={{ c: hue.hue, l: hue.line, t: hue.tint }} tinted />} title={profile ? `Profile: ${profile.chip}` : "Profile"} sub={profile ? profileLine(profile) : failed ? "It could not be read" : "Loading"} to="/settings?s=runs" />}
        <ListRow icon="trend" tone="violet" title="Rule" sub="What it does and its record" to="/rule" />
        {part && <ListRow icon="list" title="Technical details" sub="Version, processes, AI cost, halts, log" expanded={tech} onPress={() => setTech(!tech)} testID="technical" />}
      </ListCard>}
      {v?.pending && !overview ? <T size="sm" tone="text2">{v.pending}</T> : null}
      {v?.decision && <Sheet open={sheet === "decision"} onClose={close} title={v.decision.head}><T>{v.decision.text}</T><KvRows rows={v.decision.rows} /></Sheet>}
      {news && <Sheet open={sheet === "news"} onClose={close} title={NEWS.title}>
        <Tag>{NEWS.tag}</Tag><T>{NEWS.text}</T>
        {v.failing.map((f) => <T key={f.rule} tone="amber">{failingText(f)}</T>)}
        {v.shadow.map((r) => (
          <View key={r.rule} style={{ gap: 2 }}>
            <T><T weight="600">{ruleName(r.rule)}</T>{r.session ? <T tone="text2">{` · ${day(r.session)}`}</T> : null}</T><T>{shadowLine(r)}</T>
            {r.reasons.map((x) => <T key={x.symbol} size="sm">{`• ${x.symbol} · ${x.verdict === "veto" ? "would veto" : "would halve"}: ${x.why}`}</T>)}
            {r.costUsd !== null && r.costUsd > 0 ? <T size="cap" tone="text2">{`AI cost ${usd(r.costUsd)}`}</T> : null}
          </View>))}
      </Sheet>}
      {tech && part && v && <Technical h={part.h} v={v} openBooks={() => setSheet("books")} />}
      {part && v && <Sheet open={sheet === "books"} onClose={close} title="Records and broker">
        {v.recon ? <Reconcile state={v.recon} unread={v.unread} engineLive={part.p.chip.live} lost={part.p.lost} waiting={part.h.pending_commands.some((x) => x.kind === "accept_reconcile")} /> : <T>{NO_RECON}</T>}</Sheet>}
    </>
  );
}

const Head = ({ children }: { children: string }) => <T weight="600" accessibilityRole="header">{children}</T>;
/** What is behind "Technical details": asked for only once it is opened. */
function Technical({ h, v, openBooks }: { h: Health; v: ReturnType<typeof safetyView>; openBooks: () => void }) {
  const t = useTheme(), { close } = useRunCtx(), ver = versionView(h), exps = experimentsFrom(engineDetail(h.heartbeat)), run = parseRunning(ver.running), ref = run?.sha ?? run?.label ?? null;
  const behind = useQuery({ queryKey: ["release-behind", ref], queryFn: () => releaseBehind(ref!), enabled: !!ref, staleTime: KEEP_MS, gcTime: KEEP_MS, retry: false });
  const llm = useQuery({ queryKey: ["llm_budget"], queryFn: api.llmBudget, ...poll(30_000) }), spend = useQuery({ queryKey: ["summary_spend"], queryFn: api.summarySpend, retry: false, ...poll(60_000) });
  const b = llm.data ? budgetView(llm.data, spend.data) : null, procs = h.heartbeat.filter((x) => x.process in PROC);
  const [all, setAll] = useState(false);
  return (
    <>
      <Card><Head>Engine version</Head><KvRows rows={[...ver.rows, ...ver.rules.map((r) => ({ k: `${ruleName(r.key)}${findExperiment(r.key, exps) ? " (experiment)" : ""}`, v: r.hash, num: true }))]} />
        {ver.unknown && <T size="sm" tone="down">{ver.unknown}</T>}
        {run && ref && <T size="sm">{`${behind.isPending ? "Asking GitHub how far main is ahead of the running release…" : behindText(run, behind.data)}${behind.data?.newest && behind.data.newest !== run.label ? ` Newest release: ${behind.data.newest}.` : ""}`}</T>}
        {behind.data?.behind ? <T size="cap" tone="text2">{WHY_BEHIND}</T> : null}
        {ver.mismatch && <T size="sm" tone="text2">{ver.mismatch}</T>}
        <T size="cap" tone="text2">{ver.foot}</T></Card>
      <Card><Head>Processes</Head>
        {procs.length ? procs.map((x) => { const p = procView(x, h.events); return (
          <View key={x.process} accessible accessibilityLabel={`${p.name}, ${p.ok ? "healthy" : "not healthy"}, ${p.state}, ${p.age}. ${p.what}`} style={{ gap: 2, paddingVertical: t.space[2] }}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}><View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: p.ok ? t.c.sea : p.stale ? t.c.stale : t.c.warnText }} /><T weight="600" style={{ flex: 1 }}>{p.name}</T><T size="sm">{`${p.state} · ${p.age}`}</T></View>
            <T size="cap" tone="text2">{p.what}</T>{p.detail ? <T size="cap" tone="text2">{p.detail}</T> : null}
          </View>); }) : <T tone="text2">No process has reported yet.</T>}</Card>
      <Card><View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}><Head>LLM budget</Head>{b && <Tag tone={b.cls === "allow" ? "green" : b.cls === "veto" ? "red" : "amber"}>{b.label}</Tag>}</View>
        {b ? <><T size="sm" tone={b.breach ? "down" : "text"}>{b.text}</T><KvRows rows={b.rows} /><T size="cap" tone="text2">{b.foot}</T></> : llm.isError ? <ErrorState compact what="The LLM budget" error={llm.error} retry={() => void llm.refetch()} /> : <Loading what="the LLM budget" variant="detail" />}</Card>
      <Card><Head>Recent halts</Head>
        {v.halts.length ? v.halts.map((x, i) => (
          <View key={i} style={{ gap: 2, paddingVertical: t.space[1] }}>
            <T size="sm">{x.at}</T><HaltChip h={x.x} cleared={x.cleared} resolved={x.resolved} />
            {(x.resolved || x.cleared) && <Tag tone="green">{x.cleared ? `cleared ${clock(x.cleared)}` : "resolved"}</Tag>}
            {x.why ? <T size="cap" tone="text2">{x.why}</T> : null}
          </View>)) : <T tone="text2">No halts recorded.</T>}</Card>
      <Card><Head>Operations log</Head>
        {h.events.length ? (all ? h.events : h.events.slice(0, 12)).map((e, i) => (
          <View key={i} style={{ gap: 2, paddingVertical: t.space[1] }}>
            <T size="cap" tone="text2">{`${dateEt(e.ts)} ${clock(e.ts)}`}</T><T size="sm">{eventText(e, undefined, { events: h.events, detail: engineDetail(h.heartbeat), told: close?.rec.told })}</T>
            {refusedPayloadText(e.type, e.payload) ? <Button kind="link" label="Check the records" onPress={openBooks} /> : null}
            {eventDetail(e.payload) ? <T size="cap" tone="text2" numberOfLines={2}>{eventDetail(e.payload)}</T> : null}
          </View>)) : <T tone="text2">Nothing logged yet.</T>}
        {!all && h.events.length > 12 && <Button small label={`Show all ${h.events.length}`} onPress={() => setAll(true)} />}</Card>
    </>
  );
}
