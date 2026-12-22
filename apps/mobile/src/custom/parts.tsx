// What the Custom wizard and dashboard share (the web's parts.tsx, PastTest.tsx, TypedConfirm.tsx, StartCustom.tsx).
import { useRouter } from "expo-router";
import { View } from "react-native";
import { CONFIRM_LABELS, confirmView } from "@kaibot/shared/profiles/custom/confirm";
import type { Capabilities } from "@kaibot/shared/profiles/custom/contract";
import { ICON } from "@kaibot/shared/profiles/custom/iconpaths";
import { CONFIRM_WORDS, label, risk } from "@kaibot/shared/profiles/custom/model";
import { MISSING, saveText } from "@kaibot/shared/profiles/custom/useCaps";
import type { SaveState, useCustom } from "@kaibot/shared/profiles/custom/useCustom";
import { TEST_SWITCH, usePastTest } from "@kaibot/shared/profiles/custom/usePastTest";
import { startNote } from "@kaibot/shared/profiles/custom/wizardwords";
import { useProfileStart } from "@kaibot/shared/profiles/useStart";
import { StartFooter } from "../profiles/StartFooter";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { TypedConfirm } from "../ui/ConfirmSheet";
import { T } from "../ui/Text";
import { IconChip } from "../ui/Tile";
import { Toggle } from "../ui/Toggle";
import { RiskBox } from "./rows";

type Custom = ReturnType<typeof useCustom>;
export const Missing = () => <Card><T weight="600">{MISSING}</T></Card>;
export function SaveLine({ state, tests }: { state: SaveState; tests?: boolean }) {
  const t = useTheme(), s = saveText(state, tests);
  if (!s) return null;
  return s.bad ? <T size="sm" tone="down" accessibilityRole="alert">{s.text}</T>
    : <View accessible accessibilityLiveRegion="polite" style={{ paddingVertical: t.space[3], paddingHorizontal: t.space[4], borderWidth: 1, borderColor: t.c.seaLine, borderRadius: t.radius.row, backgroundColor: t.c.seaTint }}><T size="sm">{s.text}</T></View>;
}
export function NetsOff({ c }: { c: Custom }) {
  const t = useTheme();
  if (!c.offFields.length) return <T>Every safety net is on.</T>;
  return <View style={{ gap: t.space[1] }}><T weight="600" tone="amber">{`Safety nets off: ${c.offFields.length}`}</T>{c.offFields.map((f) => <T key={f.key} style={{ paddingLeft: t.space[3] }}>{`• ${label(f)}`}</T>)}</View>;
}
export function PastTestSwitch({ on, onChange, busy }: { on: boolean; onChange: (v: boolean) => void; busy: boolean }) {
  const t = useTheme();
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3] }}>
      <IconChip icon={ICON.trend} tinted />
      <View style={{ flex: 1, gap: 2 }} accessibilityElementsHidden importantForAccessibility="no-hide-descendants"><T weight="600">{TEST_SWITCH.name}</T><T size="cap" tone="text2">{TEST_SWITCH.text}</T></View>
      <Toggle on={on} name={`${TEST_SWITCH.name}. ${TEST_SWITCH.text}`} disabled={busy} onChange={onChange} />
    </View>
  );
}
/** What the optional test on past prices said. It blocks nothing. */
export function PastTest({ caps, id, version }: { caps: Capabilities; id: number; version: number }) {
  const t = useTheme(), w = usePastTest(caps, id, version);
  if (!w) return null;
  return (
    <View testID="past-test" style={{ flexDirection: "row", gap: t.space[3], padding: t.space[4], borderWidth: 1, borderColor: t.c.lineStrong, borderRadius: t.radius.row, backgroundColor: t.c.surface }}>
      <IconChip icon={ICON.trend} tinted />
      <View style={{ flex: 1, gap: t.space[1] }}>
        <View accessible accessibilityLiveRegion="polite"><T weight="600">{w.head}</T>{w.lines.map((l) => <T key={l} size="cap" tone="text2">{l}</T>)}</View>
        {w.left && <T size="cap" tone="text2">{w.left}</T>}
        {w.error && <T size="sm" tone="down" accessibilityRole="alert">{w.error}</T>}
        {w.canAsk && <Button small label={w.busy ? TEST_SWITCH.busy : TEST_SWITCH.ask} busy={w.busy} onPress={w.ask} />}
      </View>
    </View>
  );
}
/** Saving with a net off asks for the words "turn off", with what each net protects against. While it is being saved
 *  nothing closes it. */
export function NetsConfirm({ c }: { c: Custom }) {
  const busy = c.state.kind === "saving", v = confirmView("", c.offFields.length, busy);
  return (
    <TypedConfirm open={c.state.kind === "confirm" || (busy && c.off.length > 0)} onClose={c.cancel} title={v.title} words={CONFIRM_WORDS} confirm={v.button} keep={CONFIRM_LABELS.keep} onKeep={c.keepOn} busy={busy} onConfirm={c.confirm}>
      {c.offFields.map((f) => <RiskBox key={f.key}><T size="sm" weight="600">{label(f)}</T>{`\n${risk(f)}`}</RiskBox>)}
    </TypedConfirm>
  );
}
export function StartCustom({ id, name, version, dirty }: { id: number; name: string; version: number; dirty: boolean }) {
  const router = useRouter(), t = useTheme(), s = useProfileStart(() => router.replace("/"));
  return (
    <Card style={{ padding: t.space[5], gap: t.space[3] }}>
      <T weight="600" accessibilityRole="header">Start it on paper</T>
      <StartFooter s={s} label={`Start with ${name}`} intent={{ kind: "custom", settings: {}, profileId: id }} note={startNote(version, dirty)} />
    </Card>
  );
}
