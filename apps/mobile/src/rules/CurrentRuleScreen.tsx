// R1, the current rule's page (the web's pages/Rule.tsx): what kaibo follows, its evidence, what the owner can change (the
// level, with the web's own confirmation, one key per intent), what happens next, and what kaibo decides. There is no
// live-trading control anywhere.
import { skipToken, useQuery } from "@tanstack/react-query";
import { router } from "expo-router";
import { useState } from "react";
import { View } from "react-native";
import { type BookLine, bookLine } from "@kaibot/shared/multiday";
import { mtmCurve } from "@kaibot/shared/book";
import { NAME, REPO_DIR } from "@kaibot/shared/brand";
import { runEnd } from "@kaibot/shared/endline";
import { type Experiment, engineDetail, experimentView, experimentsFrom, findExperiment, multiDayFrom } from "@kaibot/shared/experiment";
import { levelPlan } from "@kaibot/shared/derive";
import { commandText } from "@kaibot/shared/explain";
import { dateWord, pct } from "@kaibot/shared/fmt";
import { etAt, nextAction, sessionsFrom } from "@kaibot/shared/nextaction";
import { STALE, poll } from "@kaibot/shared/poll";
import { resultsRpc } from "@kaibot/shared/resultsRpc";
import { HOLDINGS_EFFECT, LEVEL_ORDER, LOCKED_ROWS, LOCKED_WHY, NOT_YET, endLineNote, endsRule, holdingsEffect, levelCardLines, levelFrom, levelName, levelOptionLines, nextWeekly, pct1, sendClock } from "@kaibot/shared/rule";
import { ideasTestedFrom, ideasTestedLine, ruleCard } from "@kaibot/shared/rulecard";
import { tenYearVerdict, whyItRuns } from "@kaibot/shared/ruleEvidence";
import { CURRENT_FACTS, VIEW_ICON, currentRuleRows, tenYearRow } from "@kaibot/shared/rulesview";
import { serverNow } from "@kaibot/shared/serverclock";
import { engineChip, livePot } from "@kaibot/shared/shellstate";
import { bpPct, hasTracking, parseTracking, verdictText } from "@kaibot/shared/tracking";
import type { Level, Overview, Run } from "@kaibot/shared/types";
import { levelErrWords, useLevelChange } from "@kaibot/shared/useLevelChange";
import { useRunCtx } from "../run";
import { useTheme } from "../theme";
import { Accordion } from "../ui/Accordion";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { CardChip, FactStrip, ListCard, ListRow, SectionHead } from "../ui/Cards";
import { Tag } from "../ui/Pill";
import { Press } from "../ui/Press";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { Bar } from "../ui/Skeleton";
import { T } from "../ui/Text";
import { buzz } from "../ui/platform";
import { api } from "../webapi";
import { OtherRules } from "./OtherRules";
import { Btn, Alert, H2, HueIcon, Label, Note, useSaid } from "./parts";
import { RULES } from "./nav";
import { said } from "@kaibot/shared/writes";

const PREREG_URL = `https://github.com/falconomad/${REPO_DIR}/blob/main/docs/prereg/trend_momentum.md`;
const obj = (v: unknown): Record<string, unknown> | null => (v && typeof v === "object" && !Array.isArray(v) ? v as Record<string, unknown> : null);
const ACTIVE = ["scheduled", "running", "paused"];
const useSeries = (run: Run) => useQuery({ queryKey: ["equity_series", run.id], queryFn: () => api.equitySeries(run.id), enabled: run.kind === "paper", staleTime: STALE.daily, retry: false });

