// R7, start a paper experiment (the web's RuleExperiment): only for a rule that passed. Nothing runs one yet: the request is
// recorded and the screen says so first. One key per screen, so a retry never starts a second one.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { router, useLocalSearchParams } from "expo-router";
import { useState } from "react";
import { View } from "react-native";
import Svg, { Path } from "react-native-svg";
import { NAME } from "@kaibot/shared/brand";
import { mayHaveArrived, writeFailed } from "@kaibot/shared/errorwords";
import { dateWord } from "@kaibot/shared/fmt";
import { newKey } from "@kaibot/shared/intentkey";
import { addDays } from "@kaibot/shared/nyse";
import { levelLimits, levelName, pct1 } from "@kaibot/shared/rule";
import { CONFIRM_FIRST, EXPERIMENT_MAX_MONTHS, addMonths, experimentLine, experimentRefusal, mayExperiment, nextMonday, whyNoExperiment } from "@kaibot/shared/rules";
import { getRule } from "@kaibot/shared/rulesApi";
import { rulesRpc } from "@kaibot/shared/rulesRpc";
import { EXPERIMENT } from "@kaibot/shared/ruleWords";
import { serverNow } from "@kaibot/shared/serverclock";
import { useRunCtx } from "../run";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { TickLine } from "../ui/Picked";
import { Screen } from "../ui/Screen";
import { Skeleton } from "../ui/Skeleton";
import { Slider, StepButton } from "../ui/Slider";
import { T } from "../ui/Text";
import { Btn, Alert, Banner, H2, Label, Note } from "./parts";
import { RULES, ruleHref } from "./nav";

