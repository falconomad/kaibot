// R6, a locked rule (the web's RuleResult): waiting, in its test, or its result. The verdict first, in words; then the marks,
// four figures, the chart against the same amount in SPY, what was kept unseen, the rule as locked, and what can be done.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import { useEffect, useState } from "react";
import { View } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { couldNot, mayHaveArrived, writeFailed } from "@kaibot/shared/errorwords";
import { dateWord } from "@kaibot/shared/fmt";
import { NOT_YET, type StoredRule, experimentLine, factsLine, judged, mayExperiment, noteLine, readBack, verdict, whyNoExperiment } from "@kaibot/shared/rules";
import { asNewRule } from "@kaibot/shared/profiles/builder/paths";
import { retire } from "@kaibot/shared/rulesApi";
import { rulesRpc } from "@kaibot/shared/rulesRpc";
import { type MarkRow, markRows, markWord } from "@kaibot/shared/ruleMarks";
import { figures, markView, pathOf, verdictView, VIEW_ICON } from "@kaibot/shared/rulesview";
import { ROAD_DETAIL, nextStep, track } from "@kaibot/shared/ruletrack";
import { waitedLine } from "@kaibot/shared/ruleWait";
import { EXPERIMENT } from "@kaibot/shared/ruleWords";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { ListCard, ListRow, SectionHead, StatusCard } from "../ui/Cards";
import { Icon } from "../ui/Icon";
import { PathMarks } from "../ui/PathMarks";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { ResultChart } from "./ResultChart";
import { Alert, Disclosure, Grid, H2, Lines, Note } from "./parts";
import { RULES, go, ruleHref } from "./nav";

/** This minute's time, moving on while `on`. */
function useMinute(on: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { if (!on) return; const id = setInterval(() => setNow(Date.now()), 60_000); return () => clearInterval(id); }, [on]);
  return now;
}

