// Themes and sectors (the web's ThemePick and ThemePreview): pick some, see their stocks checked, save them as a list. In My
// lists a tap opens the group's stocks in a sheet (swipe sideways, or the arrows, for the next one); in the builder a tap picks.
import { useQuery } from "@tanstack/react-query";
import { type Dispatch, type SetStateAction, useRef, useState } from "react";
import { View } from "react-native";
import { Gesture, GestureDetector } from "react-native-gesture-handler";
import Animated, { FadeInLeft, FadeInRight } from "react-native-reanimated";
import { swipeStep } from "@kaibot/shared/builderPics";
import { dateWord } from "@kaibot/shared/fmt";
import { SECTORS, SECTORS_AS_OF, themesOf } from "@kaibot/shared/hooks/useLists";
import { groupLook } from "@kaibot/shared/hues";
import { LIST_MIN } from "@kaibot/shared/rules";
import { type ReadySector, isSectorKey, pickHint, sectorMeta } from "@kaibot/shared/sectorlists";
import { MAX_TICKERS } from "@kaibot/shared/tickers";
import { useThemePick } from "@kaibot/shared/webLists";
import { useRunCtx } from "../run";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { CompanyTile } from "../ui/CompanyTile";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { TileStack } from "../ui/TileStack";
import { useStill } from "../ui/motion";
import { buzz } from "../ui/platform";
import { api } from "../webapi";
import { ListCheck } from "./ListPick";
import { Disclosure, Grid, GroupBody, HueCard, HueIcon, Label, Note, useCols } from "./parts";

/** The themes the server's config names (else the shipped ones) and the owner's pick among them. */
export function usePick(onSaved: (name: string) => void, picked?: [string[], Dispatch<SetStateAction<string[]>>]) {
  const { run } = useRunCtx();
  const q = useQuery({ queryKey: ["config", run.id], queryFn: () => api.getConfig(run.id), enabled: run.kind === "paper", staleTime: 60_000, retry: false, refetchOnWindowFocus: false });
  const plain = themesOf(q.data?.themes);
  return { ...useThemePick(plain, onSaved, picked), plain };
}
export type Pick = ReturnType<typeof usePick>;

export function ThemeGrid({ pick, preview = false }: { pick: Pick; preview?: boolean }) {
  const t = useTheme(), { keys, groups, toggle, name, check, refused } = pick, [at, setAt] = useState<number | null>(null), two = useCols(preview ? 164 : 236);
  const card = (g: ReadySector) => {
    const on = keys.includes(g.key), look = groupLook(g.key, g.symbols), hue = t.hue(look.hue);
    const meta = preview ? (g.fits ? `${g.symbols.length} stocks` : `${g.symbols.length} stocks · over ${MAX_TICKERS}`) : isSectorKey(g.key) ? sectorMeta(g, LIST_MIN) : `${g.symbols.length} stocks`;
    return (
      <HueCard key={g.key} hue={hue} on={on} disabled={!preview && !g.fits} onPress={() => (preview ? setAt(groups.indexOf(g)) : toggle(g.key))} accessibilityLabel={`${g.label}, ${meta}${preview ? `${on ? ", picked" : ""}. See its stocks` : ""}`}
        accessibilityRole={preview ? "button" : "checkbox"} accessibilityState={preview ? { selected: on } : { checked: on, disabled: !g.fits }}>
        <GroupBody name={g.label} icon={look.icon} symbols={g.symbols} meta={meta} on={on} open={!preview && on} narrow={preview && two > 1} hue={hue} />
      </HueCard>
    );
  };
  return (
    <View style={{ gap: t.space[3] }}>
      <Label>{"Themes "}<T size="cap" tone="text2">· small groups to combine</T></Label>
      <Grid cols={two}>{groups.filter((g) => !isSectorKey(g.key)).map(card)}</Grid>
      <Label>{"Sectors of the S&P 500 "}<T size="cap" tone="text2">{`· ready lists, stocks as of ${dateWord(SECTORS_AS_OF)}`}</T></Label>
      <Grid cols={two}>{SECTORS.map(card)}</Grid>
      {keys.length > 0 && check.info && <Disclosure title={`Stocks in ${name}`} open={refused > 0}><ListCheck items={check.items} info={check.info} retry={check.retry} editLink={false} /></Disclosure>}
      {!keys.length && <Note>{pickHint(pick.plain, LIST_MIN)}</Note>}
      {preview && <ThemePreview groups={groups} at={at} move={setAt} picked={keys} toggle={toggle} onClose={() => setAt(null)} />}
    </View>
  );
}
/** The pick and its save, under the scrolling part once something is picked. */
export function ThemeSave({ pick }: { pick: Pick }) {
  const t = useTheme(), { keys, symbols, name, check, blocker, save, saveIt, refused } = pick;
  if (!keys.length) return null;
  const words = save.kind === "error" ? save.text : blocker ?? `Saves ${check.info?.accepted ?? 0} checked stocks as “${name}”${refused ? `; ${refused} refused ${refused === 1 ? "is" : "are"} left out` : ""}.`;
  return (
    <View style={{ gap: t.space[2] }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3] }}><TileStack symbols={symbols} show={3} full={3} ring={t.c.bg} /><Note tone={save.kind === "error" ? "down" : "text2"} accessibilityRole={save.kind === "error" ? "alert" : undefined} style={{ flex: 1 }}>{words}</Note></View>
      <Button full primary={!blocker} label={save.kind === "saving" ? "Saving…" : "Save as a list"} disabled={!!blocker || save.kind === "saving"} onPress={() => void saveIt()} />
    </View>
  );
}

