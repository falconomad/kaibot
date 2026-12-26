// The start of a run (the web's profiles/StartFooter.tsx; words and rules: profiles/startview.ts): the pot, Side or Main
// run when both are possible or one is in progress, what a main run sells and ends, the button, which names what is sent. While it is being sent the button is busy,
// and the sheet around it does not close.
import { Stack } from "expo-router";
import { View } from "react-native";
import { POT_RANGE, clampPot, potText, smallPot, startView, typedPot, useRole } from "@kaibot/shared/profiles/startview";
import type { ProfileStart, RunRole, StartIntent } from "@kaibot/shared/profiles/useStart";
import { useOnce } from "../once";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { Press } from "../ui/Press";
import { StepButton } from "../ui/Slider";
import { groove } from "../ui/soft";
import { T } from "../ui/Text";
import { NoteBox } from "./NoteBox";
import { buzz, useBackCloses } from "../ui/platform";

export function PotField({ amount, setAmount }: { amount: number | null; setAmount: (n: number | null) => void }) {
  const t = useTheme();
  return (
    <View style={{ gap: t.space[1] }}>
      <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "baseline", justifyContent: "space-between", columnGap: t.space[3] }}><T weight="600">Pot</T><T size="cap" tone="text2">{POT_RANGE}</T></View>
      <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2] }}>
        <StepButton by={-1} label="Less" disabled={amount !== null && amount <= 1000} onPress={() => setAmount(clampPot((amount ?? 0) - 500))} />
        <View style={{ flex: 1 }}><Field hideLabel label={`Pot, ${POT_RANGE}`} value={potText(amount)} keyboardType="number-pad" returnKeyType="done" selectTextOnFocus testID="pot"
          onChangeText={(x) => setAmount(typedPot(x))} style={{ textAlign: "center" }} /></View>
        <StepButton by={1} label="More" disabled={amount !== null && amount >= 100000} onPress={() => setAmount(clampPot((amount ?? 0) + 500))} />
      </View>
    </View>
  );
}
/** Two halves of one pill; an unavailable half stays readable and says so. */
export function RolePick({ role, setRole, sideLive }: { role: RunRole | null; setRole: (r: RunRole) => void; sideLive: boolean }) {
  const t = useTheme();
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel="Where it runs" style={groove(t)}>
      {([["side", "Side run"], ["main", "Main run"]] as const).map(([k, text]) => { const on = role === k, off = k === "side" && !sideLive; return (
        <Press key={k} face={on ? "thumb" : undefined} accessibilityRole="radio" accessibilityLabel={text} disabled={off} accessibilityState={{ checked: on, selected: on, disabled: off }} onPress={() => { if (!on) { buzz("tick"); setRole(k); } }}
          style={{ flex: 1, minHeight: t.size.tap, borderRadius: t.radius.pill, alignItems: "center", justifyContent: "center" }}>
          <T size="sm" weight="600" style={{ color: on ? t.c.text : t.c.text2 }}>{text}</T></Press>); })}
    </View>
  );
}
export function StartFooter({ s, intent, disabled = false, note, rule = null }: { s: ProfileStart; intent: Omit<StartIntent, "amount" | "role">; disabled?: boolean; note?: string | null; /** a Custom profile's rule */ rule?: string | null }) {
  const t = useTheme(), [role, setRole] = useRole(s), v = startView(s, role, disabled, intent.settings.market_filter === false, intent.kind === "custom" ? rule : "trend_momentum"), once = useOnce(), small = smallPot(s.amount, intent);
  // no way back while the start is on its way: the owner would leave without knowing whether a run began
  useBackCloses(s.start.isPending, () => {}, true);
  return (
    <View style={{ gap: t.space[3] }}>
      <Stack.Screen options={{ gestureEnabled: !s.start.isPending }} />
      <PotField amount={s.amount} setAmount={s.setAmount} />
      {small && <T size="cap" tone="text2">{small}</T>}
      {v.choice && <RolePick role={role} setRole={setRole} sideLive={s.sideLive} />}
      {v.side && <T size="cap" tone="text3">{v.side}</T>}
      {v.unsure && <T size="cap" tone="text3" accessibilityLiveRegion="polite">{v.unsure.text}</T>}
      {v.unsure?.again && <Button full label="Try again" onPress={() => { void s.runs.refetch(); }} />}
      {v.warn && <NoteBox tone="loss"><T weight="600" size="sm">{v.warn[0]}</T>{v.warn[1]}</NoteBox>}
      {v.retired && <NoteBox tone="warn">{v.retired}</NoteBox>}
      {v.waiting && <NoteBox tone="warn"><T weight="600" size="sm">{v.waiting[0]}</T>{v.waiting[1]}</NoteBox>}
      {v.error && <T size="sm" tone="down" accessibilityRole="alert">{v.error}</T>}
      <Button full kind={v.replacing ? "destructive" : "primary"} label={v.button} disabled={v.blocked} busy={s.start.isPending} testID="start-run"
        onPress={() => { const amount = s.amount; if (amount !== null && role && !s.start.isPending) once(() => s.start.mutateAsync({ ...intent, amount, role })); }} />
      {v.needPot && <T size="cap" tone="text3">{v.needPot}</T>}
      {note ? <T size="cap" tone="text3">{note}</T> : null}
      {v.when && <T size="cap" tone="text3">{v.when}</T>}
    </View>
  );
}