export function RuleResult({ rule: r, refresh }: { rule: StoredRule; refresh?: () => unknown }) {
  const t = useTheme(), qc = useQueryClient(), v = verdictView(r), res = r.result, [ask, setAsk] = useState(false);
  // a rule whose test could not run is over: it can be retired (R4-APP-4)
  const waits = r.state === "queued" || r.state === "testing";
  const hasResult = ["did_not_pass", "passed", "experiment", "retired"].includes(r.state) && !!res && judged(r), withResult = hasResult ? " with its result" : "";
  const note = waits ? noteLine(r.resultNote) : null, waited = waitedLine(r, useMinute(waits)), tested = (judged(r) && res?.testedOn) || null, facts = factsLine(res);
  const again = () => { void qc.invalidateQueries({ queryKey: ["rules"] }); void qc.invalidateQueries({ queryKey: ["rule", r.id] }); };
  const retireIt = useMutation({ mutationFn: () => retire(r.id), onSuccess: () => { again(); setAsk(false); }, onError: (e) => { if (mayHaveArrived(e)) again(); } });
  const head = [tested ? `Tested ${dateWord(tested)}` : r.frozenAt ? `Locked ${dateWord(r.frozenAt)}` : "Locked", tested ? "locked" : null, r.ideaNo ? `idea ${r.ideaNo} of yours` : null].filter(Boolean).join(" · ");
  const [sheet, setSheet] = useState<"bar" | "path" | "mark" | null>(null), [mark, setMark] = useState<MarkRow | null>(null), marks = hasResult ? markRows(r) : [];
  const small = (words: string) => <T size="cap" tone="text2" style={{ lineHeight: 19 }}>{words}</T>, use = () => go(asNewRule(r.id)), USE = "Use in a new rule";
  return (
    <Screen back={{ label: "Rules", to: RULES }} title={r.name} onRefresh={refresh} testID="rule-result">
      <T tone="text2" style={{ marginTop: -t.space[3] }}>{head}</T>
      <StatusCard icon={VIEW_ICON[v.icon]} tone={v.tone} title={v.title} line={v.line} share={v.share ?? undefined}>
        {waits && <ListRow icon={VIEW_ICON.info} title={small(verdict(r).body)} />}
        {waited && <ListRow icon={VIEW_ICON.clock} title={small(waited)} />}
        {note && <ListRow icon={VIEW_ICON.doc} title={small(`${NAME}'s queue says: ${note}`)} />}
        {r.exploratoryOnly && r.fields.universe === "list" && <ListRow icon={VIEW_ICON.eye} tone="amber" title="Exploratory only" sub="A rule on a hand-picked list cannot pass: the list was chosen today, with hindsight. Its test shows what happened, nothing more." />}
        {(r.cannotPassBecause?.length ?? 0) > 0 && <ListRow icon={VIEW_ICON.warn} tone="amber" title="Why it cannot pass" sub={r.cannotPassBecause!.join(" ")} />}
        {v.info && <ListRow icon={VIEW_ICON.info} title={small(v.info)} label={v.info} hint="Opens the details" onPress={() => setSheet("bar")} />}
      </StatusCard>
      <PathMarks marks={pathOf(r.state)} label="Where this rule stands" onPress={() => setSheet("path")} />
      {r.state !== "retired" && <View style={{ gap: t.space[2] }}>
        {mayExperiment(r) ? <Button full primary label="Run as a paper experiment…" onPress={() => router.push(`${ruleHref(r.id)}/experiment` as never)} />
          : hasResult && <Button full primary label={USE} onPress={use} />}
        <T size="cap" tone="text2" style={{ textAlign: "center" }}>{nextStep(r.state)}</T>
      </View>}
      {marks.length > 0 && <><SectionHead count={`${marks.filter((m) => m.met).length} of ${marks.length} met`}>The five marks</SectionHead>
        <ListCard label="The five marks">{marks.map((m) => { const k = markView(m.met), c = t.tone(k.tone); return (
          <ListRow key={m.id} title={m.title} label={`${m.title}: ${k.word}`} hint="Opens the details" onPress={() => { setMark(m); setSheet("mark"); }} end={<T size="cap" weight="600" style={{ color: c.c }}>{k.word}</T>}
            lead={<View style={{ width: 30, height: 30, borderRadius: 15, borderWidth: 1, borderColor: c.l, backgroundColor: c.t, alignItems: "center", justifyContent: "center" }}><Icon d={VIEW_ICON[k.icon]} size={15} stroke={3} color={c.c} /></View>} />); })}</ListCard></>}
      {hasResult && <>
        <SectionHead count="against SPY">In numbers</SectionHead>
        <View accessibilityLabel="The test in four figures"><Grid cols={2} gap={t.space[3]}>
          {figures(r).map((x) => <View key={x.label} accessible style={{ flexGrow: 1, gap: t.space[1], borderWidth: 1, borderColor: t.c.line, borderRadius: 20, padding: t.space[3], backgroundColor: t.c.surface }}><T size="cap" weight="600" style={{ color: t.tone(x.tone).c }}>{x.label}</T><T size="lg" weight="600">{x.value}</T><T size="cap" tone="text2">{x.note}</T></View>)}
        </Grid></View>
        <Card>
          <H2>The rule against the same amount in SPY</H2>
          {res && res.series.length > 1 ? <ResultChart series={res.series} unseenFrom={res.keptUnseenFrom} frozenOn={r.frozenAt} /> : <T tone="text2">{`The chart is ${NOT_YET}.`}</T>}
          {facts && <T tone="text2">{facts}</T>}
        </Card>
        <Card>
          <H2>Kept unseen</H2>
          <T>{`${res?.keptUnseenFrom ? `Prices from ${dateWord(res.keptUnseenFrom)} on were kept unseen by this test.` : `How much was kept unseen is ${NOT_YET}.`} ${res?.finalCheckUsed ? "The one final check on them was used." : "One final check on them is possible, once."}`}</T>
          {!res?.finalCheckUsed && <><Button disabled label="Ask for the final check…" hint="The final check on the unseen years is not switched on yet." /><Note>The final check on the unseen years is not switched on yet.</Note></>}
        </Card>
      </>}
      <Card>
        <H2>The rule, as locked</H2>
        <Lines rows={r.readback ?? readBack(r.fields)} />
        {r.why ? <T tone="text2"><T weight="600" tone="text2">The idea:</T>{` “${r.why}”`}</T> : null}
        {r.preregText && <Disclosure title="The written test plan, as locked"><Note>{r.preregText}</Note></Disclosure>}
      </Card>
      {r.experiment && <ExperimentCard r={r} />}
      {r.state !== "retired" && <>
        <SectionHead>What you can do</SectionHead>
        <ListCard label="What you can do">
          {(mayExperiment(r) || !hasResult) && <ListRow icon={VIEW_ICON.doc} tone="blue" title={USE} sub="Its settings, filled in to the 12 steps" onPress={use} />}
          {!waits && r.state !== "experiment" && <ListRow icon={VIEW_ICON.box} tone="red" danger title="Retire…" sub={`It stays in Retired${withResult}`} onPress={() => { retireIt.reset(); setAsk(true); }} />}
          {waits && <ListRow icon={VIEW_ICON.info} title={small("A rule in its test can be retired once its result is in.")} />}
          {!mayExperiment(r) && r.state !== "experiment" && !(r.experiment && r.experiment.state !== "stopped") && <ListRow icon={VIEW_ICON.lock} title="On paper" sub={whyNoExperiment(r)} />}
        </ListCard>
      </>}
      <Sheet open={sheet === "bar"} onClose={() => setSheet(null)} title="How high the bar is">
        <T>{`This is your idea number ${r.ideaNo}, and number ${res?.ideaProgramme} tested in ${NAME} so far${res?.passMark ? `. To count as more than luck, a result now has to clear ${res.passMark}` : ""}. The more ideas are tested, the higher that bar: with many tries, one of them looks good by chance.`}</T>
      </Sheet>
      <Sheet open={sheet === "path"} onClose={() => setSheet(null)} title="Where this rule stands"><Steps rows={track(r.state).map((x, i) => ({ title: x.title, text: ROAD_DETAIL[i] }))} /></Sheet>
      <Sheet open={sheet === "mark"} onClose={() => setSheet(null)} title={mark?.title ?? ""}>{mark && <T><T weight="600">{`${markWord(mark.met)[0].toUpperCase()}${markWord(mark.met).slice(1)}.`}</T>{` ${mark.found} `}<T tone="text2">{mark.ask}</T></T>}</Sheet>
      <Sheet open={ask && r.state !== "retired"} onClose={() => setAsk(false)} title="Retire this rule?" busy={retireIt.isPending}>
        <T>{`Retire “${r.name}”? It stays in Retired${withResult}; the test it used is not given back.`}</T>
        {retireIt.data === false && <Note>Retiring needs the rule storage, which is not ready yet.</Note>}
        {retireIt.isError && <Alert>{writeFailed(retireIt.error, couldNot("Not done", retireIt.error))}</Alert>}
        <Button full label="Keep it" disabled={retireIt.isPending} onPress={() => setAsk(false)} /><Button full kind="danger" label={retireIt.isPending ? "Retiring…" : "Retire the rule"} disabled={retireIt.isPending} onPress={() => retireIt.mutate()} />
      </Sheet>
    </Screen>
  );
}

