// What stands around the steps (the web's profiles/builder/Frame.tsx): the safety nets' state, all twelve steps, every step in
// one sentence, and the example of what the rule would pick.
import type { ReactNode } from "react";
import { View } from "react-native";
import { FIRST, example, exampleFoot, exampleHead } from "@kaibot/shared/profiles/builder/example";
import { ICONS, type Line, PARTS, STEPS, type StepId } from "@kaibot/shared/profiles/builder/model";
import { netWord } from "@kaibot/shared/profiles/builder/words";
import type { Settings } from "@kaibot/shared/profiles/custom/contract";
import { ICON } from "@kaibot/shared/profiles/custom/iconpaths";
import type { ListRef } from "@kaibot/shared/profiles/custom/universe";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Icon } from "../ui/Icon";
import { Press } from "../ui/Press";
import { T } from "../ui/Text";
import { Cap, Card, Lined, Mark, Wall, Words, stepHue } from "./Parts";

type Lines = Record<StepId, Line>;
export function NetWord({ off }: { off: number }) {
  const t = useTheme(), c = off ? t.c.warnText : t.c.gain;
  return <View accessible accessibilityLiveRegion="polite" style={{ flexDirection: "row", alignItems: "center", gap: t.space[2], flexShrink: 1 }}><Icon d={off ? ICON.shieldoff : ICONS.safety} size={17} color={c} /><T size="cap" weight="600" style={{ color: c, flexShrink: 1 }}>{netWord(off)}</T></View>;
}
export function Part({ name, children }: { name: string; children: ReactNode }) {
  const t = useTheme();
  return <View style={{ gap: t.space[2] }}><T weight="600" accessibilityRole="header">{name}</T>{children}</View>;
}
export function AllSteps({ words, at, go }: { words: Lines; at: number; go: (i: number) => void }) {
  const t = useTheme();
  return <>{PARTS.map((p) => (
    <Part key={p.name} name={p.name}><View style={{ paddingHorizontal: t.space[4], borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.card, backgroundColor: t.c.surface }}><Lined>{STEPS.slice(p.from, p.to).map((s, j) => (
      <Press key={s.id} scale={0.99} onPress={() => go(p.from + j)} accessibilityLabel={`${s.name}. ${words[s.id].short}`} accessibilityState={{ selected: p.from + j === at }} style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: 64 }}>
        <Mark d={s.icon} size={36} colour={stepHue(t, s.id)} /><Words title={s.name} sub={words[s.id].short} /><Icon d={ICONS.go} size={16} color={t.c.text3} /></Press>))}</Lined></View></Part>))}</>;
}
/** Every step but the last in one sentence; with `edit` each opens. */
export function StepRows({ words, edit }: { words: Lines; edit?: (i: number) => void }) {
  const t = useTheme();
  return <Lined pad={t.space[3]}>{STEPS.slice(0, 11).map((s, i) => (
    <View key={s.id} style={{ flexDirection: "row", alignItems: "flex-start", gap: t.space[3] }}><Mark d={s.icon} size={36} colour={stepHue(t, s.id)} /><View accessible style={{ flex: 1 }}><Words title={s.name} sub={words[s.id].long} /></View>
      {edit && <Button small label="Edit" text="md" accessibilityLabel={`Edit ${s.name}`} onPress={() => edit(i)} />}</View>))}</Lined>;
}
export function Would({ eff, lists, hold = false }: { eff: Settings; lists: ListRef[]; hold?: boolean }) {
  const x = example(eff, lists, hold);
  if (!x.symbols.length) return null;
  return <Card title={exampleHead(hold ? "Could hold" : "What it would pick", x.n)}><Wall symbols={x.symbols.slice(0, FIRST)} /><Cap>{exampleFoot(x.n)}</Cap></Card>;
}
