// Safety (the web's pages/Safety.tsx): one status sentence, the two controls, the checks, today, the technical details.
// Every sentence, check and figure comes from the web's lib/safetyview.ts; the controls from lib/useControls.ts. The
// controls are drawn as soon as the run is known, also while the engine's health loads or failed: stopping never waits.
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "expo-router";
import { type ReactNode, useState } from "react";
import { View } from "react-native";
import { readDeadmanState } from "@kaibot/shared/deadman";
import { shadowLine } from "@kaibot/shared/engineevents";
import { engineDetail, experimentsFrom, findExperiment } from "@kaibot/shared/experiment";
import { engineWords } from "@kaibot/shared/enginewords";
import { ruleName } from "@kaibot/shared/explain";
import { clock, dateEt, day, timeBoth } from "@kaibot/shared/fmt";
import { ILL } from "@kaibot/shared/profiles/ill";
import { runFacts, useRunProfile } from "@kaibot/shared/profiles/runs";
import { poll } from "@kaibot/shared/poll";
import { KEEP_MS, WHY_BEHIND, behindText, parseRunning, releaseBehind } from "@kaibot/shared/release";
import { LINE_TONE, NEWS, NO_RECON, PROC, budgetView, eventDetail, eventText, failingLine, failingText, procView, profileLine, safetyView, usd, versionView } from "@kaibot/shared/safetyview";
import { refusedPayloadText } from "@kaibot/shared/healthwords";
import { noDecisionFacts } from "@kaibot/shared/statusrows";
import { safetyLine } from "@kaibot/shared/safetyline";
import { engineChip } from "@kaibot/shared/shellstate";
import { UNKNOWN_STOPS, holdingsLine } from "@kaibot/shared/stopfacts";
import { NAME } from "@kaibot/shared/brand";
import { tradingLine, tradingState } from "@kaibot/shared/tradingstate";
import { lagFreshness } from "@kaibot/shared/ownernotes";
import type { Health, Overview, Run } from "@kaibot/shared/types";
import { useRunCtx } from "../run";
import { useTheme } from "../theme";
import { api } from "../webapi";
import { RunBadges } from "../profiles/RunBadges";
import { Accordion } from "../ui/Accordion";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { ErrorBoundary } from "../ui/ErrorBoundary";
import { FactRow } from "../ui/FactRow";
import { KV } from "../ui/KV";
import { Tag } from "../ui/Pill";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { ErrorState, Loading } from "../ui/States";
import { StatusRow } from "../ui/StatusRow";
import { T } from "../ui/Text";
import { SectionHead } from "../ui/Cards";
import { IconChip, Picture, TileCard, TonePanel } from "../ui/Tile";
import { CheckTile } from "./CheckTile";
import { Controls } from "./Controls";
import { HaltChip } from "./HaltSheet";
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
/** One of today's tiles with its sheet. */
function SheetTile({ title, sub, icon, tone, children, sheet }: { title: string; sub: ReactNode; icon: string; tone: "cyan" | "violet"; children: ReactNode; sheet?: string }) {
  const [open, setOpen] = useState(false);
  return <><TileCard title={title} sub={sub} tone={tone} lead={<IconChip icon={icon} tone={tone} />} onPress={() => setOpen(true)} /><Sheet open={open} onClose={() => setOpen(false)} title={sheet ?? title}>{children}</Sheet></>;
}

/** What the page is asked for before the overview has answered, or when it did not: the controls work without it. */
const blank = (run: Run): Overview => ({ run, daily: [], heartbeat: [], pending_commands: [], ledger: null, today: null });

