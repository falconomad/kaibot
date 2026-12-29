// A saved rule (the web's profiles/builder/SavedRule.tsx): start it on paper, change it, copy it; what its test said, what it
// does, its earlier versions, and deleting it. "Go back" opens an earlier version's settings at the last step: saving them
// makes the next version, so nothing is ever overwritten and a net that was off then is asked about again.
import { router, useLocalSearchParams } from "expo-router";
import { useState } from "react";
import { View } from "react-native";
import { clock, dateWord } from "@kaibot/shared/fmt";
import { useDrafts } from "@kaibot/shared/profiles/builder/drafts";
import { openSettings, unfinished } from "@kaibot/shared/profiles/builder/idea";
import { ICONS, lines } from "@kaibot/shared/profiles/builder/model";
import { editPath } from "@kaibot/shared/profiles/builder/paths";
import { GO_BACK, notUsed, versionWords } from "@kaibot/shared/profiles/builder/words";
import { startNote } from "@kaibot/shared/profiles/custom/wizardwords";
import type { Capabilities, ProfileDetail, Settings } from "@kaibot/shared/profiles/custom/contract";
import { effective, netsOff } from "@kaibot/shared/profiles/custom/model";
import { CURVE_TITLE, hasTest, testOn, useTestCurve } from "@kaibot/shared/profiles/custom/usePastTest";
import { useLists } from "@kaibot/shared/profiles/custom/useUniverse";
import { asSaved } from "@kaibot/shared/profiles/custom/universe";
import { runOver } from "@kaibot/shared/endline";
import { ownRuleNow } from "@kaibot/shared/rulesview";
import { RULE_GONE } from "@kaibot/shared/profiles/errors";
import { DELETE_WORDS, useProfileList } from "@kaibot/shared/profiles/useProfileList";
import { PastTest, SaveLine, StartSheet } from "../custom/parts";
import { ResultChart } from "../rules/ResultChart";
import { useFrame } from "../run";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { ConfirmSheet } from "../ui/ConfirmSheet";
import { Icon } from "../ui/Icon";
import { Screen } from "../ui/Screen";
import { T } from "../ui/Text";
import { RULES_BACK, useBuilderCaps, useSavedRule } from "./BuilderScreen";
import { NetWord, StepRows, Would } from "./Frame";
import { Cap, Card, Lined, Mark, Words } from "./Parts";

export function SavedRuleScreen() {
  const caps = useBuilderCaps(), r = useSavedRule();
  if (caps.wait || r.wait) return <Screen back={RULES_BACK}>{r.wait ?? caps.wait}</Screen>;
  return caps.data && r.p && <Saved key={r.id} caps={caps.data} p={r.p} gone={r.gone} />;
}

