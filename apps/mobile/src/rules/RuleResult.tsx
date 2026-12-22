// R6, a locked rule (the web's RuleResult): waiting, in its test, or its result. The verdict first, in words; then the marks,
// four figures, the chart against the same amount in SPY, what was kept unseen, the rule as locked, and what can be done.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { router } from "expo-router";
import { LinearGradient } from "expo-linear-gradient";
import { useEffect, useState } from "react";
import { View } from "react-native";
import Animated, { ZoomIn } from "react-native-reanimated";
import { NAME } from "@kaibot/shared/brand";
import { dateWord } from "@kaibot/shared/fmt";
import { NOT_YET, type StoredRule, copyName, experimentLine, factsLine, mayExperiment, noteLine, readBack, tiles, verdict, whyNoExperiment } from "@kaibot/shared/rules";
import { retire, saveDraft } from "@kaibot/shared/rulesApi";
import { rulesRpc } from "@kaibot/shared/rulesRpc";
import { markRows, markWord } from "@kaibot/shared/ruleMarks";
import { nextStep, track } from "@kaibot/shared/ruletrack";
import { waitedLine } from "@kaibot/shared/ruleWait";
import { EXPERIMENT, LOCK, ROAD_DETAIL, STAGE_WORD } from "@kaibot/shared/ruleWords";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { Tag } from "../ui/Pill";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { useStill } from "../ui/motion";
import { ResultChart } from "./ResultChart";
import { Alert, Banner, Disclosure, Grid, H2, HueCard, HueIcon, Label, Lines, Note, errText } from "./parts";
import { RULES, go, ruleHref } from "./nav";
import { said } from "@kaibot/shared/writes";

/** This minute's time, moving on while `on`. */
function useMinute(on: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { if (!on) return; const id = setInterval(() => setNow(Date.now()), 60_000); return () => clearInterval(id); }, [on]);
  return now;
}

