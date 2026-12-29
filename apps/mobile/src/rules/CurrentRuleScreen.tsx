// R1, the current rule's page (the web's pages/Rule.tsx): what kaibo follows, its evidence, what the owner can change (the
// level, with the web's own confirmation, one key per intent), what happens next, and what kaibo decides. There is no
// live-trading control anywhere.
import { openPage } from "@/openPage";
import { useQuery } from "@tanstack/react-query";
import { router } from "expo-router";
import { type ReactNode, useState } from "react";
import { View } from "react-native";
import { type BookLine, bookLine } from "@kaibot/shared/multiday";
import { heldBook, mtmCurve } from "@kaibot/shared/book";
import { NAME, REPO_DIR } from "@kaibot/shared/brand";
import { runEnd } from "@kaibot/shared/endline";
import { busyBeat } from "@kaibot/shared/safetychecks";
import { type Experiment, engineDetail, experimentsFrom, findExperiment, multiDayFrom, noneActive } from "@kaibot/shared/experiment";
import { experimentView } from "@kaibot/shared/experimentwords";
import { RETIRED_RULE, THEN_NEW } from "@kaibot/shared/retired";
import { levelPlan } from "@kaibot/shared/derive";
import { commandText } from "@kaibot/shared/explain";
import { dateWord } from "@kaibot/shared/fmt";
import { etAt, nextAction, saleAsked, sessionsFrom } from "@kaibot/shared/nextaction";
import { STALE, poll } from "@kaibot/shared/poll";
import { resultsRpc } from "@kaibot/shared/resultsRpc";
import { HOLDINGS_EFFECT, LEVEL_ORDER, LOCKED_ROWS, LOCKED_WHY, NOT_YET, backWord, decideWord, endLineNote, endsRule, holdingsEffect, levelCardLines, levelFrom, levelName, levelOptionLines, lostLine, nextOrders, OWN_EFFECT, type OwnLimits, ownLimits, pct1, SAYS_DAY, sendClock } from "@kaibot/shared/rule";
import { paperRecord } from "@kaibot/shared/paperrecord";
import { ideasTestedFrom, ideasTestedLine, ruleCard } from "@kaibot/shared/rulecard";
import { tenYearVerdict, whyItRuns } from "@kaibot/shared/ruleEvidence";
import { savedPath } from "@kaibot/shared/profiles/builder/paths";
import { type RunRuleProfile, useRunRule } from "@kaibot/shared/profiles/builder/useRunRule";
import { runFacts, useRunProfile } from "@kaibot/shared/profiles/runs";
import { OWN_RULE, REPLAY_TAG, type RuleFacts, VIEW_ICON, runWord, standardRule, tenYearRow } from "@kaibot/shared/rulesview";
import { serverNow } from "@kaibot/shared/serverclock";
import { engineChip, livePot } from "@kaibot/shared/shellstate";
import { bpPct, hasTracking, parseTracking, verdictText } from "@kaibot/shared/tracking";
import type { Level, Overview, Run } from "@kaibot/shared/types";
import { useLevelChange } from "@kaibot/shared/useLevelChange";
import { useRunCtx } from "../run";
import { useTheme } from "../theme";
import { Accordion } from "../ui/Accordion";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { CardChip, FactStrip, ListCard, ListLoading, ListRow, SectionHead } from "../ui/Cards";
import { Tag } from "../ui/Pill";
import { Press } from "../ui/Press";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { Bar } from "../ui/Skeleton";
import { ErrorState } from "../ui/States";
import { T } from "../ui/Text";
import { buzz } from "../ui/platform";
import { fetchNotices } from "@kaibot/shared/notices";
import { api } from "../webapi";
import { OtherRules } from "./OtherRules";
import { Btn, Alert, H2, HueIcon, Label, Note, useSaid } from "./parts";
import { RULES } from "./nav";

const PREREG_URL = `https://github.com/falconomad/${REPO_DIR}/blob/main/docs/prereg/trend_momentum.md`;
const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : null);
const ACTIVE = ["scheduled", "running", "paused"];
const useSeries = (run: Run) => useQuery({ queryKey: ["equity_series", run.id], queryFn: () => api.equitySeries(run.id), enabled: run.kind === "paper", staleTime: STALE.daily, retry: false });

