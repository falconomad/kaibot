// The Custom wizard (the web's profiles/custom/Wizard.tsx): six steps on one draft (useCustom.ts). Next is always allowed:
// every value starts at kaibo default's. Android's back goes one step back; the edge swipe leaves only from step 1, so a
// swipe on a slider never throws the draft away. While it is being saved nothing leaves the page.
import { useQueryClient } from "@tanstack/react-query";
import { Stack, useRouter } from "expo-router";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { type ScrollViewInstance, View, useWindowDimensions } from "react-native";
import Animated, { FadeInLeft, FadeInRight } from "react-native-reanimated";
import type { Capabilities, ProfileDetail, ProfileField, SaveResult } from "@kaibot/shared/profiles/custom/contract";
import { ICON } from "@kaibot/shared/profiles/custom/iconpaths";
import { GROUPS, STEPS, fieldMap, label, risk, summaryParts } from "@kaibot/shared/profiles/custom/model";
import { type RowCtx, SOON } from "@kaibot/shared/profiles/custom/rowstate";
import { count, fromSettings, pickedSectors, tapSector, toSettings, waysOpen } from "@kaibot/shared/profiles/custom/universe";
import { profileKey, testedWords, universeLive, useCaps } from "@kaibot/shared/profiles/custom/useCaps";
import { useCustom } from "@kaibot/shared/profiles/custom/useCustom";
import { TEST_KEY, hasTest, testOn } from "@kaibot/shared/profiles/custom/usePastTest";
import type { UniTab } from "@kaibot/shared/profiles/custom/useUniverse";
import { STEP_TITLE, WIZ, leftOut, stocksLine } from "@kaibot/shared/profiles/custom/wizardwords";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { Field } from "../ui/Field";
import { Icon } from "../ui/Icon";
import { Press } from "../ui/Press";
import { Screen } from "../ui/Screen";
import { ErrorState, Loading } from "../ui/States";
import { StepPath } from "../ui/StepPath";
import { T } from "../ui/Text";
import { useStill } from "../ui/motion";
import { useBackCloses } from "../ui/platform";
import { Missing, NetsConfirm, PastTestSwitch, SaveLine } from "./parts";
import { FallPic, NameDots, NetPin, NetsPic, PotAtMost, RankBand, SectorBubbles, TrendPic } from "./pics";
import { AlwaysOnList, RiskBox, SettingRow } from "./rows";
import { UniverseSheet } from "./UniverseSheet";