export function RuleResult({ rule: r, already = false, refresh }: { rule: StoredRule; already?: boolean; refresh?: () => unknown }) {
  const t = useTheme(), qc = useQueryClient(), v = verdict(r), res = r.result, [ask, setAsk] = useState(false);
  const waits = r.state === "queued" || r.state === "testing", inTest = waits || r.state === "could_not_run";
  const hasResult = ["did_not_pass", "passed", "experiment", "retired"].includes(r.state) && !!res;
  const note = waits ? noteLine(r.resultNote) : null, waited = waitedLine(r, useMinute(waits)), tested = res?.testedOn ?? null, facts = factsLine(res);
  const again = () => { void qc.invalidateQueries({ queryKey: ["rules"] }); void qc.invalidateQueries({ queryKey: ["rule", r.id] }); };
  const retireIt = useMutation({ mutationFn: () => retire(r.id), onSuccess: () => { again(); setAsk(false); } });
  const copy = useMutation({ mutationFn: () => saveDraft(null, copyName(r.name), r.fields, r.why), onSuccess: (s) => { void qc.invalidateQueries({ queryKey: ["rules"] }); go(ruleHref(s.id)); } });
  const head = [tested ? `Tested ${dateWord(tested)}` : r.frozenAt ? `Locked ${dateWord(r.frozenAt)}` : "Locked", tested ? "locked" : null, r.ideaNo ? `idea ${r.ideaNo} of yours` : null].filter(Boolean).join(" · ");
  const sea = t.hue("XLB"), good = r.state === "passed" || r.state === "experiment", bad = r.state === "did_not_pass";
  const [ink, tint, line] = waits ? [sea.h, sea.ht, sea.hl] : good ? [t.c.up, t.c.gainTint, t.c.gainLine] : bad ? [t.c.down, t.c.lossTint, t.c.lossLine] : [t.c.text, t.c.surface, t.c.line];
  return (
    <Screen back={{ label: "Rules", to: RULES }} title={r.name} onRefresh={refresh} testID="rule-result">
      <T tone="text2" style={{ marginTop: -t.space[3] }}>{head}</T>
      {!waits && <Track state={r.state} />}
      {already && <Banner>{LOCK.already}</Banner>}
      <LinearGradient colors={[tint, t.c.surface]} locations={[0, 0.85]} start={{ x: 0, y: 0 }} end={{ x: 0.8, y: 1 }} style={{ flexDirection: "row", gap: t.space[4], borderWidth: 1, borderColor: line, borderRadius: t.radius.card, padding: t.space[4] }}>
        {(waits || good || bad) && <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={{ width: 52, height: 52, borderRadius: waits ? 26 : t.radius.row, borderWidth: 2, borderColor: ink, backgroundColor: tint, alignItems: "center", justifyContent: "center" }}>{waits ? <HueIcon name="clock" size={26} color={ink} /> : <T size="lg" weight="700" style={{ color: ink }}>{good ? "✓" : "✕"}</T>}</View>}
        <View style={{ flex: 1, gap: t.space[2] }}>
          <T size="lg" weight="600" accessibilityRole="header" style={good || bad ? { color: ink } : undefined}>{v.head}</T><T>{v.body}</T>
          {waited && <T tone="text2">{waited}</T>}
          {note && <Note>{`${NAME}'s queue says: ${note}`}</Note>}
          {r.exploratoryOnly && r.fields.universe === "list" && <><Tag>Exploratory only</Tag><T size="sm">A rule on a hand-picked list cannot pass: the list was chosen today, with hindsight. Its test shows what happened, nothing more.</T></>}
          {(r.cannotPassBecause?.length ?? 0) > 0 && <><Label>Why it cannot pass</Label>{r.cannotPassBecause!.map((w) => <T key={w} size="sm">{`• ${w}`}</T>)}</>}
          {res?.ideaProgramme && r.ideaNo && <T tone="text2">{`This is your idea number ${r.ideaNo}, and number ${res.ideaProgramme} tested in ${NAME} so far${res.passMark ? `. To count as more than luck, a result now has to clear ${res.passMark}` : ""}. The more ideas are tested, the higher that bar: with many tries, one of them looks good by chance.`}</T>}
        </View>
      </LinearGradient>
      {waits && <Road state={r.state} />}
      {hasResult && <>
        <Marks rule={r} />
        <View accessibilityLabel="The test in four figures"><Grid cols={2} gap={t.space[3]}>
          {tiles(res).map((x, i) => { const h = t.hue(["from", "look", "why", "hold"][i]); return <HueCard key={x.label} hue={h} style={{ borderWidth: 1, borderRadius: t.radius.card, padding: t.space[4] }}><View accessible style={{ gap: t.space[2] }}><T size="cap" weight="600" style={{ color: h.h }}>{x.label}</T><T size="lg" weight="600">{x.value}</T><T size="cap" tone="text2">{x.note}</T></View></HueCard>; })}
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
      {r.state !== "retired" && (
        <Card>
          <H2>What you can do</H2>
          {mayExperiment(r) && <Button full primary label="Run as a paper experiment…" onPress={() => router.push(`${ruleHref(r.id)}/experiment` as never)} />}
          <Button full label={copy.isPending ? "Copying…" : "Copy as a new rule (a new test)"} disabled={copy.isPending} onPress={() => copy.mutate()} />
          {!inTest && r.state !== "experiment" && <Button full kind="danger" label="Retire…" onPress={() => setAsk(true)} />}
          {inTest && <Note>A rule in its test can be retired once its result is in.</Note>}
          {retireIt.data === false && <Note>Retiring needs the rule storage, which is not ready yet.</Note>}
          {(retireIt.isError || copy.isError) && <Alert>{said(retireIt.error ?? copy.error, `Not done: ${errText(retireIt.error ?? copy.error)}. Try again.`)}</Alert>}
          {!mayExperiment(r) && r.state !== "experiment" && !(r.experiment && r.experiment.state !== "stopped") && <Note>{whyNoExperiment(r)}</Note>}
        </Card>
      )}
      <Sheet open={ask} onClose={() => setAsk(false)} title="Retire this rule?" busy={retireIt.isPending}>
        <T>{`Retire “${r.name}”? It stays in Retired with its result; the test it used is not given back.`}</T>
        <Button full label="Keep it" onPress={() => setAsk(false)} /><Button full kind="danger" label={retireIt.isPending ? "Retiring…" : "Retire the rule"} disabled={retireIt.isPending} onPress={() => retireIt.mutate()} />
      </Sheet>
    </Screen>
  );
}

/** The road as four short stages (the web's RuleTrack), and the one next step. */
function Track({ state }: { state: StoredRule["state"] }) {
  const t = useTheme();
  return (
    <View style={{ gap: t.space[3] }}>
      <View style={{ flexDirection: "row", gap: t.space[2] }}>
        {track(state).map((s, i, all) => { const done = s.mark === "done", now = s.mark === "now", closed = s.mark === "closed"; return (
          <View key={s.title} accessible accessibilityLabel={`${s.title}, ${s.note}${done ? " (done)" : now ? " (here now)" : closed ? " (not reachable)" : ""}`} style={{ flex: 1, gap: t.space[2] }}>
            {i < all.length - 1 && <View style={{ position: "absolute", top: 11, left: 24, right: -8, height: 2, backgroundColor: done ? t.c.text : t.c.line }} />}
            <View style={{ width: 24, height: 24, borderRadius: 12, borderWidth: now ? 2 : 1.5, borderStyle: closed ? "dashed" : "solid", borderColor: done || now ? t.c.text : t.c.control, backgroundColor: done ? t.c.text : t.c.surface, alignItems: "center", justifyContent: "center" }}><T size="cap" weight="600" maxFontSizeMultiplier={1} style={{ color: done ? t.c.bg : now ? t.c.text : t.c.text2 }}>{done ? "✓" : i + 1}</T></View>
            <View style={{ gap: 2 }}><T size="cap" weight="600" maxFontSizeMultiplier={1.1} tone={closed ? "text3" : "text"} style={{ lineHeight: 17 }}>{s.title}</T><T size="cap" maxFontSizeMultiplier={1.1} tone={closed ? "text3" : "text2"} style={{ lineHeight: 17 }}>{s.note}</T></View>
          </View>); })}
      </View>
      <T size="sm">{nextStep(state)}</T>
    </View>
  );
}
/** A waiting rule's four stages, each opening for what happens there; the current one is open. */
function Road({ state }: { state: StoredRule["state"] }) {
  const t = useTheme(), h = { h: t.c.text, ht: "transparent" };
  return (
    <Card style={{ gap: 0, paddingVertical: t.space[1] }}>
      {track(state).map((s, i) => { const done = s.mark === "done", now = s.mark === "now"; return (
        <Disclosure key={s.title} open={now} a11y={`${s.title}, ${s.note}: ${STAGE_WORD[s.mark]}`} style={{ borderTopWidth: i ? 1 : 0, borderTopColor: t.c.line }} head={
          <MarkHead title={s.title} sub={s.note} word={STAGE_WORD[s.mark]} ink={now ? h.h : t.c.text2} badge={<View style={{ width: 44, height: 44, borderRadius: 22, borderWidth: 2, borderStyle: s.mark === "next" ? "dashed" : "solid", borderColor: done ? t.c.text : now ? h.h : t.c.control, backgroundColor: done ? t.c.text : now ? h.ht : t.c.surface2, alignItems: "center", justifyContent: "center" }}>{now ? <HueIcon name="lock" size={16} color={h.h} /> : <T weight="700" maxFontSizeMultiplier={1.1} style={{ color: done ? t.c.bg : t.c.text2 }}>{done ? "✓" : i + 1}</T>}</View>} />}>
          <T size="sm" style={{ paddingLeft: 56 }}>{ROAD_DETAIL[i]}</T>
        </Disclosure>); })}
    </Card>
  );
}
function MarkHead({ title, sub, word, ink, badge }: { title: string; sub: string; word: string; ink: string; badge: React.ReactNode }) {
  const t = useTheme();
  return <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: t.size.row, paddingVertical: t.space[1] }}>{badge}<View style={{ flex: 1 }}><T weight="600" style={{ lineHeight: 22 }}>{title}</T><T size="cap" tone="text2">{sub}</T></View><T size="cap" weight="600" style={{ color: ink }}>{word}</T></View>;
}
/** The five marks of the test, each with its word; the word carries the state, colour and sign repeat it. */
function Marks({ rule }: { rule: StoredRule }) {
  const t = useTheme(), still = useStill(), rows = markRows(rule);
  if (!rows.length) return null;
  return (
    <Card style={{ gap: 0 }}>
      <View style={{ flexDirection: "row", alignItems: "baseline", justifyContent: "space-between" }}><H2>The five marks</H2><T size="cap" tone="text2">{`${rows.filter((r) => r.met).length} of ${rows.length} met`}</T></View>
      {rows.map((r, i) => {
        const [ink, bg] = r.met === null ? [t.c.text2, t.c.surface2] : r.met ? [t.c.up, t.c.gainTint] : [t.c.down, t.c.lossTint];
        return (
          <Disclosure key={r.id} a11y={`${r.title}, ${r.id}: ${markWord(r.met)}`} style={{ borderTopWidth: i ? 1 : 0, borderTopColor: t.c.line }} head={
            <MarkHead title={r.title} sub={r.id} word={markWord(r.met)} ink={ink} badge={
              <Animated.View entering={still ? undefined : ZoomIn.duration(t.duration.move).delay(i * 110)}><View style={{ width: 44, height: 44, borderRadius: 22, borderWidth: 3, borderColor: r.met === null ? t.c.control : ink, backgroundColor: bg, alignItems: "center", justifyContent: "center", transform: [{ rotate: "-8deg" }] }}><T weight="700" maxFontSizeMultiplier={1.1} style={{ color: ink }}>{r.met === null ? "–" : r.met ? "✓" : "✕"}</T></View></Animated.View>} />}>
            <T size="sm" style={{ paddingLeft: 56 }}>{r.found} <T size="sm" tone="text2">{r.ask}</T></T>
          </Disclosure>
        );
      })}
    </Card>
  );
}

/** The paper-experiment request, said as it is: recorded, nothing runs it yet; it can be cancelled while nothing ran. */
function ExperimentCard({ r }: { r: StoredRule }) {
  const qc = useQueryClient(), [ask, setAsk] = useState(false), e = r.experiment!;
  const cancel = useMutation({ mutationFn: () => rulesRpc.cancelRuleExperiment(r.id), onSuccess: (x) => { if (x === null) return; setAsk(false); void qc.invalidateQueries({ queryKey: ["rule", r.id] }); void qc.invalidateQueries({ queryKey: ["rules"] }); } });
  const code = String((cancel.error as { code?: unknown } | null)?.code ?? "");
  const why = code === "55000" ? "a running experiment is stopped from its own page." : code === "P0002" ? "this rule has no paper-experiment request." : "check your connection and try again.";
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
        {cancel.isError && <Alert>{said(cancel.error, `Not cancelled: ${why}`)}</Alert>}
        <Button full label="Keep the request" onPress={() => setAsk(false)} /><Button full kind="danger" label={cancel.isPending ? "Cancelling…" : "Cancel the request"} disabled={cancel.isPending} onPress={() => cancel.mutate()} />
      </Sheet>
    </Card>
  );
}