export function CurrentRuleScreen() {
  const t = useTheme(), { run, overview, red, link, retryOverview } = useRunCtx(), now = serverNow();
  const detail = engineDetail(overview?.heartbeat), md = multiDayFrom(detail), line = bookLine(obj(detail)?.multi_day, run.id), exp = findExperiment("trend_momentum", experimentsFrom(detail));
  const health = useQuery<{ events?: Parameters<typeof nextAction>[0]["events"] }>({ queryKey: ["health"], queryFn: api.health, enabled: false });
  const calendar = useQuery<{ sessions?: string[] } | null>({ queryKey: ["market-notices"], queryFn: fetchNotices, enabled: false });
  const paper = run.kind === "paper";
  // whose rule this run follows: nothing is said of the standard one until that is known
  const rp = useRunProfile(run.id, paper), wait = paper && rp.isPending, unknown = paper && rp.isError && rp.data === undefined, known = !wait && !unknown;
  const own = rp.data?.profile?.kind === "custom" ? rp.data.profile : null, filterOff = runFacts(run, rp.data).filterOff, standard = known && !own;
  const next = nextOrders(now, sessionsFrom(etAt(now).day, calendar.data?.sessions, obj(detail)?.next_open), obj(detail)?.multi_day, standard);
  const runEnded = paper && !ACTIVE.includes(run.status), bookEnded = paper && (line?.ended === true || md?.bookEnded === true), ended = runEnded || bookEnded, retired = paper && noneActive(md);
  const chip = overview ? engineChip(overview, run, undefined, now, link) : null, halted = paper && !ended && (red?.length ?? 0) > 0 ? red![0] : null;
  const card = (rule: RuleFacts, tag: string) => <RuleCard rule={rule} word={runWord(run, bookEnded, retired)} retired={retired} over={ended} tag={paper ? tag : REPLAY_TAG} ended={bookEnded ? line : null} runEnded={runEnded ? run : null} level={levelPlan(run, overview?.segments).current ?? run.level ?? null} halted={halted} />;
  const end = runEnd(overview, run), limits = own ? ownLimits(own.current.settings) : undefined;
  return (
    <Screen tabs={false} back={{ label: "Rules", to: RULES }} onRefresh={retryOverview} testID="rule">
      {wait ? <ListLoading rows={5} label="Loading the rule" /> : unknown ? <ErrorState what="The rule of this run" error={rp.error} retry={() => { void rp.refetch(); }} />
        : own ? <OwnRule p={own}>{(r) => card(r, OWN_RULE.tag)}</OwnRule>
        : card(standardRule(next ? sendClock(next.send) : "15:50 ET", filterOff), exp ? experimentView(exp).text : "Experiment · paper only")}
      {known && <SectionHead>{own ? "Its record" : "Evidence"}</SectionHead>}
      {known && <Evidence run={run} overview={overview} exp={exp} own={own?.id ?? null} filterOff={filterOff} ended={ended} />}
      {standard && <Accordion title="Other rules tested" hint="good enough for real money?"><OtherRules /></Accordion>}
      {paper && !ended && !unknown && <Card><H2>What you can change</H2>{overview && known ? <LevelCard run={run} overview={overview} fall={line?.drawdownPct ?? null} endPct={(end?.source === "book" ? null : limits?.endPct) ?? end?.pct ?? null} own={limits} halted={halted} offline={chip ? !chip.live : false} lost={chip?.lost ? chip.text : null} nextOpen={obj(detail)?.next_open} />
        : <View accessible accessibilityRole="progressbar" accessibilityLabel="Loading the level"><Bar h={160} s="card" /></View>}</Card>}
      {paper && runEnded && <Card><H2>What you can change</H2><T tone="text2">This run has ended. Start a new paper run in Settings, under Runs and profiles.</T><Button kind="link" label="Settings" onPress={() => router.push("/settings" as never)} /></Card>}
      {paper && !ended && <Card><H2>What happens next</H2><NextBlock run={run} overview={overview} next={next} live={chip?.live ?? false} asleep={chip?.asleep ?? false} journal={chip?.journal === true} lost={chip?.lost === true} now={now} calendar={calendar.data?.sessions} events={health.data?.events} /></Card>}
      {standard && <Card>
        <H2>{`What ${NAME} decides, not you`}</H2>
        {LOCKED_ROWS.map((r) => <View key={r.label} accessible style={{ flexDirection: "row", gap: t.space[3], paddingVertical: t.space[2], borderBottomWidth: 1, borderBottomColor: t.c.line }}><HueIcon name="lock" size={16} color={t.c.text3} /><View style={{ flex: 1 }}><T>{r.label}</T><T tone="text2">{r.value}</T></View></View>)}
        <Note>{LOCKED_WHY}</Note>
      </Card>}
    </Screen>
  );
}