export function CurrentRuleScreen() {
  const t = useTheme(), { run, overview, red, link, retryOverview } = useRunCtx(), now = serverNow();
  const detail = engineDetail(overview?.heartbeat), md = multiDayFrom(detail), line = bookLine(obj(detail)?.multi_day, run.id), exp = findExperiment("trend_momentum", experimentsFrom(detail));
  const calendar = useQuery<{ sessions?: string[] } | null>({ queryKey: ["market-notices"], queryFn: skipToken });
  const weekly = nextWeekly(now, sessionsFrom(etAt(now).day, calendar.data?.sessions, obj(detail)?.next_open));
  const paper = run.kind === "paper", runEnded = paper && !ACTIVE.includes(run.status), bookEnded = paper && (line?.ended === true || md?.bookEnded === true), ended = runEnded || bookEnded;
  const chip = overview ? engineChip(overview, run, undefined, now, link) : null, halted = paper && !ended && (red?.length ?? 0) > 0 ? red![0] : null;
  return (
    <Screen tabs={false} back={{ label: "Rules", to: RULES }} onRefresh={retryOverview} testID="rule">
      <RuleCard exp={exp} sendDay={weekly?.send ?? null} ended={bookEnded ? line : null} runEnded={runEnded ? run : null} level={levelPlan(run, overview?.segments).current ?? run.level ?? null} halted={halted} />
      <SectionHead>Evidence</SectionHead>
      <Evidence run={run} overview={overview} exp={exp} />
      <Accordion title="Other rules tested" hint="good enough for real money?"><OtherRules /></Accordion>
      {paper && !ended && <Card><H2>What you can change</H2>{overview ? <LevelCard run={run} overview={overview} fall={line?.drawdownPct ?? null} endPct={runEnd(overview, run)?.pct ?? null} halted={halted} offline={chip ? !chip.live : false} nextOpen={obj(detail)?.next_open} />
        : <View accessible accessibilityRole="progressbar" accessibilityLabel="Loading the level"><Bar h={160} s="card" /></View>}</Card>}
      {paper && runEnded && <Card><H2>What you can change</H2><T tone="text2">This run has ended. Start a new paper run in Settings, under Runs and profiles.</T><Button kind="link" label="Settings" onPress={() => router.push("/settings" as never)} /></Card>}
      {paper && !ended && <Card><H2>What happens next</H2><NextBlock run={run} overview={overview} weekly={weekly} live={chip?.live ?? false} asleep={chip?.asleep ?? false} journal={chip?.journal === true} now={now} calendar={calendar.data?.sessions} /></Card>}
      <Card>
        <H2>{`What ${NAME} decides, not you`}</H2>
        {LOCKED_ROWS.map((r) => <View key={r.label} accessible style={{ flexDirection: "row", gap: t.space[3], paddingVertical: t.space[2], borderBottomWidth: 1, borderBottomColor: t.c.line }}><HueIcon name="lock" size={16} color={t.c.text3} /><View style={{ flex: 1 }}><T>{r.label}</T><T tone="text2">{r.value}</T></View></View>)}
        <Note>{LOCKED_WHY}</Note>
      </Card>
    </Screen>
  );
}

function RuleCard({ exp, sendDay, ended, runEnded, level, halted }: { exp: Experiment | null; sendDay: string | null; ended: BookLine | null; runEnded: Run | null; level: Level | null; halted: string | null }) {
  const t = useTheme(), tag = ended ? `Ended: the pot fell ${pct1(ended.drawdownPct)} below its peak` : runEnded ? `This run has ended${runEnded.end_reason ? `: ${runEnded.end_reason}` : ""}` : exp ? experimentView(exp).text : "Experiment · paper only";
  return <>
    <View style={{ borderRadius: 20, borderWidth: 1, borderColor: t.c.line, backgroundColor: t.c.surface, overflow: "hidden" }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[4], padding: t.space[4] }}><CardChip big icon={VIEW_ICON.trend} tone="violet" />
        <View style={{ flex: 1, minWidth: 0 }}><T size="cap" tone="text2">{ended || runEnded ? "Ended" : "Running on paper"}</T><T size="lg" weight="600" accessibilityRole="header">Trend momentum</T><T size="cap" style={{ color: t.tone("violet").c }}>{tag}</T></View></View>
      <FactStrip facts={[{ label: "Holds", value: CURRENT_FACTS.holds }, { label: "Decides", value: CURRENT_FACTS.decides }, { label: "Level", value: level ? levelName(level) : "Not known" }]} />
    </View>
    {halted && <View accessibilityLiveRegion="assertive"><ListCard label="Level"><ListRow icon={VIEW_ICON.lock} tone="red" title="No level change until this is cleared" sub={`${halted}. Open Safety`} onPress={() => router.navigate("/safety" as never)} /></ListCard></View>}
    <SectionHead>What it does</SectionHead>
    <ListCard label="What it does">{currentRuleRows(sendDay ? sendClock(sendDay) : "15:50 ET").map((r) => <ListRow key={r.title} icon={VIEW_ICON[r.icon]} tone={r.tone} title={r.title} label={`${r.title}: ${r.sub}`} sub={<T size="sm">{r.sub}</T>} />)}</ListCard>
    {ended && <T tone="text2">Start a new paper run in Settings, under Runs and profiles.</T>}
  </>;
}

