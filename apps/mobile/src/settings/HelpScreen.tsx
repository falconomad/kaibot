// Help (the web's pages/HowItDecides.tsx): how kaibo decides as seven marks on one path, in the web's own words
// (lib/helpwords.ts); a tap opens the full text. What it says about stop orders is read from the book, never a fixed fact.
import { QueryClientContext } from "@tanstack/react-query";
import { useContext, useState } from "react";
import { View } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { HELP_FOOT, HELP_LEAD, LOOK, WORDS, newsMode, steps } from "@kaibot/shared/helpwords";
import type { Health } from "@kaibot/shared/types";
import { UNKNOWN_STOPS } from "@kaibot/shared/stopfacts";
import { TILE_ICON } from "@kaibot/shared/tileicons";
import { useRunCtx } from "../run";
import { useTheme } from "../theme";
import { ListCard, ListLoading, ListRow, Note, SectionHead } from "../ui/Cards";
import { Icon } from "../ui/Icon";
import { Press } from "../ui/Press";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { flat } from "../ui/platform";

const MARK = 44;
export function HelpScreen() {
  const t = useTheme(), { stops = UNKNOWN_STOPS, filling } = useRunCtx(), news = newsMode(useContext(QueryClientContext)?.getQueryData<Health>(["health"])?.events), all = steps(stops, news), [open, setOpen] = useState<number | "words" | null>(null), [last, setLast] = useState(open);
  if (open !== null && open !== last) setLast(open); // the words stay while the sheet leaves
  const step = typeof last === "number" ? all[last] : null;
  return (
    <Screen anchor="more" title="Help" back={{ label: "More", to: "/more" }} tabs={false} testID="help">
      <T tone="text2" style={{ marginTop: -t.space[2] }}>{HELP_LEAD}</T>
      {filling ? <ListLoading rows={7} label={`Loading: ${HELP_LEAD}`} /> : <View accessibilityRole="list" accessibilityLabel={HELP_LEAD} style={[flat, { backgroundColor: t.c.surface, borderWidth: 1, borderColor: t.c.line, borderRadius: 20, overflow: "hidden", paddingVertical: t.space[2] }]}>
        {all.map((s, i) => { const [tone, icon] = LOOK[i], k = t.tone(tone); return (
          <Press key={s.h} scale={0.985} onPress={() => setOpen(i)} accessibilityLabel={`${s.h}. ${s.s}`} accessibilityHint="Opens the full text" style={{ flexDirection: "row", gap: t.space[3], paddingHorizontal: t.space[4] }}>
            <View style={{ width: MARK, alignItems: "center" }}>
              <View style={{ width: MARK, height: MARK, marginTop: t.space[2], borderRadius: MARK / 2, borderWidth: 1, borderColor: k.l, backgroundColor: k.t, alignItems: "center", justifyContent: "center" }}><Icon d={TILE_ICON[icon]} size={20} color={k.c} /></View>
              {i < all.length - 1 && <View style={{ flex: 1, width: 2, minHeight: 10, marginTop: 2, marginBottom: 2 - t.space[2], backgroundColor: t.c.ruleStrong }} />}
            </View>
            <View style={{ flex: 1, minWidth: 0, minHeight: MARK, justifyContent: "center", paddingVertical: t.space[2] }}><T size="sm" weight="600">{s.h}</T><T size="cap" tone="text2">{s.s}</T></View>
          </Press>); })}
      </View>}
      <SectionHead>More</SectionHead>
      <ListCard>
        <ListRow icon="book" tone="blue" title="The words" sub={`What ${NAME}'s terms mean`} onPress={() => setOpen("words")} />
        <ListRow icon="sliders" tone="violet" title="The rule it runs" sub="What it buys and when it sells" to="/rule" />
        <ListRow icon="clock" tone="cyan" title="What it did today" sub="Activity" to="/activity?symbol=" />
        <ListRow icon="safety" tone="green" title="Whether it is running and safe" sub="Safety" to="/safety" />
      </ListCard>
      <Note>{HELP_FOOT}</Note>
      <Sheet open={open !== null} onClose={() => setOpen(null)} title={last === "words" ? "The words" : step?.h ?? ""}>
        {last === "words" ? WORDS.map(([w, x]) => <T key={w}><T weight="600">{w}</T><T tone="text2">{` ${x}`}</T></T>) : step?.p.map((x) => <T key={x}>{x}</T>)}
      </Sheet>
    </Screen>
  );
}