/** A Custom run's own rule, read from its saved settings. */
function OwnRule({ p, children }: { p: RunRuleProfile; children: (rule: RuleFacts) => ReactNode }) {
  const { rule, pending, error, retry } = useRunRule(p);
  return pending ? <ListLoading rows={5} label="Loading the rule" /> : rule ? children(rule) : <ErrorState what={`What ${p.name} does`} error={error} retry={retry} />;
}

function RuleCard({ rule, word, tag: label, ended, over, retired, runEnded, level, halted }: { rule: RuleFacts; word: string; tag: string; /** no rule of the run trades any more */ retired: boolean; ended: BookLine | null; /** the run, or its book, has ended (after a restart the engine says that without the line) */ over: boolean; runEnded: Run | null; level: Level | null; halted: string | null }) {
  const t = useTheme(), tag = ended ? `Ended: the pot fell ${pct1(ended.drawdownPct)} below its peak` : runEnded ? `This run has ended${runEnded.end_reason ? `: ${runEnded.end_reason}` : ""}` : over ? "Ended at its end line" : label;
  return <>
    <View style={{ borderRadius: 20, borderWidth: 1, borderColor: t.c.line, backgroundColor: t.c.surface, overflow: "hidden" }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[4], padding: t.space[4] }}><CardChip big icon={VIEW_ICON.trend} tone="violet" />
        <View style={{ flex: 1, minWidth: 0 }}><T size="cap" tone="text2">{word}</T><T size="lg" weight="600" accessibilityRole="header">{rule.name}</T><T size="cap" style={{ color: t.tone("violet").c }}>{tag}</T></View></View>
      <FactStrip facts={[{ label: "Holds", value: rule.holds }, { label: "Decides", value: rule.decides }, { label: "Level", value: level ? levelName(level) : "Not known" }]} />
    </View>
    {halted && <View accessibilityLiveRegion="assertive"><ListCard label="Level"><ListRow icon={VIEW_ICON.lock} tone="red" title="No level change until this is cleared" sub={`${halted}. Open Safety`} onPress={() => openPage("/safety" as never)} /></ListCard></View>}
    <SectionHead>What it does</SectionHead>
    <ListCard label="What it does">{rule.rows.map((r) => <ListRow key={r.title} icon={r.icon} tone={r.tone} title={r.title} label={`${r.title}: ${r.sub}`} sub={<T size="sm">{r.sub}</T>} />)}</ListCard>
    {retired ? <T tone="text2">{`${RETIRED_RULE} Safety has the line to add.${over ? ` ${THEN_NEW}` : ""}`}</T> : over && <T tone="text2">Start a new paper run in Settings, under Runs and profiles.</T>}
  </>;
}

