// Help (the web's pages/HowItDecides.tsx): how kaibo decides, in the web's own words (lib/helpwords.ts); what it says
// about stop orders is read from the book, never written as a fixed fact.
import { useRouter } from "expo-router";
import { View } from "react-native";
import { HELP_FOOT, HELP_LEAD, LOOK, STRIP, WORDS, steps } from "@kaibot/shared/helpwords";
import { UNKNOWN_STOPS } from "@kaibot/shared/stopfacts";
import { useRunCtx } from "../run";
import { useTheme } from "../theme";
import { FillCard } from "../ui/Card";
import { Press } from "../ui/Press";
import { Screen } from "../ui/Screen";
import { T } from "../ui/Text";
import { CardHead } from "../ui/Tile";

export function HelpScreen() {
  const t = useTheme(), router = useRouter(), { stops = UNKNOWN_STOPS } = useRunCtx();
  const Go = (before: string, label: string, after: string, to: string) => (
    <Press scale={0.99} accessibilityRole="link" accessibilityLabel={`${before}${label}${after}`} onPress={() => router.navigate(to as never)} style={{ minHeight: t.size.tap, justifyContent: "center" }}>
      <T size="sm" tone="text2">{before}<T size="sm" tone="accent" style={{ textDecorationLine: "underline" }}>{label}</T>{after}</T></Press>);
  return (
    <Screen anchor="more" title="Help" testID="help">
      <T tone="text2">{HELP_LEAD}</T>
      <View accessibilityRole="list" accessibilityLabel="In five steps" style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[2] }}>
        {STRIP.map((x, i) => (
          <View key={x} accessible style={{ flexGrow: 1, flexBasis: 140, padding: t.space[3], borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.row, backgroundColor: t.c.surface }}>
            <T size="sm" weight="600"><T size="sm" weight="600" style={{ color: t.c.seaText }}>{`${i + 1} `}</T>{x}</T>
          </View>))}
      </View>
      {steps(stops).map((s, i) => { const [tone, icon] = LOOK[i % LOOK.length]; return (
        <FillCard key={s.h} tone={tone}><CardHead icon={icon} tone={tone}>{s.h}</CardHead>{s.p.map((x) => <T key={x}>{x}</T>)}</FillCard>); })}
      <FillCard tone="violet"><CardHead icon="book" tone="violet">The words</CardHead>{WORDS.map(([w, x]) => <T key={w}><T weight="600">{w}</T><T tone="text2">{` ${x}`}</T></T>)}</FillCard>
      <T size="sm" tone="text2">{HELP_FOOT}</T>
      <View>{Go("What it did today is on ", "Activity", ";", "/activity")}{Go("whether it is running and safe is on ", "Safety", ".", "/safety")}</View>
    </Screen>
  );
}
