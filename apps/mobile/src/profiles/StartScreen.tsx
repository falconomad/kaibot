// Start a paper run (the web's pages/Onboarding.tsx): the picker, kaibo default's sheet, Guided and Flexible in place,
// Custom's set-up on its own page. With no profiles on the server yet only kaibo default can start.
import { useFocusEffect, useRouter } from "expo-router";
import { useCallback, useRef, useState } from "react";
import { View, useWindowDimensions } from "react-native";
import { NAME } from "@kaibot/shared/brand";
import { wasRefused } from "@kaibot/shared/errorwords";
import { PICKER_WORDS } from "@kaibot/shared/profiles/cards";
import { FILTER_ASK, LEVEL_ORDER, REST, endLine, filterLive, filterText, levelFacts, levelSettings, levelTitle, netsLocked } from "@kaibot/shared/profiles/levels";
import type { ProfileKind } from "@kaibot/shared/profiles/types";
import { useFirstRun } from "@kaibot/shared/profiles/useFirstRun";
import { type ProfileStart, useProfileStart } from "@kaibot/shared/profiles/useStart";
import { LEVELS } from "@kaibot/shared/model";
import type { Level } from "@kaibot/shared/types";
import { Back } from "../ui/Back";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { CardChip, FactStrip, ListRow } from "../ui/Cards";
import { LevelGauge } from "../ui/LevelGauge";
import { Press } from "../ui/Press";
import { Screen } from "../ui/Screen";
import { Sheet } from "../ui/Sheet";
import { ErrorState, Loading } from "../ui/States";
import { groove } from "../ui/soft";
import { T } from "../ui/Text";
import { Toggle } from "../ui/Toggle";
import { buzz, useBackCloses, useWhenShown } from "../ui/platform";
import { NetRows } from "./NetRows";
import { ProfilePicker } from "./Picker";
import { RunBadge } from "./RunBadges";
import { ProfileChip } from "./RunMenu";
import { StartFooter } from "./StartFooter";

const SHIELD = "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z";
export function StartScreen() {
  const router = useRouter(), t = useTheme(), home = useWhenShown(() => router.replace("/")), s = useProfileStart(home), started = useFirstRun(s, home);
  const [kind, setKind] = useState<ProfileKind>("default"), [sheet, setSheet] = useState(false), [page, setPage] = useState<"guided" | "flexible" | null>(null);
  const first = s.runs.data !== undefined && s.runs.data.length === 0, unavailable: Partial<Record<ProfileKind, string>> = {};
  if (!s.profilesLive) for (const k of ["guided", "flexible", "custom"] as const) unavailable[k] = PICKER_WORDS.soon;
  // Android's back leaves the level page for the cards, not the whole start; never while a start is being sent
  useBackCloses(page !== null || s.start.isPending, () => setPage(null), s.start.isPending);
  // two taps in one moment open Custom's page once; back on this page it opens again
  const left = useRef(false);
  useFocusEffect(useCallback(() => { left.current = false; }, []));
  const next = () => { if (unavailable[kind]) return; if (kind === "default") setSheet(true); else if (kind === "custom") { if (!left.current) { left.current = true; router.push("/profiles/custom"); } } else setPage(kind); };
  if (s.runs.isPending || started.unread || (s.caps.isPending && !started.queued)) return <Screen anchor="start" header="plain"><Loading what="the profiles" variant="list" /></Screen>;
  if (started.queued) return <Screen anchor="start" header="plain" testID="first-run"><Card><View accessibilityLiveRegion="polite" style={{ gap: t.space[2] }}><T size="xl" weight="600" accessibilityRole="header">{started.queued.title}</T><T>{started.queued.sent}</T><T>{started.queued.text}</T><T size="cap" tone="text3">{started.queued.then}</T></View></Card></Screen>;
  if (s.runs.isError || s.caps.isError) return <Screen anchor="start" header="plain">{s.runs.isError ? <ErrorState what="Your runs" error={s.runs.error} retry={() => void s.runs.refetch()} /> : <ErrorState what="The profiles" error={s.caps.error} retry={() => void s.caps.refetch()} />}</Screen>;
  if (page) return <LevelScreen key={page} kind={page} s={s} back={() => { if (!s.start.isPending) setPage(null); }} />;
  return (
    <Screen anchor="start" header="plain" testID="picker" footer={<Button full primary label={kind === "custom" ? "Next: set it up" : "Next"} disabled={!!unavailable[kind]} onPress={next} />}>
      {first ? <T size="xl" weight="600" accessibilityRole="header">{PICKER_WORDS.first}</T> : <Back label="Cancel"><T size="xl" weight="600" accessibilityRole="header">{PICKER_WORDS.more}</T></Back>}
      <T tone="text2">{`${first ? `${PICKER_WORDS.more} ` : ""}${PICKER_WORDS.lead}`}</T>
      {started.note && <T accessibilityLiveRegion="polite">{started.note}</T>}
      {!s.profilesLive && <T size="cap" tone="text3">{PICKER_WORDS.notLive}</T>}
      <ProfilePicker selected={kind} onSelect={setKind} unavailable={unavailable} label={PICKER_WORDS.more} />
      <DefaultSheet open={sheet} onClose={() => setSheet(false)} s={s} />
    </Screen>
  );
}

