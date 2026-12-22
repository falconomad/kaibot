// Start a paper run (the web's pages/Onboarding.tsx): the picker, kaibo default's sheet, Guided and Flexible in place,
// Custom's set-up on its own page. With no profiles on the server yet only kaibo default can start.
import { useRouter } from "expo-router";
import { useState } from "react";
import { View, useWindowDimensions } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { CARD, PICKER_WORDS } from "@kaibot/shared/profiles/cards";
import { KIND_ICON } from "@kaibot/shared/profiles/colour";
import { FILTER_ASK, consequences, elseText, filterLive, filterText, levelLabel, levelSettings, levelTitle, LEVEL_ORDER } from "@kaibot/shared/profiles/levels";
import type { ProfileKind } from "@kaibot/shared/profiles/types";
import { type ProfileStart, useProfileStart } from "@kaibot/shared/profiles/useStart";
import { LEVELS } from "@kaibot/shared/model";
import type { Level } from "@kaibot/shared/types";
import { useTheme } from "../theme";
import { Accordion } from "../ui/Accordion";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { Icon } from "../ui/Icon";
import { LevelGauge } from "../ui/LevelGauge";
import { Press } from "../ui/Press";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { ErrorState, Loading } from "../ui/States";
import { T } from "../ui/Text";
import { IconChip } from "../ui/Tile";
import { Toggle } from "../ui/Toggle";
import { buzz, useBackCloses } from "../ui/platform";
import { groupColours } from "./group";
import { NetRows } from "./NetRows";
import { ProfilePicker } from "./Picker";
import { RunBadge } from "./RunBadges";
import { StartFooter } from "./StartFooter";

const SHIELD = "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z";
export function StartScreen() {
  const router = useRouter(), s = useProfileStart(() => router.replace("/"));
  const [kind, setKind] = useState<ProfileKind>("default"), [sheet, setSheet] = useState(false), [page, setPage] = useState<"guided" | "flexible" | null>(null);
  const first = s.runs.data !== undefined && s.runs.data.length === 0, unavailable: Partial<Record<ProfileKind, string>> = {};
  if (!s.profilesLive) for (const k of ["guided", "flexible", "custom"] as const) unavailable[k] = PICKER_WORDS.soon;
  // Android's back leaves the level page for the cards, not the whole start; never while a start is being sent
  useBackCloses(page !== null || s.start.isPending, () => setPage(null), s.start.isPending);
  const next = () => { if (unavailable[kind]) return; if (kind === "default") setSheet(true); else if (kind === "custom") router.push("/profiles/custom"); else setPage(kind); };
  if (s.runs.isPending || s.caps.isPending) return <Screen anchor="start" header="plain"><Loading what="the profiles" variant="list" /></Screen>;
  if (s.runs.isError || s.caps.isError) return <Screen anchor="start" header="plain">{s.runs.isError ? <ErrorState what="Your runs" error={s.runs.error} retry={() => void s.runs.refetch()} /> : <ErrorState what="The profiles" error={s.caps.error} retry={() => void s.caps.refetch()} />}</Screen>;
  if (page) return <LevelScreen key={page} kind={page} s={s} back={() => { if (!s.start.isPending) setPage(null); }} />;
  return (
    <Screen anchor="start" header="plain" testID="picker" footer={<Button full primary label={kind === "custom" ? "Next: set it up" : "Next"} disabled={!!unavailable[kind]} onPress={next} />}>
      {!first && <Back label="Cancel" onPress={() => { if (router.canGoBack()) router.back(); else router.replace("/"); }} />}
      <T size="xl" weight="600" accessibilityRole="header">{first ? PICKER_WORDS.first : PICKER_WORDS.more}</T>
      <T tone="text2">{`${first ? `${PICKER_WORDS.more} ` : ""}${PICKER_WORDS.lead}`}</T>
      {!s.profilesLive && <T size="cap" tone="text3">{PICKER_WORDS.notLive}</T>}
      <ProfilePicker selected={kind} onSelect={setKind} unavailable={unavailable} label={PICKER_WORDS.more} />
      <DefaultSheet open={sheet} onClose={() => setSheet(false)} s={s} />
    </Screen>
  );
}
const Back = ({ label, onPress }: { label: string; onPress: () => void }) => { const t = useTheme(); return (
  <Press accessibilityRole="link" accessibilityLabel={label === "Cancel" ? label : `Back to ${label}`} onPress={onPress} style={{ flexDirection: "row", alignItems: "center", alignSelf: "flex-start", minHeight: t.size.tap, gap: 2 }}><Icon d="back" size={16} color={t.c.accentText} /><T size="sm" tone="accent">{label}</T></Press>); };