function LevelCard({ run, overview, fall, endPct, own, halted, offline, lost, nextOpen }: { run: Run; overview: Overview; fall: number | null; endPct: number | null; /** the limits a Custom rule sets itself */ own?: OwnLimits; halted: string | null; offline: boolean; /** the chip's words when this page has lost sight of the engine */ lost: string | null; nextOpen: unknown }) {
  const t = useTheme(), [open, setOpen] = useState(false), [undo, setUndo] = useState(false);
  const { plan, current, via, cmd, pending, sent, step, scheduled, receipt, failed } = useLevelChange({ run, overview, offline, lost: lost !== null, onSent: () => { buzz("toggle"); setOpen(false); setUndo(false); } });
  const book = useQuery({ queryKey: ["book", run.id], queryFn: () => api.book(run.id), enabled: run.kind === "paper", staleTime: STALE.daily, ...poll(run.kind === "paper" ? 300_000 : false) }), series = useSeries(run);
  const raw = livePot(run, overview, book.data, series.data).pot, pot = Number.isFinite(raw) && raw > 0 ? raw : null, lines = levelCardLines(current, pot, endPct, own), end = endPct !== null && endPct < 100 ? endPct : null;
  useSaid(receipt ?? "");
  return (
    <>
      <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", gap: t.space[3] }}>
        <View accessible style={{ flexDirection: "row", alignItems: "baseline", gap: t.space[2] }}><Label>Level</Label><T weight="700">{levelName(current)}</T></View>
        <Button primary label="Change level" disabled={!!halted || cmd.isPending || via.kind === "locked" || via.kind === "settings"} onPress={() => { cmd.reset(); setOpen(true); }} />
      </View>
      {via.kind === "settings" && <View><Note>This run has a safety net off. Change its level in its settings.</Note><Button kind="link" label="its settings" accessibilityLabel="Open its settings" onPress={() => router.push(`/profiles/custom/${via.id}` as never)} /></View>}
      {via.kind === "locked" && <Note>{`${NAME} default keeps Balanced. To choose the level, start a Guided run.`}</Note>}
      {halted && <Note>Change level waits until the problem above is cleared.</Note>}
      {receipt ? <T size="sm" tone={step === "not_applied" ? "amber" : "text"}>{receipt}</T> : scheduled ? <T size="sm">{`${scheduled}.`}</T> : null}
      {plan.next && (step ? step === "applied" : !!scheduled) && <Button kind="link" label="Undo" onPress={() => setUndo(true)} />}
      {failed && !open && !undo && <Alert>{failed}</Alert>}
      <T>{lines.invested}</T><T tone="text2">{lines.caps}</T>
      <T>{`${lines.end}${fall !== null && end !== null ? ` Now: ${pct1(fall)} below.` : ""}`}</T>
      {fall !== null && end !== null && (
        <View accessible accessibilityRole="progressbar" accessibilityLabel="Below the peak" accessibilityValue={{ text: `${pct1(fall)} of ${pct1(end)}` }} style={{ flexDirection: "row", alignItems: "center", gap: t.space[3] }}>
          <View style={{ flex: 1, height: 6, borderRadius: 3, backgroundColor: t.c.surface2, overflow: "hidden" }}><View style={{ height: 6, width: `${Math.min(1, Math.max(0, fall / end)) * 100}%`, backgroundColor: t.c.text }} /></View><T size="cap" tone="text2">{`${pct1(fall)} of ${pct1(end)}`}</T>
        </View>
      )}
      {offline && !step && <Note>{lost ? lostLine(lost) : `${NAME} is not running now; a change is picked up when it is back.`}</Note>}
      {pending && !sent && <T size="cap" tone="text2">{`Waiting for the engine: ${commandText("set_level")}`}</T>}
      <LevelSheet open={open} onClose={() => setOpen(false)} current={plan.next?.level ?? current} scheduled={!!plan.next} pot={pot} fall={fall} own={own} from={levelFrom(serverNow(), nextOpen)} sending={cmd.isPending} error={failed} onConfirm={(lv) => { if (!cmd.isPending) cmd.mutate(lv); }} />
      {plan.next && <Sheet open={undo} onClose={() => setUndo(false)} title="Undo the level change" busy={cmd.isPending}>
        <T>{`Keep ${levelName(current)} after all? The change to ${levelName(plan.next.level)} is not made.`}</T>
        {failed && <Alert>{failed}</Alert>}
        <Button full label="No, keep the change" onPress={() => setUndo(false)} /><Button full primary label={`Yes, keep ${levelName(current)}`} disabled={cmd.isPending} onPress={() => { if (!cmd.isPending) cmd.mutate(current); }} />
      </Sheet>}
    </>
  );
}

/** R2: three levels, the current one marked. The button stays off until another level is chosen and names the change and its
 *  date; choosing sends nothing. */