function LevelCard({ run, overview, fall, endPct, halted, offline, nextOpen }: { run: Run; overview: Overview; fall: number | null; endPct: number | null; halted: string | null; offline: boolean; nextOpen: unknown }) {
  const t = useTheme(), [open, setOpen] = useState(false), [undo, setUndo] = useState(false);
  const { plan, current, via, cmd, pending, sent, step, scheduled, receipt } = useLevelChange({ run, overview, offline, onSent: () => { buzz("toggle"); setOpen(false); setUndo(false); } });
  const book = useQuery({ queryKey: ["book", run.id], queryFn: () => api.book(run.id), enabled: run.kind === "paper", staleTime: STALE.daily, ...poll(run.kind === "paper" ? 300_000 : false) }), series = useSeries(run);
  const raw = livePot(run, overview, book.data, series.data).pot, pot = Number.isFinite(raw) && raw > 0 ? raw : null, lines = levelCardLines(current, pot, endPct);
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
      {cmd.isError && !open && !undo && <Alert>{said(cmd.error, `Not sent: ${levelErrWords(cmd.error)}. Try again.`)}</Alert>}
      <T>{lines.invested}</T><T tone="text2">{lines.caps}</T>
      <T>{`${lines.end}${fall !== null && endPct !== null ? ` Now: ${pct1(fall)} below.` : ""}`}</T>
      {fall !== null && endPct !== null && (
        <View accessible accessibilityRole="progressbar" accessibilityLabel="Below the peak" accessibilityValue={{ text: `${pct1(fall)} of ${pct1(endPct)}` }} style={{ flexDirection: "row", alignItems: "center", gap: t.space[3] }}>
          <View style={{ flex: 1, height: 6, borderRadius: 3, backgroundColor: t.c.surface2, overflow: "hidden" }}><View style={{ height: 6, width: `${Math.min(1, Math.max(0, fall / endPct)) * 100}%`, backgroundColor: t.c.text }} /></View><T size="cap" tone="text2">{`${pct1(fall)} of ${pct1(endPct)}`}</T>
        </View>
      )}
      {offline && !step && <Note>{`${NAME} is not running now; a change is picked up when it is back.`}</Note>}
      {pending && !sent && <T size="cap" tone="text2">{`Waiting for the engine: ${commandText("set_level")}`}</T>}
      <LevelSheet open={open} onClose={() => setOpen(false)} current={plan.next?.level ?? current} pot={pot} fall={fall} from={levelFrom(serverNow(), nextOpen)} sending={cmd.isPending} error={cmd.isError ? said(cmd.error, `Not sent: ${levelErrWords(cmd.error)}. Try again.`) : null} onConfirm={(lv) => { if (!cmd.isPending) cmd.mutate(lv); }} />
      {plan.next && <Sheet open={undo} onClose={() => setUndo(false)} title="Undo the level change" busy={cmd.isPending}>
        <T>{`Keep ${levelName(current)} after all? The change to ${levelName(plan.next.level)} is not made.`}</T>
        {cmd.isError && <Alert>{said(cmd.error, `Not sent: ${levelErrWords(cmd.error)}. Try again.`)}</Alert>}
        <Button full label="No, keep the change" onPress={() => setUndo(false)} /><Button full primary label={`Yes, keep ${levelName(current)}`} disabled={cmd.isPending} onPress={() => { if (!cmd.isPending) cmd.mutate(current); }} />
      </Sheet>}
    </>
  );
}