function Saved({ caps, p, gone }: { caps: Capabilities; p: ProfileDetail; gone: boolean }) {
  const t = useTheme(), all = useLists().data, l = useProfileList(), just = Number(useLocalSearchParams<{ saved?: string }>().saved), [start, setStart] = useState(false), [ask, setAsk] = useState<ProfileDetail["versions"][number] | null>(null), curve = useTestCurve(caps, p.id, p.version);
  const [left, setLeft] = useState(false);
  useDrafts(); // "Go on editing" while a change to it is unfinished
  const eff = effective(caps, p.settings), lists = asSaved(eff, all ?? [], !!all), words = lines(caps, eff, lists), draft = unfinished(caps, p), unused = notUsed(caps, p.settings);
  const mine = l.list.find((x) => x.id === p.id), side = l.besides(p.id), main = p.active_run_id !== null, over = runOver(useFrame()?.ctx.overview, p.active_run_id);
  const earlier = [...p.versions].sort((a, b) => b.version - a.version), open = (settings: Settings, step: "stocks" | "review", copy: boolean) => router.push(openSettings(p, settings, step, copy) as never);
  if (l.done) return <Screen back={RULES_BACK} title={p.name}><T accessibilityLiveRegion="polite">{l.done}</T></Screen>;
  if (gone && !left) setLeft(true); // a read that fails later does not bring it back
  if (gone || left) return <Screen back={RULES_BACK} title={p.name}><T accessibilityRole="alert">{RULE_GONE}</T></Screen>;
  return (
    <Screen back={RULES_BACK} title={p.name} testID="saved-rule">
      {just === p.version && <SaveLine state={{ kind: "saved", version: just, changed: true }} tests={hasTest(caps) ? testOn(caps, eff) : undefined} />}
      <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: t.space[3], rowGap: t.space[1] }}><T size="sm" tone="text2">{`${ownRuleNow(main, side, over)} · version ${p.version}`}</T><NetWord off={netsOff(caps, eff).length} /></View>
      {unused && <T size="sm" tone="text2">{unused}</T>}
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[2] }}>
        {!main && <Button primary icon={<Icon d={ICONS.play} size={18} color={t.c.onMain} />} label="Start on paper" onPress={() => setStart(true)} style={{ flexGrow: 1, flexBasis: 180 }} />}
        <Button label={draft ? "Go on editing" : "Edit"} onPress={() => router.push(editPath(p.id) as never)} style={{ flexGrow: 1, flexBasis: 110 }} />
        <Button label="Copy" onPress={() => open(p.settings, "stocks", true)} style={{ flexGrow: 1, flexBasis: 110 }} />
      </View>
      <PastTest caps={caps} id={p.id} version={p.version} eff={eff} />
      {curve && <Card title={CURVE_TITLE}><ResultChart series={curve} /></Card>}
      <Card title="What this rule does"><StepRows words={words} /></Card>
      <Would eff={eff} lists={lists} hold />
      <Card title="Earlier versions">
        {earlier.length ? <Lined pad={t.space[2]}>{earlier.map((v, i) => (
          <View key={v.version} style={{ flexDirection: "row", alignItems: "center", gap: t.space[3] }}><Mark d={ICONS.doc} />
            <View accessible style={{ flex: 1 }}><Words title={`Version ${v.version}${v.version === p.version ? ", now" : ""}`} sub={`${dateWord(v.created_at)}, ${clock(v.created_at)} · ${versionWords(caps, v.settings, earlier[i + 1]?.settings ?? null, all ?? [])}`} /></View>
            {v.version !== p.version && <Button small text="md" label="Go back" accessibilityLabel={`Go back to version ${v.version}`} onPress={() => (draft ? setAsk(v) : open(v.settings, "review", false))} />}</View>))}</Lined>
          : <T tone="text2">{`Version ${p.version} is the only one.`}</T>}
      </Card>
      <Button full kind="danger" label="Delete rule" disabled={!mine || main || side !== false} onPress={() => { if (mine) { l.open(mine); l.ask(); } }} />
      {(main || side) && <Cap>{main ? "Your main run uses it. You can delete it once that run has ended." : "A side run uses it. Stop that side run first."}</Cap>}
      <StartSheet id={p.id} rule={String(eff.rule)} note={startNote(p.version, !!draft)} open={start} onClose={() => setStart(false)} />
      <ConfirmSheet open={!!ask} onClose={() => setAsk(null)} title={GO_BACK.title(ask?.version ?? 0)} confirm={GO_BACK.go} busyLabel={GO_BACK.go} cancel={GO_BACK.keep} busy={false} error={null} onConfirm={() => { const v = ask; setAsk(null); if (v) open(v.settings, "review", false); }}>
        <T>{GO_BACK.text}</T>
      </ConfirmSheet>
      <ConfirmSheet open={!!l.p && l.asking} onClose={l.close} title={DELETE_WORDS.title(p.name)} confirm="Delete rule" busyLabel={DELETE_WORDS.busy} cancel={DELETE_WORDS.keep} busy={l.busy} disabled={!!l.why} error={l.error} onConfirm={l.remove}>
        <T>Its past runs and results stay. The rule itself cannot be brought back.</T>
      </ConfirmSheet>
    </Screen>
  );
}