export function LevelSheet({ open, onClose, current, scheduled = false, pot, fall, own, from, sending, error, onConfirm }: { open: boolean; onClose: () => void; current: Level; /** `current` is not in force yet: it starts with the next session */ scheduled?: boolean; pot: number | null; fall: number | null; own?: OwnLimits; from: string; sending: boolean; error: string | null; onConfirm: (l: Level) => void }) {
  const t = useTheme(), [choice, setChoice] = useState<Level>(current), key = `${open}${current}`, [was, setWas] = useState(key);
  if (key !== was) { setWas(key); if (open) setChoice(current); }
  const changed = choice !== current, note = changed ? endLineNote(fall, choice, own) : null, ends = changed && endsRule(fall, choice, own), when = dateWord(from);
  return (
    <Sheet open={open} onClose={onClose} title={`How much room should ${NAME} have?`} busy={sending} footer={<>
      <Button full kind={ends ? "destructive" : "primary"} disabled={!changed || sending} label={!changed ? "Choose another level" : ends ? `End the rule: change to ${levelName(choice)}` : `Change to ${levelName(choice)} from ${when}`} onPress={() => onConfirm(choice)} />
      <Button full label={`Keep ${levelName(current)}`} disabled={sending} onPress={onClose} /></>}>
      <T tone="text2">{`Applies from the next session, ${when}.`}</T>
      <View accessibilityRole="radiogroup" accessibilityLabel="Level" style={{ gap: t.space[3] }}>
        {LEVEL_ORDER.map((lv) => {
          const [a, b] = levelOptionLines(lv, pot, own), on = choice === lv;
          return (
            <Press key={lv} scale={0.98} accessibilityRole="radio" accessibilityState={{ selected: on, checked: on }} accessibilityLabel={`${levelName(lv)}${lv === current ? scheduled ? ", Scheduled" : ", Current" : ""}. ${a} ${b}`} onPress={() => { if (!on) buzz("tick"); setChoice(lv); }}
              style={{ flexDirection: "row", gap: t.space[3], minHeight: t.size.row, padding: t.space[3], borderWidth: on ? 2 : 1, margin: on ? 0 : 1, borderColor: on ? t.c.text : t.c.line, borderRadius: t.radius.row }}>
              <View style={{ width: 20, height: 20, borderRadius: 10, borderWidth: 2, borderColor: on ? t.c.text : t.c.control, alignItems: "center", justifyContent: "center", marginTop: 2 }}>{on && <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: t.c.text }} />}</View>
              <View style={{ flex: 1, gap: 2 }}><View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}><T weight="600">{levelName(lv)}</T>{lv === current && <Tag tone="blue">{scheduled ? "Scheduled" : "Current"}</Tag>}</View><Note>{a}</Note><Note>{b}</Note></View>
            </Press>
          );
        })}
      </View>
      <View style={{ borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.row, paddingHorizontal: t.space[4], paddingVertical: t.space[3], gap: t.space[1] }}><T size="sm" weight="600">What happens to your stocks</T><T size="sm">{own ? OWN_EFFECT : changed ? holdingsEffect(current, choice) : HOLDINGS_EFFECT}</T></View>
      {note && (ends ? <Alert>{note}</Alert> : <Note>{note}</Note>)}
      {error && <Alert>{error}</Alert>}
    </Sheet>
  );
}

function NextBlock({ run, overview, next: due, live, asleep, journal, lost, now, calendar, events }: { events?: Parameters<typeof nextAction>[0]["events"]; run: Run; overview: Overview | undefined; next: { decide: string; send: string } | null; live: boolean; asleep: boolean; journal: boolean; lost: boolean; now: number; calendar?: string[] }) {
  const t = useTheme();
  const book = useQuery({ queryKey: ["book", run.id], queryFn: () => api.book(run.id), enabled: run.kind === "paper", staleTime: STALE.daily });
  if (!overview) return <Bar w="60%" h={16} />;
  const holds = heldBook(book.data, overview.ledger)?.positions.map((p) => p.symbol);
  const next = saleAsked(overview.pending_commands) ? null : due; // R23-APP-1: everything is to be sold first
  const beat = overview.heartbeat.find((h) => h.process === "engine"), sentence = nextAction({ run, detail: beat?.detail, engine: { live, asleep, journal, lost }, pending: overview.pending_commands, now, calendar, events, holds });
  const extra = sentence && !(next && SAYS_DAY.test(sentence)) ? sentence.replace(/^Next: /, "") : null;
  if (!next) return <T tone="text2">{extra ? `${extra.charAt(0).toUpperCase()}${extra.slice(1)}.` : `The next decision day is ${NOT_YET}.`}</T>;
  const row = (when: string, what: string) => <View accessible style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between", columnGap: t.space[4] }}><T>{when}</T><T tone="text2">{what}</T></View>;
  return <>
    {!live && !asleep && !lost && <T>{backWord(next, now, (beat?.detail as { multi_day?: unknown } | null)?.multi_day)}</T>}
    {row(`${dateWord(next.decide)} after the close`, decideWord(next, now, (beat?.detail as { multi_day?: unknown } | null)?.multi_day))}{row(`${dateWord(next.send)} ${sendClock(next.send)}`, "any orders go out")}
    {extra && <Note>{`${extra.charAt(0).toUpperCase()}${extra.slice(1)}.`}</Note>}
  </>;
}