const STEP_ICON = [ICON.stocks, ICON.trend, ICON.sell, ICON.gauge, ICON.safety, ICON.check];
export function WizardScreen() {
  const caps = useCaps(), page = (x: ReactNode) => <Screen back="Cancel">{x}</Screen>;
  if (caps.isPending) return page(<Loading what="the settings" variant="detail" />);
  if (caps.isError) return page(<ErrorState what="The profile settings" error={caps.error} retry={() => void caps.refetch()} />);
  if (!caps.data) return page(<Missing />);
  return <Wizard caps={caps.data} />;
}
function Wizard({ caps }: { caps: Capabilities }) {
  const t = useTheme(), router = useRouter(), qc = useQueryClient(), still = useStill(), scroll = useRef<ScrollViewInstance>(null), tall = useWindowDimensions().height >= 740, k = t.profile("custom");
  const [step, setStep] = useState(0), [dir, setDir] = useState<"fwd" | "back" | null>(null), [name, setName] = useState("Custom"), [uni, setUni] = useState<UniTab | null>(null), [last, setLast] = useState<string | null>(null);
  const c = useCustom(caps, {}, { id: null, name, baseVersion: null, onSaved: (r: SaveResult) => {
    qc.setQueryData(profileKey(r.id), { ...r, versions: [] } satisfies ProfileDetail);
    router.replace({ pathname: "/profiles/custom/[id]", params: { id: String(r.id), saved: String(r.version) } });
  } });
  const end = STEPS.length - 1, busy = c.state.kind === "saving", live = universeLive(caps), ways = waysOpen(caps), map = fieldMap(caps);
  const go = (n: number) => { if (busy) return; const to = Math.max(0, Math.min(end, n)); setDir(to >= step ? "fwd" : "back"); setStep(to); };
  useEffect(() => { scroll.current?.scrollTo?.({ y: 0, animated: false }); }, [step]);
  useBackCloses(step > 0 || busy, () => go(step - 1), busy);
  const ctx: RowCtx = { caps, eff: c.eff, base: null, busy, errors: c.errors, set: (key, v) => { setLast(key); c.set(key, v); }, invalid: c.invalid, openUniverse: live ? () => setUni("S&P 500") : undefined };
  const rows = (keys: string[], first = true) => keys.map((x) => map.get(x)).filter((f): f is ProfileField => !!f).map((f, i) => <SettingRow key={f.key} f={f} ctx={ctx} first={first && !i} colour={k.hue} />);
  const say = (x: ReactNode) => <Card style={{ paddingTop: t.space[1], paddingBottom: t.space[3], borderRadius: t.radius.row }}>{x}</Card>;
  const u = fromSettings(c.eff), n = count(u, []), tests = testOn(caps, c.eff), nameBad = c.state.kind === "refused" && c.state.key === "name";
  let body: ReactNode, sticky: ReactNode = null, lead: ReactNode = null;
  if (step === 0) {
    const words = stocksLine(u, live), way = (icon: string, title: string, sub: string | null, line: string, ink: string, off: boolean, tab: UniTab) => (
      <Press key={title} disabled={off} onPress={() => setUni(tab)} accessibilityLabel={sub ? `${title}. ${sub}` : title} style={{ flex: 1, gap: t.space[2], padding: t.space[3], borderWidth: 1, borderColor: line, borderRadius: t.radius.row, backgroundColor: t.c.surface }}><Icon d={icon} size={22} color={ink} /><T size="sm" weight="600">{title}</T>{sub && <T size="cap" tone="text2">{sub}</T>}</Press>);
    body = <>
      <T size="xl" accessibilityLiveRegion="polite">{n}<T size="xl" weight="400">{n === 1 ? " stock" : " stocks"}</T></T>
      <T size="sm"><T size="sm" weight="600">{words[0]}</T><T size="sm" tone="text2">{` ${words[1]}`}</T></T>
      <View style={{ opacity: live ? 1 : 0.6 }}><SectorBubbles picked={pickedSectors(u)} exclude={u.exclude} disabled={!live || !ways.sectors || busy} onTap={(code) => c.setMany(toSettings(tapSector(u, code)))} /></View>
      {n === 0 && <RiskBox><T size="sm" weight="600" tone="amber">{WIZ.none[0]}</T>{WIZ.none[1]}</RiskBox>}
      <View style={{ flexDirection: "row", gap: t.space[3] }}>
        {way(ICON.list, WIZ.list, live && !(ways.list || ways.picked) ? SOON : null, t.tone("violet").l, t.c.ai, !live || busy || !(ways.list || ways.picked), ways.list ? "My lists" : "Pick stocks")}
        {way(ICON.x, WIZ.out, leftOut(u), t.hue("XLI").hl, t.hue("XLI").h, !live || busy || !ways.exclude, "Exclude")}</View>
      <T size="cap" tone="text2">{WIZ.filters}</T></>;
  } else if (step === 1) {
    body = <>{rows(["rule"])}{say(<><RankBand eff={c.eff} n={n || 1} />{rows(["enter_top_pct", "exit_top_pct"], false)}</>)}
      {say(<>{rows(["max_names"])}<NameDots names={typeof c.eff.max_names === "number" ? c.eff.max_names : 30} />{rows(["atr_risk_pct", "schedule"], false)}</>)}{say(rows(["market_filter"]))}</>;
  } else if (step === 2) {
    body = <>{say(<><FallPic end={typeof c.eff.run_end_pct === "number" ? c.eff.run_end_pct : null} />{rows(["run_end_pct"], false)}</>)}{say(<><TrendPic on={c.eff.trend_exit !== false} />{rows(["trend_exit"], false)}</>)}</>;
  } else if (step === 3) { sticky = <PotAtMost eff={c.eff} last={last} />; body = say(rows(GROUPS[3].keys));
  } else if (step === 4) {
    sticky = <NetsPic eff={c.eff} />; lead = <T tone="text2">{WIZ.nets}</T>;
    body = <>{say(rows(GROUPS[4].keys))}<View style={{ gap: t.space[2], padding: t.space[4], borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.card, backgroundColor: t.c.bg }}><T weight="600" accessibilityRole="header">{WIZ.always}</T><T tone="text2">{WIZ.alwaysText}</T><AlwaysOnList items={caps.always_on} /></View></>;
  } else body = <>
    <View accessible style={{ paddingVertical: t.space[3], paddingHorizontal: t.space[4], borderWidth: 1, borderColor: k.line, borderRadius: t.radius.row, backgroundColor: t.c.surface }}><SummaryText caps={caps} c={c} /></View>
    {c.offFields.length ? (
      <View style={{ gap: t.space[2], padding: t.space[4], borderWidth: 1, borderColor: t.c.warnLine, borderRadius: t.radius.row, backgroundColor: t.c.warnTint }}><T weight="600" tone="amber">{`Safety nets off: ${c.offFields.length}`}</T>
        {c.offFields.map((f) => <View key={f.key} accessible style={{ flexDirection: "row", gap: t.space[2] }}><Icon d={ICON.shieldoff} size={20} color={t.c.warnText} /><View style={{ flex: 1 }}><T weight="600">{label(f)}</T><T size="cap" tone="text2">{risk(f)}</T></View></View>)}
        <Button small label={WIZ.look} onPress={() => go(4)} /></View>
    ) : <View accessible style={{ flexDirection: "row", alignItems: "center", gap: t.space[2], paddingVertical: t.space[3], paddingHorizontal: t.space[4], borderWidth: 1, borderColor: t.c.gainLine, borderRadius: t.radius.row, backgroundColor: t.c.gainTint }}><Icon d={ICON.safety} size={22} color={t.c.gain} /><T weight="600">{WIZ.allOn}</T></View>}
    <Field label="Name" value={name} maxLength={40} editable={!busy} onChangeText={setName} error={nameBad && c.state.kind === "refused" ? c.state.text : null} returnKeyType="done" />
    {hasTest(caps) && <PastTestSwitch on={tests} busy={busy} onChange={(v) => c.set(TEST_KEY, v)} />}
    <T size="cap" tone="text2">{`${testedWords(tests)} ${WIZ.next}`}</T>{!nameBad && <SaveLine state={c.state} />}
  </>;
  // on a short screen the picture would leave no room for its controls: it scrolls with them
  if (sticky && !tall) { body = <>{sticky}{body}</>; sticky = null; }
  const slide = dir && !still ? (dir === "fwd" ? FadeInRight : FadeInLeft).duration(t.duration.move) : undefined, moved = <Animated.View key={step} entering={slide} style={{ gap: t.space[3] }}>{body}</Animated.View>;
  return (
    <>
      <Stack.Screen options={{ gestureEnabled: step === 0 && !busy }} />
      <Screen anchor="more" tabs scrollRef={scroll} testID="wizard" sticky={sticky} after={sticky ? moved : undefined} footer={
        <View style={{ gap: t.space[2] }}>
          {c.blocked && step === end && <T size="sm" tone="down" accessibilityRole="alert">{`Fix the values marked in red first: ${Object.values(c.errors).join(" ")}`}</T>}
          <View style={{ flexDirection: "row", gap: t.space[3] }}>
            <Button label="Back" disabled={busy} onPress={() => { if (step) go(step - 1); else if (router.canGoBack()) router.back(); else router.replace("/start"); }} style={{ flex: 1 }} />
            {step < end ? <Button primary label={`Next: ${STEPS[step + 1]}`} onPress={() => go(step + 1)} style={{ flex: 2 }} /> : <Button primary testID="save" label={busy ? "Saving…" : tests ? "Save and test" : "Save"} busy={busy} disabled={c.blocked || !name.trim()} onPress={c.save} style={{ flex: 2 }} />}
          </View></View>}>
        <View style={{ gap: t.space[1], paddingBottom: t.space[2], borderBottomWidth: 1, borderBottomColor: t.c.line }}>
          <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", minHeight: t.size.tap }}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[1], paddingHorizontal: t.space[2], paddingVertical: 2, borderRadius: t.radius.pill, borderWidth: 1, borderColor: k.line, backgroundColor: k.tint }}><Icon d={ICON.wrench} size={14} color={k.hue} /><T size="cap" weight="600" style={{ color: k.hue }}>{WIZ.tag}</T></View>
            {step < end && <Button kind="link" label={WIZ.skip} onPress={() => go(end)} />}</View>
          <StepPath line={k.hue} at={step} go={go} steps={STEPS.map((s, i) => ({ label: `${s}${i < step ? ", done" : ""}`, icon: STEP_ICON[i], hue: { h: k.hue, ht: k.tint, hl: k.line }, done: i < step }))} />
          <NetPin caps={caps} eff={c.eff} />
        </View>
        <T size="cap" tone="text2" style={{ marginBottom: -t.space[2] }}>{`Step ${step + 1} of ${STEPS.length} · ${STEPS[step]}`}</T>
        <T size="xl" accessibilityRole="header" accessibilityLiveRegion="polite">{STEP_TITLE[step]}</T>
        {lead}{!sticky && moved}
      </Screen>
      <UniverseSheet c={c} caps={caps} tab={uni} onClose={() => setUni(null)} />
      <NetsConfirm c={c} />
    </>
  );
}
const PHRASE: Record<string, string> = { gold: "XLP", orange: "XLI", pink: "XLV", cyan: "XLB" };
/** What this run does, each choice in its colour (model.summaryParts). */
export function SummaryText({ caps, c }: { caps: Capabilities; c: ReturnType<typeof useCustom> }) {
  const t = useTheme(), of = (h: string) => (h === "violet" ? { h: t.c.ai, ht: t.tone("violet").t } : h === "blue" ? { h: t.c.seaInk, ht: t.c.seaTint } : h === "teal" ? { h: t.c.pGuided, ht: t.c.pGuidedTint } : t.hue(PHRASE[h] ?? "other"));
  return <T style={{ lineHeight: 30 }}>{summaryParts(caps, c.eff).map((p, i) => { if (!p.hue && !p.bad) return p.t; const k = p.bad ? { h: t.c.warnText, ht: t.c.warnTint } : of(p.hue!); return <T key={i} weight="600" style={{ color: k.h, backgroundColor: k.ht, lineHeight: 30 }}>{p.t}</T>; })}</T>;
}