/** One group opened: all its stocks. A sideways swipe or the title bar's arrows go to the next one; nothing is saved here. */
function ThemePreview({ groups, at, move, picked, toggle, onClose }: { groups: ReadySector[]; at: number | null; move: (to: number) => void; picked: string[]; toggle: (key: string) => void; onClose: () => void }) {
  const t = useTheme(), still = useStill(), [dir, setDir] = useState<1 | -1>(1), [last, setLast] = useState(at ?? 0), moved = useRef(false);
  if (at !== null && at !== last) setLast(at); // the closing sheet keeps showing its last group
  const g = groups[last];
  if (!g) return null;
  const go = (d: 1 | -1) => { moved.current = true; buzz("tick"); setDir(d); move((last + d + groups.length) % groups.length); };
  const on = picked.includes(g.key), look = groupLook(g.key, g.symbols), hue = t.hue(look.hue);
  // it starts 32 away from the screen's edges at the earliest: the edge itself is Android's (and iPhone's) way back
  const swipe = Gesture.Pan().runOnJS(true).activeOffsetX([-16, 16]).failOffsetY([-12, 12]).hitSlop({ horizontal: -12 }).onEnd((e) => { const d = swipeStep(e.translationX, e.translationY); if (d) go(d); });
  const enter = still || !moved.current ? undefined : (dir > 0 ? FadeInRight : FadeInLeft).duration(t.duration.move);
  return (
    <Sheet open={at !== null} onClose={onClose} title={g.label} nav={{ prev: () => go(-1), next: () => go(1), prevLabel: "Previous theme", nextLabel: "Next theme" }} footer={<>
      <Button full primary={g.fits && !on} disabled={!g.fits} label={on ? "Take it out of my pick" : "Add to my pick"} onPress={() => { buzz("toggle"); toggle(g.key); }} />
      <Button full label="Done" onPress={onClose} /></>}>
      <GestureDetector gesture={swipe}>
        <Animated.View key={g.key} entering={enter} style={{ minHeight: 240, gap: t.space[4] }}>
          <View accessible accessibilityLabel={`${g.label}. ${sectorMeta(g, LIST_MIN)}. ${last + 1} of ${groups.length}`} style={{ flexDirection: "row", alignItems: "center", gap: t.space[3] }}>
            <View style={{ width: 48, height: 48, borderRadius: t.radius.input, backgroundColor: hue.h, alignItems: "center", justifyContent: "center" }}><HueIcon name={look.icon} size={24} color={t.c.bg} /></View>
            <View style={{ flex: 1 }}><T weight="600">{sectorMeta(g, LIST_MIN)}</T><T size="cap" tone="text2">{`${last + 1} of ${groups.length} · swipe, or use the arrows`}</T></View>
          </View>
          <View accessibilityLabel={`Stocks in ${g.label}`} style={{ flexDirection: "row", flexWrap: "wrap", rowGap: t.space[3] }}>
            {g.symbols.map((s) => <View key={s} accessible accessibilityLabel={s} style={{ width: "20%", alignItems: "center", gap: t.space[1] }}><CompanyTile symbol={s} size={44} whole /><T size="cap" weight="600">{s}</T></View>)}
          </View>
        </Animated.View>
      </GestureDetector>
    </Sheet>
  );
}