/** A rule's way in full words, one step under the other. */
function Steps({ rows }: { rows: readonly { title: string; text: string }[] }) {
  const t = useTheme();
  return <View style={{ gap: t.space[4] }}>{rows.map((r) => <View key={r.title} accessible><T weight="600">{r.title}</T><T size="sm" tone="text2">{r.text}</T></View>)}</View>;
}

/** The paper-experiment request, said as it is: recorded, nothing runs it yet; it can be cancelled while nothing ran. */
function ExperimentCard({ r }: { r: StoredRule }) {
  const qc = useQueryClient(), [ask, setAsk] = useState(false), e = r.experiment!;
  const again = () => { void qc.invalidateQueries({ queryKey: ["rule", r.id] }); void qc.invalidateQueries({ queryKey: ["rules"] }); };
  const cancel = useMutation({ mutationFn: () => rulesRpc.cancelRuleExperiment(r.id), onSuccess: (x) => { if (x === null) return; setAsk(false); again(); }, onError: (x) => { if (mayHaveArrived(x)) again(); } });
  const code = String((cancel.error as { code?: unknown } | null)?.code ?? "");
  const why = code === "55000" ? "a running experiment is stopped from its own page." : code === "P0002" ? "this rule has no paper-experiment request." : "try again in a moment.";
  return (
    <Card>
      <H2>{e.state === "requested" ? "Paper experiment requested: nothing runs it yet" : experimentLine(e)}</H2>
      {e.state === "requested" && <T>{e.runsOnPaper ? "Your request is recorded." : EXPERIMENT.requested}</T>}
      {e.state === "stopped" && <T>You cancelled the request. Nothing ran.</T>}
      <Lines rows={[...(e.requestedAt ? [{ label: "Requested", text: dateWord(e.requestedAt) }] : []), ...(e.endsOn ? [{ label: "Would end on", text: dateWord(e.endsOn) }] : []),
        ...(e.confirmFirst !== null ? [{ label: "You confirm", text: `the first ${e.confirmFirst} weekly order lists before they are sent` }] : []), { label: "Money", text: "paper only" }]} />
      {e.state === "requested" && <Button label="Cancel the request…" onPress={() => setAsk(true)} />}
      {cancel.data === null && <Note>{"Cancelling needs a database update that isn't applied yet. Nothing runs the request meanwhile."}</Note>}
      <Sheet open={ask} onClose={() => setAsk(false)} title="Cancel the request" busy={cancel.isPending}>
        <T>{`Cancel the request for “${r.name}”? Nothing has run. A rule has one request only, so to try again you copy it as a new rule.`}</T>
        {cancel.isError && <Alert>{writeFailed(cancel.error, `Not cancelled: ${why}`)}</Alert>}
        <Button full label="Keep the request" onPress={() => setAsk(false)} /><Button full kind="danger" label={cancel.isPending ? "Cancelling…" : "Cancel the request"} disabled={cancel.isPending} onPress={() => cancel.mutate()} />
      </Sheet>
    </Card>
  );
}