const { weeksMin: MIN, weeksMax: MAX } = EXPERIMENT;
export function ExperimentScreen() {
  const t = useTheme(), h = t.hue("look"), { id = "" } = useLocalSearchParams<{ id: string }>(), { run } = useRunCtx(), qc = useQueryClient();
  const q = useQuery({ queryKey: ["rule", id], queryFn: () => getRule(id), staleTime: 30_000 });
  const start = nextMonday(new Date(serverNow())), max = addMonths(start, EXPERIMENT_MAX_MONTHS);
  const [weeks, setWeeks] = useState<number>(EXPERIMENT.weeksStart), last = addDays(start, weeks * 7), ends = last > max ? max : last, [tick, setTick] = useState(false), [idem] = useState(newKey);
  const reread = () => { void qc.invalidateQueries({ queryKey: ["rule", id] }); void qc.invalidateQueries({ queryKey: ["rules"] }); };
  const go = useMutation({ mutationFn: () => rulesRpc.startRuleExperiment(id, ends, idem, CONFIRM_FIRST), onSuccess: (r) => { if (r !== null) reread(); }, onError: (e) => { if (mayHaveArrived(e)) reread(); } });
  if (q.isPending) return <Screen back={{ label: "Rules", to: RULES }}><Skeleton variant="detail" what="the rule" /></Screen>;
  if (q.data === undefined) return <Screen back={{ label: "Rules", to: RULES }}><Banner alert><T size="sm">{`Couldn't load this rule. ${NAME} keeps trading.`}</T><Btn label="Try again" onPress={() => { void q.refetch(); }} /></Banner></Screen>;
  const r = q.data, allowed = !!r && mayExperiment(r), level = run.level ?? "balanced", sent = go.data != null;
  const page = () => (router.canGoBack() ? router.back() : router.replace(ruleHref(id) as never));
  return (
    <Screen back={r ? { label: r.name, to: ruleHref(r.id) } : { label: "Rules", to: RULES }} title="Start a paper experiment">
      {!allowed && !sent && <Banner><T size="sm">{r?.experiment ? `${experimentLine(r.experiment)}.` : r ? whyNoExperiment(r) : "This rule is not saved here."}</T>
        {r?.experiment && <Button kind="link" go label={`See ${r.experiment.state === "requested" ? "or cancel " : ""}the request on the rule's page`} onPress={page} />}</Banner>}
      {(allowed || sent) && <>
        <Banner>{EXPERIMENT.off}</Banner>
        <Card style={{ gap: t.space[3] }}>
          <H2>{`${r?.name ?? "Rule"} on paper`}</H2>
          <T tone="text2">{EXPERIMENT.about}</T>
          <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}>
            <View accessible style={{ flex: 1 }}><T tone="text2">Ends on</T><T size="lg" weight="600">{dateWord(ends)}</T></View>
            <StepButton by={-1} label="One week shorter" disabled={weeks <= MIN || sent} onPress={() => setWeeks(weeks - 1)} /><StepButton by={1} label="One week longer" disabled={weeks >= MAX || sent} onPress={() => setWeeks(weeks + 1)} />
          </View>
          <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={{ gap: 4 }}>
            {[0, 1].map((row) => <View key={row} style={{ flexDirection: "row", gap: 4 }}>{Array.from({ length: MAX / 2 }, (_, k) => { const i = row * (MAX / 2) + k, on = i < weeks, yes = on && i < CONFIRM_FIRST; return <View key={i} style={{ flex: 1, height: 22, borderRadius: t.radius.tag, borderWidth: 1, borderColor: on ? h.h : t.c.lineStrong, backgroundColor: yes ? h.h : on ? h.ht : "transparent", opacity: on ? 1 : 0.5, transform: [{ scale: on ? 1 : 0.72 }], alignItems: "center", justifyContent: "center" }}>{i < CONFIRM_FIRST && <T size="cap" weight="700" maxFontSizeMultiplier={1} style={{ lineHeight: 16, color: yes ? t.c.bg : t.c.text }}>{i + 1}</T>}</View>; })}</View>)}
          </View>
          <Slider label="Length of the experiment" value={weeks} min={MIN} max={MAX} disabled={sent} say={`${weeks} weeks, until ${dateWord(ends)}`} onChange={setWeeks} colour={h.h} />
          <Note><T size="sm" weight="600">{`${weeks} weeks`}</T>{` from ${dateWord(start)}. At most ${EXPERIMENT_MAX_MONTHS} months, until ${dateWord(max)}. The ${CONFIRM_FIRST} filled weeks wait for your yes.`}</Note>
          <Label>Retirement line</Label>
          <Svg width="100%" height={60} viewBox="0 0 324 60" preserveAspectRatio="none" fill="none" accessibilityElementsHidden importantForAccessibility="no-hide-descendants"><Path d="M0 18 L40 12 L80 20 L120 10 L160 24 L200 16 L240 27 L280 20 L324 24" stroke={t.c.sPot} strokeWidth={3} /><Path d="M0 52 H324" stroke={t.c.loss} strokeWidth={2} strokeDasharray="6 5" /></Svg>
          <T>{`${NAME} ends the experiment if its pot falls ${pct1(levelLimits(level).endPct)} below its peak (from your level, ${levelName(level)}).`}</T>
          <TickLine on={tick} onChange={setTick} disabled={sent}>{EXPERIMENT.confirm(CONFIRM_FIRST)}</TickLine>
          {go.data === null && <Alert>{"Paper experiments need a database update that isn't applied yet. Nothing was started."}</Alert>}
          {go.isError && <Alert>{writeFailed(go.error, experimentRefusal(go.error))}</Alert>}
          {sent ? <><T accessibilityLiveRegion="polite"><T weight="600">Requested.</T>{` Nothing runs it yet: it would run on paper from ${dateWord(start)} until ${dateWord(ends)} once paper experiments are switched on.`}</T>
            <Button full primary go label="See or cancel the request on the rule's page" onPress={page} /></>
            : <><T tone="text2">{`On paper from ${dateWord(start)}.`}</T><Button full primary label={go.isPending ? "Requesting…" : "Request it"} disabled={!tick || go.isPending} onPress={() => { if (!go.isPending) go.mutate(); }} />
              {!tick && <Note>Tick the confirmation to request it.</Note>}</>}
        </Card>
      </>}
    </Screen>
  );
}