/** "kaibo does it all.": every setting and net, then the start. Without `s` it only explains. */
export function DefaultSheet({ open, onClose, s }: { open: boolean; onClose: () => void; s?: ProfileStart }) {
  // the start stays in sight, as on the web; on a short screen it comes after the list
  const tall = useWindowDimensions().height >= 740, start = s && <StartFooter s={s} intent={{ kind: "default", settings: {} }} />;
  return (
    <Sheet open={open} onClose={onClose} title={`${NAME} does it all.`} busy={s?.start.isPending} footer={tall ? start : undefined} testID="default-sheet">
      <T tone="text2">{`You choose the pot. ${NAME} chooses the stocks, buys, sells and watches itself. Every safety net is on and cannot be switched off in this profile.`}</T>
      <NetRows level="balanced" />
      {!tall && start}
    </Sheet>
  );
}
function LevelScreen({ kind, s, back }: { kind: "guided" | "flexible"; s: ProfileStart; back: () => void }) {
  const t = useTheme(), k = t.profile(kind), [level, setLevel] = useState<Level>("balanced"), [filterOn, setFilterOn] = useState(true), [asking, setAsking] = useState(false), [rest, setRest] = useState(false);
  const live = filterLive(s.caps.data);
  return (
    <Screen anchor="start" header="plain" testID={`level-${kind}`}>
      <Back label="Profiles" onPress={back}><View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3] }}><T size="xl" weight="600" accessibilityRole="header" style={{ flex: 1 }}>How bold?</T>
        <ProfileChip kind={kind} label={levelTitle(kind)} /></View></Back>
      <View style={{ gap: t.space[3], paddingVertical: t.space[4], paddingHorizontal: t.space[3], borderWidth: 1, borderColor: t.c.line, borderRadius: 20, backgroundColor: t.c.surface }}>
        <LevelGauge level={level} onChange={setLevel} hue={k.hue} />
        <LevelDial level={level} onChange={setLevel} />
      </View>
      <View style={{ gap: t.space[2] }}>
        <View accessibilityLiveRegion="polite" style={{ borderWidth: 1, borderColor: t.c.line, borderRadius: 20, backgroundColor: t.c.surface, overflow: "hidden" }}>
          <View style={{ marginTop: -1 }}><FactStrip facts={levelFacts(level)} /></View>
          <View style={{ borderTopWidth: 1, borderTopColor: t.c.line }}><ListRow icon={SHIELD} tone="green" title={netsLocked(kind)} sub={REST} onPress={() => setRest(true)} /></View>
        </View>
        <T size="cap" tone="text2" style={{ marginHorizontal: 4 }}>{endLine(level, s.amount)}</T>
      </View>
      {kind === "flexible" && (
        <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], paddingVertical: 11, paddingHorizontal: 14, borderWidth: 1, borderColor: t.c.line, borderRadius: 20, backgroundColor: t.c.surface }}>
          <CardChip icon={`${SHIELD} ${filterOn ? "M8.5 12 L11 14.5 L15.5 9.5" : "M4 4 L20 20"}`} tone={filterOn ? "green" : "amber"} />
          <View style={{ flex: 1, gap: t.space[1] }}><View accessibilityElementsHidden importantForAccessibility="no-hide-descendants"><T size="sm" weight="600">Market filter</T><T size="cap" tone="text2">{filterText(live, filterOn)}</T></View>{!filterOn && <RunBadge kind="filter" />}</View>
          <Toggle on={filterOn} name={`Market filter. ${filterText(live, filterOn)}`} disabled={!live} onChange={(on) => { if (on) { setFilterOn(true); if (wasRefused(s.start.error)) s.start.reset(); } else setAsking(true); }} />
        </View>
      )}
      <StartFooter s={s} intent={{ kind, settings: levelSettings(kind, level, filterOn) }} />
      <Sheet open={rest} onClose={() => setRest(false)} title={netsLocked(kind)}><T tone="text2">{`${REST}.`}</T><NetRows level={level} yours={kind === "flexible" ? ["market_filter"] : []} off={kind === "flexible" && !filterOn ? ["market_filter"] : []} /></Sheet>
      <Sheet open={asking} onClose={() => setAsking(false)} title={FILTER_ASK.title} footer={<><Button full primary label={FILTER_ASK.keep} onPress={() => setAsking(false)} /><Button full label={FILTER_ASK.off} onPress={() => { setFilterOn(false); setAsking(false); }} /></>}>
        <T>{FILTER_ASK.text(level)}</T>
      </Sheet>
    </Screen>
  );
}
export function LevelDial({ level, onChange }: { level: Level; onChange: (l: Level) => void }) {
  const t = useTheme();
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel="How bold" style={groove(t)}>
      {LEVEL_ORDER.map((l) => <Press key={l} face={l === level ? "thumb" : undefined} accessibilityRole="radio" accessibilityLabel={LEVELS[l].name} accessibilityState={{ checked: l === level, selected: l === level }} onPress={() => { if (l !== level) { buzz("tick"); onChange(l); } }}
        style={{ flex: 1, minHeight: t.size.tap, borderRadius: t.radius.pill, alignItems: "center", justifyContent: "center" }}><T size="sm" weight="600" style={{ color: l === level ? t.c.text : t.c.text2 }}>{LEVELS[l].name}</T></Press>)}
    </View>
  );
}