function Evidence({ run, overview, exp, own, filterOff, ended }: { run: Run; overview: Overview | undefined; exp: Experiment | null; /** a Custom rule's number: the tests below are not of it */ own: number | null; filterOff: boolean; /** the run, or the rule at its own end line: as the card above says */ ended: boolean }) {
  const paper = run.kind === "paper", series = useSeries(run), pts = paper && series.data && overview ? mtmCurve(run.amount_usd, series.data, overview.daily) : [], last = pts.at(-1);
  const ideas = useQuery({ queryKey: ["rule-card"], queryFn: async () => ideasTestedFrom(await ruleCard()), staleTime: 10 * 60_000, retry: false, enabled: own === null });
  const on = paper && ACTIVE.includes(run.status), tq = useQuery({ queryKey: ["tracking", run.id], queryFn: () => resultsRpc.tracking(run.id), enabled: on, staleTime: STALE.daily, retry: false });
  const tr = on ? parseTracking(tq.data) : null;
  const [open, setOpen] = useState<"test" | "why" | null>(null), test = tenYearRow(exp, filterOff, busyBeat(engineDetail(overview?.heartbeat) as Record<string, unknown> | null)), tested = ideasTestedLine(ideas.data ?? null);
  const record = !paper ? "A replay on past data: no paper record." : series.isError ? `The record couldn't load. ${NAME} keeps trading.` : !last ? (series.isPending ? "Loading…" : "No closed session yet.") : paperRecord(pts, run.amount_usd);
  const onPaper = <ListRow icon={VIEW_ICON.cal} tone="blue" title={paper && !ended ? "On paper so far" : "On paper"} sub={record} to={last ? "/results" : undefined} end={paper && series.isError ? <Btn label="Try again" onPress={() => { void series.refetch(); }} /> : undefined} />;
  if (own !== null) return <>
    <ListCard label="Its record">{onPaper}<ListRow icon={VIEW_ICON.doc} tone="violet" title={OWN_RULE.page} sub={OWN_RULE.pageSub} to={savedPath(own)} /></ListCard>
    <Note>{OWN_RULE.note(ended)}</Note>
  </>;
  return <>
    <ListCard label="Evidence">
      <ListRow icon={VIEW_ICON[test.icon]} tone={test.tone} title={test.title} sub={test.sub} onPress={() => setOpen("test")} />
      <ListRow icon={VIEW_ICON.flask} tone="violet" title={OWN_RULE.why(ended)} sub="To check that live trading matches the test" onPress={() => setOpen("why")} />
      {hasTracking(tr) && <ListRow icon={VIEW_ICON.trend} tone="cyan" title="Against the test" sub={`${verdictText(tr)} ${tr.reason}${tr.meanAbsBp === null ? "" : ` Average gap ${bpPct(tr.meanAbsBp)} a day (allowed: ${bpPct(tr.toleranceBp)}).`}`} />}
      {onPaper}
      <ListRow icon={VIEW_ICON.target} tone="amber" title="Ideas tested" sub={`${tested[0].toUpperCase()}${tested.slice(1)}. Every test raises the pass mark.`} />
      <ListRow icon={VIEW_ICON.doc} tone="blue" title="The written test plan" sub="Set before the first test" href={PREREG_URL} />
      <ListRow icon={VIEW_ICON.info} tone="grey" title={`How ${NAME} decides`} sub="Step by step" to="/how" />
    </ListCard>
    <Sheet open={open === "test"} onClose={() => setOpen(null)} title="Ten-year test"><T>{tenYearVerdict(exp)}</T></Sheet>
    <Sheet open={open === "why"} onClose={() => setOpen(null)} title={OWN_RULE.why(ended)}><T>{whyItRuns(exp)}</T></Sheet>
  </>;
}