/** R2: three levels, the current one marked. The button stays off until another level is chosen and names the change and its
 *  date; choosing sends nothing. */
export function LevelSheet({ open, onClose, current, pot, fall, from, sending, error, onConfirm }: { open: boolean; onClose: () => void; current: Level; pot: number | null; fall: number | null; from: string; sending: boolean; error: string | null; onConfirm: (l: Level) => void }) {
  const t = useTheme(), [choice, setChoice] = useState<Level>(current), key = `${open}${current}`, [was, setWas] = useState(key);
  if (key !== was) { setWas(key); if (open) setChoice(current); }
  const changed = choice !== current, note = changed ? endLineNote(fall, choice) : null, ends = changed && endsRule(fall, choice), when = dateWord(from);
  return (
    <Sheet open={open} onClose={onClose} title={`How much room should ${NAME} have?`} busy={sending} footer={<>
      <Button full kind={ends ? "destructive" : "primary"} disabled={!changed || sending} label={!changed ? "Choose another level" : ends ? `End the rule: change to ${levelName(choice)}` : `Change to ${levelName(choice)} from ${when}`} onPress={() => onConfirm(choice)} />
      <Button full label={`Keep ${levelName(current)}`} disabled={sending} onPress={onClose} /></>}>
      <T tone="text2">{`Applies from the next session, ${when}.`}</T>
      <View accessibilityRole="radiogroup" accessibilityLabel="Level" style={{ gap: t.space[3] }}>
        {LEVEL_ORDER.map((lv) => {
          const [a, b] = levelOptionLines(lv, pot), on = choice === lv;
          return (
            <Press key={lv} scale={0.98} accessibilityRole="radio" accessibilityState={{ selected: on, checked: on }} accessibilityLabel={`${levelName(lv)}${lv === current ? ", Current" : ""}. ${a} ${b}`} onPress={() => { if (!on) buzz("tick"); setChoice(lv); }}
              style={{ flexDirection: "row", gap: t.space[3], minHeight: t.size.row, padding: t.space[3], borderWidth: on ? 2 : 1, margin: on ? 0 : 1, borderColor: on ? t.c.text : t.c.line, borderRadius: t.radius.row }}>
              <View style={{ width: 20, height: 20, borderRadius: 10, borderWidth: 2, borderColor: on ? t.c.text : t.c.control, alignItems: "center", justifyContent: "center", marginTop: 2 }}>{on && <View style={{ width: 10, height: 10, borderRadius: 5, backgroundColor: t.c.text }} />}</View>
              <View style={{ flex: 1, gap: 2 }}><View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}><T weight="600">{levelName(lv)}</T>{lv === current && <Tag tone="blue">Current</Tag>}</View><Note>{a}</Note><Note>{b}</Note></View>
            </Press>
          );
        })}
      </View>
      <View style={{ borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.row, paddingHorizontal: t.space[4], paddingVertical: t.space[3], gap: t.space[1] }}><T size="sm" weight="600">What happens to your stocks</T><T size="sm">{changed ? holdingsEffect(current, choice) : HOLDINGS_EFFECT}</T></View>
      {note && (ends ? <Alert>{note}</Alert> : <Note>{note}</Note>)}
      {error && <Alert>{error}</Alert>}
    </Sheet>
  );
}