export function SafetyScreen() {
  const { run, overview, risk, red, stops = UNKNOWN_STOPS, overviewError, retryOverview } = useRunCtx(), t = useTheme();
  const q = useQuery({ queryKey: ["health"], queryFn: api.health, ...poll(15_000) });
  // W6-3 / B6-1: the last-resort stop's readiness from migration 0093 (null until it is applied)
  const dm = useQuery({ queryKey: ["deadman_state"], queryFn: () => api.deadmanState().then(readDeadmanState), retry: false, ...poll(60_000) });
  const live = run.kind === "paper" && ["scheduled", "running", "paused"].includes(run.status), refresh = () => Promise.all([q.refetch(), dm.refetch(), retryOverview?.()]);
  const part = { dm: dm.data, ctx: { run, overview, risk, red, stops } };
  // Three parts, each on its own feet, in places that never change: an answer that lands, fails or breaks a part leaves the
  // controls where they are, with the command they are sending, its question and its error.
  return (
    <Screen anchor="engine" title="Safety" onRefresh={refresh} testID="safety" fallback={(retry) => <StandIn run={run} retry={retry} />}>
      <RunBadges run={run} />
      <View style={{ gap: t.space[4] }}><ErrorBoundary name="Safety status">{q.data ? <Status h={q.data} {...part} /> : null}</ErrorBoundary></View>
      <View style={{ gap: t.space[4] }}>
        {live && <ErrorBoundary name="Safety controls" fallback={(retry) => <StandIn run={run} retry={retry} />}>
          <Controls run={run} overview={overview ?? blank(run)} />
          {!overview && (overviewError ? <ErrorState compact what="The run's figures" error={overviewError} retry={retryOverview} /> : <T size="sm" tone="text2">{"Loading the run's figures. Both controls work already."}</T>)}
          {!overview && overviewError ? <T size="sm" tone="text2">{UNKNOWN_HOLDINGS}</T> : null}
        </ErrorBoundary>}
      </View>
      <View style={{ gap: t.space[4] }}><ErrorBoundary name="Safety checks">
        {q.data ? <Rest h={q.data} {...part} /> : q.isPending ? <Loading what="the safety checks" variant="list" /> : <ErrorState what="The engine's health" error={q.error} retry={() => void q.refetch()} />}
      </ErrorBoundary></View>
    </Screen>
  );
}
export const UNKNOWN_HOLDINGS = `What the run holds, and what is already waiting for the engine, is not known right now. Pause buying and Sell everything still work: ${NAME} sells everything it holds.`;

interface PartProps { h: Health; dm: Parameters<typeof safetyView>[0]["dm"]; ctx: Pick<ReturnType<typeof useRunCtx>, "run" | "overview" | "risk" | "red"> & { stops: typeof UNKNOWN_STOPS } }
const chipOf = ({ h, ctx: { run, overview } }: PartProps) => engineChip({ ...(overview ?? {}), heartbeat: h.heartbeat } as never, run, h.events);
const viewOf = (p: PartProps) => safetyView({ h: p.h, dm: p.dm, run: p.ctx.run, stops: p.ctx.stops, chip: chipOf(p) as never });

