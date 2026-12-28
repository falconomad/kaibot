// The single rule builder (the web's profiles/builder/Builder.tsx; its state: useBuilder.ts): twelve steps on one set of
// settings, at the web's own addresses.
//   /profiles/custom?d=<draft>&s=<step>   a new rule; the draft stays on this phone until it is saved
//   /profiles/custom/:id/edit?s=<step>    a saved rule; saving makes its next version
// Next is always allowed: every value starts at a safe figure. Android's back goes one step back, as the Back button does.
import { useQuery } from "@tanstack/react-query";
import { Redirect, router, useLocalSearchParams } from "expo-router";
import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { type ScrollViewInstance, View } from "react-native";
import { newKey } from "@kaibot/shared/intentkey";
import { editKey, finishedAs } from "@kaibot/shared/profiles/builder/drafts";
import { RULE_GONE, ruleGone } from "@kaibot/shared/profiles/errors";
import { ICONS, STEPS } from "@kaibot/shared/profiles/builder/model";
import { RULES_HOME, draftPath, savedPath } from "@kaibot/shared/profiles/builder/paths";
import { useBuilder, useBuilderCapsQuery } from "@kaibot/shared/profiles/builder/useBuilder";
import { SAVE_ENDS, afterSave } from "@kaibot/shared/profiles/builder/words";
import type { Capabilities, ProfileDetail } from "@kaibot/shared/profiles/custom/contract";
import { profilesRpc } from "@kaibot/shared/profiles/custom/profilesRpc";
import { profileKey, testedWords } from "@kaibot/shared/profiles/custom/useCaps";
import { Missing, NetsConfirm, SaveLine } from "../custom/parts";
import { toRules } from "../rules/nav";
import { say } from "../rules/parts";
import { useGate } from "../run";
import { useTheme } from "../theme";
import { Back } from "../ui/Back";
import { Button } from "../ui/Button";
import { Card as Plain } from "../ui/Card";
import { Field } from "../ui/Field";
import { Icon } from "../ui/Icon";
import { Screen } from "../ui/Screen";
import { Skeleton } from "../ui/Skeleton";
import { ErrorState } from "../ui/States";
import { T } from "../ui/Text";
import { useBackCloses, useWhenShown } from "../ui/platform";
import { AllSteps, NetWord, StepRows, Would } from "./Frame";
import { Cap, Card, HueOf, Rows, stepHue } from "./Parts";
import { AddSignal, BuyingStep, ChecksStep, LossStep, MarketStep, NetsOffCard, NetsStep, ProfitStep, SignalsStep, SizeStep, StopStep, TestStep } from "./Steps";
import { StocksStep } from "./Stocks";

export const RULES_BACK = { label: "Rules", to: RULES_HOME };
const Waits = ({ children }: { children: ReactNode }) => <Screen back={RULES_BACK}>{children}</Screen>;
/** The server's settings, or what stands in while there are none. */
export function useBuilderCaps(): { wait: ReactNode; data: null } | { wait: null; data: Capabilities } {
  const q = useBuilderCapsQuery();
  return q.data ? { wait: null, data: q.data } : { data: null, wait: q.pending ? <Skeleton what="the rule settings" /> : q.error ? <ErrorState what="The rule settings" error={q.error} retry={q.refetch} /> : <Missing /> };
}
/** A saved rule by the address's number: read, or what to show instead of it. `keep`: a read that fails again keeps what is
 *  on the screen (a save without an answer would lose its key with it, W10-2). */
export function useSavedRule(): { id: number; wait: ReactNode; p: null } | { id: number; wait: null; p: ProfileDetail; /** the server says it was deleted: what was read before is not a rule to start */ gone: boolean } {
  const id = Number(useLocalSearchParams<{ id: string }>().id), ok = Number.isInteger(id) && id > 0;
  const q = useQuery({ queryKey: profileKey(id), queryFn: () => profilesRpc.profile(id), enabled: ok });
  const none = (wait: ReactNode) => ({ id, wait, p: null });
  if (!ok) return none(<Plain><T accessibilityRole="alert">This rule does not exist.</T></Plain>);
  if (q.isPending) return none(<Skeleton variant="detail" what="the rule" />);
  if (ruleGone(q.error) && !q.data) return none(<Plain><T accessibilityRole="alert">{RULE_GONE}</T></Plain>);
  if (q.isError && !q.data) return none(<ErrorState what="The rule" error={q.error} retry={() => { void q.refetch(); }} />);
  if (!q.data) return none(<Missing />);
  if (q.data.kind !== "custom") return none(<Plain><T>{`${q.data.name} is not a rule of your own: its settings are set on its own page.`}</T></Plain>);
  return { id, wait: null, p: q.data, gone: ruleGone(q.error) };
}

/** A new rule, or an unfinished one: its draft is named in the address. */
export function NewBuilderScreen() {
  const { d } = useLocalSearchParams<{ d?: string }>(), caps = useBuilderCaps(), [fresh] = useState(newKey), rule = useMemo(() => (d ? finishedAs(d) : null), [d]); // looked up when it opens
  if (rule !== null) return <Redirect href={savedPath(rule) as never} />;
  if (!d) return <Redirect href={draftPath(fresh) as never} />;
  if (caps.wait) return <Waits>{caps.wait}</Waits>;
  return caps.data && <Builder key={d} caps={caps.data} draftKey={d} saved={null} />;
}
/** A saved rule. A draft of it from an older version stays, and the page says so. */
export function EditBuilderScreen() {
  const caps = useBuilderCaps(), r = useSavedRule();
  if (caps.wait || r.wait) return <Waits>{r.wait ?? caps.wait}</Waits>;
  return caps.data && r.p && <Builder key={r.id} caps={caps.data} draftKey={editKey(r.id)} saved={r.p} />;
}