function NextBlock({ run, overview, weekly, live, asleep, journal, now, calendar }: { run: Run; overview: Overview | undefined; weekly: { decide: string; send: string } | null; live: boolean; asleep: boolean; journal: boolean; now: number; calendar?: string[] }) {
  const t = useTheme();
  if (!overview) return <Bar w="60%" h={16} />;
  if (!weekly) return <T tone="text2">{`The next decision day is ${NOT_YET}.`}</T>;
  const beat = overview.heartbeat.find((h) => h.process === "engine"), sentence = nextAction({ run, detail: beat?.detail, engine: { live, asleep, journal }, now, calendar });
  const extra = sentence && !/^Next: weekly orders/.test(sentence) ? sentence.replace(/^Next: /, "") : null;
  const row = (when: string, what: string) => <View accessible style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between", columnGap: t.space[4] }}><T>{when}</T><T tone="text2">{what}</T></View>;
  return <>
    {!live && !asleep && <T>{`When ${NAME} is back: next decision ${dateWord(weekly.decide)}.`}</T>}
    {row(`${dateWord(weekly.decide)} after the close`, `${NAME} decides`)}{row(`${dateWord(weekly.send)} ${sendClock(weekly.send)}`, "orders go out")}
    {extra && <Note>{`${extra.charAt(0).toUpperCase()}${extra.slice(1)}.`}</Note>}
  </>;
}

function Evidence({ run, overview, exp }: { run: Run; overview: Overview | undefined; exp: Experiment | null }) {
  const paper = run.kind === "paper", series = useSeries(run), pts = paper && series.data && overview ? mtmCurve(run.amount_usd, series.data, overview.daily) : [], last = pts.at(-1);
  const ideas = useQuery({ queryKey: ["rule-card"], queryFn: async () => ideasTestedFrom(await ruleCard()), staleTime: 10 * 60_000, retry: false });
  const on = paper && ACTIVE.includes(run.status), tq = useQuery({ queryKey: ["tracking", run.id], queryFn: () => resultsRpc.tracking(run.id), enabled: on, staleTime: STALE.daily, retry: false });
  const tr = on ? parseTracking(tq.data) : null, change = (v: number) => pct(((v - run.amount_usd) / run.amount_usd) * 100, 1);
  const [open, setOpen] = useState<"test" | "why" | null>(null), test = tenYearRow(exp), tested = ideasTestedLine(ideas.data ?? null);
  const record = !paper ? "A replay on past data: no paper record." : series.isError ? `The record couldn't load. ${NAME} keeps trading.` : !last ? (series.isPending ? "Loading…" : "No closed session yet.") : `${pts.length} session${pts.length === 1 ? "" : "s"} · pot ${change(last.pot)} · same amount in SPY ${change(last.spy)}`;
  return <>
    <ListCard label="Evidence">
      <ListRow icon={VIEW_ICON[test.icon]} tone={test.tone} title={test.title} sub={test.sub} onPress={() => setOpen("test")} />
      <ListRow icon={VIEW_ICON.flask} tone="violet" title="Why it runs anyway" sub="To check that live trading matches the test" onPress={() => setOpen("why")} />
      {hasTracking(tr) && <ListRow icon={VIEW_ICON.trend} tone="cyan" title="Against the test" sub={`${verdictText(tr)} ${tr.reason}${tr.meanAbsBp === null ? "" : ` Average gap ${bpPct(tr.meanAbsBp)} a day (allowed: ${bpPct(tr.toleranceBp)}).`}`} />}
      <ListRow icon={VIEW_ICON.cal} tone="blue" title="On paper so far" sub={record} to={last ? "/results" : undefined} end={paper && series.isError ? <Btn label="Try again" onPress={() => { void series.refetch(); }} /> : undefined} />
      <ListRow icon={VIEW_ICON.target} tone="amber" title="Ideas tested" sub={`${tested[0].toUpperCase()}${tested.slice(1)}. Every test raises the pass mark.`} />
      <ListRow icon={VIEW_ICON.doc} tone="blue" title="The written test plan" sub="Set before the first test" href={PREREG_URL} />
      <ListRow icon={VIEW_ICON.info} tone="grey" title={`How ${NAME} decides`} sub="Step by step" to="/how" />
    </ListCard>
    <Sheet open={open === "test"} onClose={() => setOpen(null)} title="Ten-year test"><T>{tenYearVerdict(exp)}</T></Sheet>
    <Sheet open={open === "why"} onClose={() => setOpen(null)} title="Why it runs anyway"><T>{whyItRuns(exp)}</T></Sheet>
  </>;
}