/** Above the controls: whether it is running and safe, and what is wrong. */
function Status(p: PartProps) {
  const t = useTheme(), { h } = p, { run, overview, risk, red, stops } = p.ctx, chip = chipOf(p), v = viewOf(p);
  const ts = run.kind === "paper" ? tradingState(run, { pending_commands: [], halts_today: [], ...(overview ?? {}), heartbeat: h.heartbeat }, h.events) : null;
  const line = safetyLine({ run, chip, red: red?.length ? red : risk?.severity === "breach" ? risk.items : [], warn: risk?.severity === "warn" ? risk.items : [] });
  const [row, setRow] = useState(false);
  const calm = line.tone === "ok" || line.tone === "calm", breach = risk?.severity === "breach" || !!risk?.red?.length, lag = lagFreshness(v.engine?.detail);
  return (
    <>
      <TonePanel tone={LINE_TONE[line.tone]} alert={line.tone === "red"} start={<IconChip icon={calm ? "safety" : "warn"} size="l" tick={line.tone === "ok"} tone={LINE_TONE[line.tone]} />}>
        <T><T weight="600">{line.state}</T>{` ${line.next}`}</T>
        <T size="sm" tone="text2">{`${chip.text}${v.beatTs ? chip.fresh?.text ? ` · ${chip.fresh.text}` : "" : " · has not checked in yet"}`}</T>
      </TonePanel>
      {ts && (
        <View accessible accessibilityLabel={`Trading: ${tradingLine(ts)}`} accessibilityRole={ts.tone === "red" ? "alert" : undefined}>
          <T size="sm" tone={ts.tone === "red" ? "down" : "text"}><T size="sm" style={{ color: ts.tone === "red" ? t.c.fail : ts.tone === "warn" ? t.c.warn : ts.tone === "ok" ? t.c.live : t.c.text3 }}>{"\u25CF "}</T><T size="sm" weight="600" tone={ts.tone === "red" ? "down" : "text"}>{ts.label}</T>{` — ${engineWords(ts.reason)}`}</T>
        </View>
      )}
      {ts?.halt && <HaltChip h={ts.halt} label="Why it halted" />}
      {ts?.detail ? <T size="sm" tone="text2">{ts.detail}</T> : null}
      {!chip.live && chip.host ? <T size="sm" tone="text2">{`Last seen on ${chip.host}${v.beatTs ? `, ${timeBoth(v.beatTs)}` : ""}`}</T> : null}
      {lag && lag.state !== "live" && lag.text ? <T size="cap" tone={lag.state === "stale" ? "amber" : "text2"}>{lag.text}</T> : null}
      {/* the red halt bar above the page already says a red one, as on the web's phone layout */}
      {risk && risk.severity !== "ok" && !(risk.items.length > 0 && risk.items.every((x) => risk.red?.includes(x))) && (
        <>
          <StatusRow tone={breach ? "breach" : "warn"} onPress={() => setRow(true)} sub={risk.items.length > 1 ? `${risk.items.length - 1} more` : undefined}>{risk.items[0]}</StatusRow>
          <Sheet open={row} onClose={() => setRow(false)} title={breach ? "Limit or safety halt in force" : "Heads up"}>
            {risk.items.map((x) => <T key={x}>{`• ${x}`}</T>)}
            <T tone="text2">{`${NAME} applies its limits by itself. ${holdingsLine(stops)}`}</T>
          </Sheet>
        </>
      )}
      {chip.journal && <FactRow f={{ key: "journal", tone: "breach", title: "Stopped: its journal is damaged", text: `${NAME} stopped because its journal is damaged · needs you at the Mac`, body: [{ journal: stops }] }} />}
      {noDecisionFacts(v.md, chip.live ? null : h.events, stops).map((f) => <FactRow key={f.key} f={f} />)}
    </>
  );
}
/** Below the controls: the checks, today, and the technical details. */
function Rest(p: PartProps) {
  const t = useTheme(), router = useRouter(), { h } = p, { run } = p.ctx, chip = chipOf(p), v = viewOf(p);
  const profile = runFacts(run, useRunProfile(run.id, run.kind === "paper").data), hue = t.profile(profile.kind);
  const [sheet, setSheet] = useState<string | null>(null);
  return (
    <>
      <SectionHead>Safety checks</SectionHead>
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[3] }}>
        {v.checks.map((c, i) => (
          <CheckTile key={c.key} testID={`check-${c.key}`} state={c.state} name={c.name} line={c.line} word={c.word} open={sheet === c.key} setOpen={(o) => setSheet(o ? c.key : null)} wide={i === v.checks.length - 1 && v.checks.length % 2 === 1}>
            {c.key === "books" && v.recon ? <Reconcile state={v.recon} engineLive={chip.live} waiting={h.pending_commands.some((x) => x.kind === "accept_reconcile")} />
              : <>{c.text.map((p) => <T key={p.t} tone={p.muted ? "text2" : "text"}>{p.t}</T>)}{c.rows.length > 0 && <KvRows rows={c.rows} />}</>}
          </CheckTile>
        ))}
      </View>
      {!v.recon && <Sheet open={sheet === "books"} onClose={() => setSheet(null)} title="Records and broker"><T>{NO_RECON}</T></Sheet>}

      <SectionHead>Today</SectionHead>
      {v.decision && <SheetTile title="Weekly decision" sub={v.decision.line} icon="cal" tone="cyan"><T>{v.decision.text}</T><KvRows rows={v.decision.rows} /></SheetTile>}
      {(v.shadow.length > 0 || v.failing.length > 0) && (
        <SheetTile title="News check" sheet={NEWS.title} icon="eye" tone="violet" sub={<><T size="sm" tone="text2">{v.failing[0] ? failingLine(v.failing[0]) : v.shadow[0] ? `${shadowLine(v.shadow[0])}${v.shadow.length > 1 ? ` · ${ruleName(v.shadow[0].rule)}` : ""}` : ""}</T><T size="cap" tone="text2" weight="600">{NEWS.tag}</T></>}>
          <Tag>{NEWS.tag}</Tag><T>{NEWS.text}</T>
          {v.failing.map((f) => <T key={f.rule} tone="amber">{failingText(f)}</T>)}
          {v.shadow.map((r) => (
            <View key={r.rule} style={{ gap: 2 }}>
              <T><T weight="600">{ruleName(r.rule)}</T>{r.session ? <T tone="text2">{` · ${day(r.session)}`}</T> : null}</T><T>{shadowLine(r)}</T>
              {r.reasons.map((x) => <T key={x.symbol} size="sm">{`• ${x.symbol} · ${x.verdict === "veto" ? "would veto" : "would halve"}: ${x.why}`}</T>)}
              {r.costUsd !== null && r.costUsd > 0 ? <T size="cap" tone="text2">{`AI cost ${usd(r.costUsd)}`}</T> : null}
            </View>))}
        </SheetTile>
      )}
      <TileCard role="link" title="Rule" sub="The ten-year test and the pass mark for real money" tone="blue" lead={<IconChip icon="trend" />} onPress={() => router.push("/rule")} />
      {run.kind === "paper" && <TileCard role="link" title={`Profile: ${profile.chip}`} sub={profileLine(profile)} colors={[hue.fill, hue.tint]} line={hue.line} ink={hue.hue} lead={<Picture shapes={ILL[profile.kind]} hue={hue.hue} />} onPress={() => router.push("/settings?s=runs")} />}
      {v.pending && <T size="sm" tone="text2">{v.pending}</T>}

      <Accordion title="Technical details" hint="version, processes, AI cost, halts, log">
        <Technical h={h} v={v} openBooks={() => setSheet("books")} />
      </Accordion>
    </>
  );
}

const Head = ({ children }: { children: string }) => <T weight="600" accessibilityRole="header">{children}</T>;
/** What is behind "Technical details": asked for only once it is opened. */
function Technical({ h, v, openBooks }: { h: Health; v: ReturnType<typeof safetyView>; openBooks: () => void }) {
  const t = useTheme(), ver = versionView(h), exps = experimentsFrom(engineDetail(h.heartbeat)), run = parseRunning(ver.running), ref = run?.sha ?? run?.label ?? null;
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
        {procs.length ? procs.map((x) => { const p = procView(x); return (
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
            <T size="cap" tone="text2">{`${dateEt(e.ts)} ${clock(e.ts)}`}</T><T size="sm">{eventText(e)}</T>
            {refusedPayloadText(e.type, e.payload) ? <Button kind="link" label="Check the records" onPress={openBooks} /> : null}
            {eventDetail(e.payload) ? <T size="cap" tone="text2" numberOfLines={2}>{eventDetail(e.payload)}</T> : null}
          </View>)) : <T tone="text2">Nothing logged yet.</T>}
        {!all && h.events.length > 12 && <Button small label={`Show all ${h.events.length}`} onPress={() => setAll(true)} />}</Card>
    </>
  );
}