function Builder({ caps, draftKey, saved: now }: { caps: Capabilities; draftKey: string; saved: ProfileDetail | null }) {
  const t = useTheme(), p = useLocalSearchParams<{ s?: string; add?: string }>(), top = useRef<ScrollViewInstance>(null);
  const x = useBuilder({ caps, draftKey, now, s: p.s ?? null, add: p.add ?? null, wide: false, move: (to) => router.setParams({ s: undefined, add: undefined, ...to }),
    // the pages it was opened from (New rule, the rule's own page) are left behind: back goes to Rules
    done: useWhenShown((r: { id: number; version: number }, mine: boolean) => router.dismissTo({ pathname: "/profiles/custom/[id]", params: { id: String(r.id), ...(mine ? { saved: String(r.version) } : {}) } })) });
  const { b, c, at, all, adding, step, last, go, busy } = x;
  const where = `${at}${adding}${all}`, was = useRef(where), title = x.title;
  useEffect(() => { if (was.current === where) return; was.current = where; top.current?.scrollTo({ y: 0, animated: false }); say(all || adding ? title : `Step ${at + 1} of ${STEPS.length}: ${title}`); }, [where, all, adding, at, title]);
  // without a run Rules leads to the start page: the one underneath, never a second one over the builder
  const none = useGate()?.kind === "none", rules = () => { if (none) router.dismissTo("/start"); else toRules(); };
  const leave = () => { if (now) router.dismissTo(savedPath(now.id) as never); else rules(); }, back = () => { if (all) x.toggleAll(); else if (!x.back()) leave(); };
  useBackCloses(true, back, busy);
  const body = all ? <AllSteps words={x.words} at={at} go={go} /> : adding ? <AddSignal b={b} done={() => go(1)} />
    : [<StocksStep key="0" b={b} />, <SignalsStep key="1" b={b} add={() => go(1, { add: "1" })} />, <ChecksStep key="2" b={b} />, <MarketStep key="3" b={b} />, <BuyingStep key="4" b={b} />, <SizeStep key="5" b={b} />,
      <StopStep key="6" b={b} />, <ProfitStep key="7" b={b} />, <LossStep key="8" b={b} />, <NetsStep key="9" b={b} />, <TestStep key="10" b={b} />][at] ?? (
      <>
        <Card><Field label="Name" value={x.name} maxLength={40} editable={!busy} error={x.nameBad && c.state.kind === "refused" ? c.state.text : null} onChangeText={x.rename} /></Card>
        {x.off > 0 && <NetsOffCard b={b} />}
        <Card><StepRows words={x.words} edit={go} /></Card>
        <Would eff={c.eff} lists={b.lists} />
        <Card><Rows b={b} keys={["notify_trades"]} /></Card>
        <Cap>{`${testedWords(x.tests)} ${afterSave(x.running)}`}</Cap>
        {x.ends && <T size="sm" tone="down" accessibilityRole="alert">{x.ends}</T>}
        {!x.nameBad && <SaveLine state={c.state} />}
        {x.fix && <T size="sm" tone="down" accessibilityRole="alert">{x.fix}</T>}
      </>);
  const foot = all ? undefined : (
    <View style={{ flexDirection: "row", gap: t.space[3] }}>
      <Button label="Back" disabled={busy} onPress={back} style={{ flex: 1, paddingHorizontal: t.space[2] }} />
      {last ? <Button kind={x.ends ? "destructive" : "primary"} label={busy ? "Saving…" : x.ends ? SAVE_ENDS : "Save rule"} busy={busy} disabled={x.cannotSave} onPress={c.save} testID="save" style={{ flex: 2, paddingHorizontal: t.space[2] }} />
        : <Button primary label={`Next: ${STEPS[at + 1].name}`} onPress={() => go(at + 1)} style={{ flex: 2, paddingHorizontal: t.space[2] }} />}
    </View>
  );
  return (
    <Screen tabs scrollRef={top} footer={foot} testID="builder">
      <View style={{ gap: t.space[2], paddingBottom: t.space[3], borderBottomWidth: 1, borderBottomColor: t.c.line }}>
        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: t.space[3] }}>
          <Button small icon={<Icon d={ICONS.list} size={17} color={t.c.text} />} label={all ? "All steps" : `Step ${at + 1} of ${STEPS.length}`} hint={all ? "Goes back to the step" : "Shows all steps"} onPress={x.toggleAll} style={{ paddingHorizontal: t.space[4] }} /><NetWord off={x.off} /></View>
        <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={{ flexDirection: "row", gap: 2 }}>{STEPS.map((y, i) => <View key={y.id} style={{ flex: 1, height: 5, borderRadius: 3, backgroundColor: i <= at ? t.c.pCustom : t.c.lineStrong }} />)}</View>
      </View>
      {all && <Back label={RULES_BACK.label} onPress={rules} />}
      <T size="xl" weight="600" accessibilityRole="header">{title}</T>
      {x.why && <T size="sm" tone="down" accessibilityRole="alert">{x.why}</T>}
      {x.notes.map((n) => <T key={n} size="sm" tone="text2" accessibilityLiveRegion="polite">{n}</T>)}
      {x.older && <View style={{ gap: t.space[2], alignItems: "flex-start" }}><T size="sm" accessibilityLiveRegion="polite">{x.older.text}</T><Button small text="md" label={x.older.label} disabled={busy} onPress={x.older.drop} /></View>}
      <HueOf key={where} value={stepHue(t, step.id)}>{body}{x.picks && !adding && <Would eff={c.eff} lists={b.lists} />}</HueOf>
      <NetsConfirm c={c} />
    </Screen>
  );
}