/** "kaibo does it all.": every setting and net, then the start. Without `s` it only explains. */
export function DefaultSheet({ open, onClose, s }: { open: boolean; onClose: () => void; s?: ProfileStart }) {
  // the start stays in sight, as on the web; on a short screen it comes after the list
  const tall = useWindowDimensions().height >= 740, start = s && <StartFooter s={s} label={`Start with ${CARD.default.title}`} intent={{ kind: "default", settings: {} }} />;
  return (
    <Sheet open={open} onClose={onClose} title={`${NAME} does it all.`} busy={s?.start.isPending} footer={tall ? start : undefined} testID="default-sheet">
      <T tone="text2">{`You choose the pot. ${NAME} chooses the stocks, buys, sells and watches itself. Every safety net is on and cannot be switched off in this profile.`}</T>
      <NetRows level="balanced" />
      {!tall && start}
    </Sheet>
  );
}
function LevelScreen({ kind, s, back }: { kind: "guided" | "flexible"; s: ProfileStart; back: () => void }) {
  const t = useTheme(), k = t.profile(kind), [level, setLevel] = useState<Level>("balanced"), [filterOn, setFilterOn] = useState(true), [asking, setAsking] = useState(false);
  const live = filterLive(s.caps.data), g = groupColours(t, filterOn ? "nets" : "off");
  return (
    <Screen anchor="start" header="plain" testID={`level-${kind}`}>
      <Back label="Profiles" onPress={back} />
      <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3] }}><T size="xl" weight="600" accessibilityRole="header" style={{ flex: 1 }}>How bold?</T>
        <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[2], paddingHorizontal: t.space[2], paddingVertical: 2, borderRadius: t.radius.tag, borderWidth: 1, borderColor: k.line, backgroundColor: `${t.c.paper}80` }}><IconChip icon={KIND_ICON[kind]} size="s" colors={{ c: k.hue, l: k.line }} /><T size="cap" weight="600" style={{ color: k.hue }}>{levelTitle(kind)}</T></View></View>
      <View style={{ gap: t.space[3], padding: t.space[5], borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.card, backgroundColor: t.c.surface }}>
        <LevelGauge level={level} onChange={setLevel} />
        <LevelDial level={level} onChange={setLevel} />
        <Consequences level={level} pot={s.amount} />
      </View>
      {kind === "flexible" && (
        <Card style={{ padding: t.space[5] }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3] }}>
            <IconChip icon={`${SHIELD} ${filterOn ? "M8.5 12 L11 14.5 L15.5 9.5" : "M4 4 L20 20"}`} colors={{ c: g.hue, l: g.line }} />
            <View style={{ flex: 1, gap: t.space[1] }} accessibilityElementsHidden importantForAccessibility="no-hide-descendants"><T weight="600">Market filter</T><T size="sm" tone="text2">{filterText(live, filterOn)}</T></View>
            <Toggle on={filterOn} name={`Market filter. ${filterText(live, filterOn)}`} disabled={!live} onChange={(on) => { if (on) setFilterOn(true); else setAsking(true); }} />
          </View>
          {!filterOn && <RunBadge kind="filter" />}
        </Card>
      )}
      <Accordion title={elseText(kind)} chip="green" d={`${SHIELD} M8.5 12 L11 14.5 L15.5 9.5`}><NetRows level={level} yours={kind === "flexible" ? ["market_filter"] : []} /></Accordion>
      <StartFooter s={s} label={levelLabel(kind, level, filterOn)} intent={{ kind, settings: levelSettings(kind, level, filterOn) }} />
      <Sheet open={asking} onClose={() => setAsking(false)} title={FILTER_ASK.title} footer={<><Button full primary label={FILTER_ASK.keep} onPress={() => setAsking(false)} /><Button full label={FILTER_ASK.off} onPress={() => { setFilterOn(false); setAsking(false); }} /></>}>
        <T>{FILTER_ASK.text(level)}</T>
      </Sheet>
    </Screen>
  );
}
export function LevelDial({ level, onChange }: { level: Level; onChange: (l: Level) => void }) {
  const t = useTheme();
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel="How bold" style={{ flexDirection: "row", gap: t.space[1], backgroundColor: t.c.surface, borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.pill, padding: t.space[1] }}>
      {LEVEL_ORDER.map((l) => <Press key={l} accessibilityRole="radio" accessibilityLabel={LEVELS[l].name} accessibilityState={{ checked: l === level, selected: l === level }} onPress={() => { if (l !== level) { buzz("tick"); onChange(l); } }}
        style={{ flex: 1, minHeight: t.size.tap, borderRadius: t.radius.pill, alignItems: "center", justifyContent: "center", backgroundColor: l === level ? t.c.text : "transparent" }}><T size="sm" weight="600" style={{ color: l === level ? t.c.bg : t.c.text2 }}>{LEVELS[l].name}</T></Press>)}
    </View>
  );
}
export function Consequences({ level, pot }: { level: Level; pot: number | null }) {
  const t = useTheme(), c = consequences(level, pot ?? 0), hue = t.scheme === "light" ? t.c.accentText : { conservative: t.c.lvSteady, balanced: t.c.lvBalanced, aggressive: t.c.lvHunter }[level], fig = (v: string) => <T weight="600" style={{ color: hue }}>{v}</T>;
  return (
    <View accessibilityLiveRegion="polite" style={{ gap: t.space[2] }}>
      <T>Up to {fig(c.invested)} of the pot in stocks</T><T>No stock above {fig(c.one)}</T>
      <T>Sells everything at {fig(c.end)} below peak{pot !== null ? <T size="sm" tone="text2">{` (about ${c.loss} on $${pot.toLocaleString("en-US")})`}</T> : null}</T>
    </View>
  );
}
