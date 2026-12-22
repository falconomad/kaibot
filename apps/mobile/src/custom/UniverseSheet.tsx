// Which stocks (the web's profiles/custom/UniversePicker.tsx; state, checks and limits: useUniverse.ts, universe.ts): five
// tabs and a live count. A picked stock goes through the same check as Stock lists; only an accepted one can be added.
import { useRouter } from "expo-router";
import { type ReactNode, useState } from "react";
import { ScrollView, View } from "react-native";
import Animated, { ZoomIn } from "react-native-reanimated";
import type { Capabilities } from "@kaibot/shared/profiles/custom/contract";
import { SOON } from "@kaibot/shared/profiles/custom/rowstate";
import { MAX_EXCLUDE, MAX_PICKED, fromSettings, pickedSectors, stocksWord, tapSector, toSettings, waysOpen } from "@kaibot/shared/profiles/custom/universe";
import type { useCustom } from "@kaibot/shared/profiles/custom/useCustom";
import { TABS, type UniTab, WALL, suggest, useUniverse } from "@kaibot/shared/profiles/custom/useUniverse";
import { rpcErrorText } from "@kaibot/shared/tickers";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { CompanyTile } from "../ui/CompanyTile";
import { Field } from "../ui/Field";
import { Icon } from "../ui/Icon";
import { Press } from "../ui/Press";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { TileStack } from "../ui/TileStack";
import { Toggle } from "../ui/Toggle";
import { useStill } from "../ui/motion";
import { buzz } from "../ui/platform";
import { SectorBubbles } from "./pics";

export function UniverseSheet({ c, caps, tab, onClose }: { c: ReturnType<typeof useCustom>; caps: Capabilities; tab: UniTab | true | null; onClose: () => void }) {
  return tab === null ? null : <Picker c={c} caps={caps} first={tab === true ? undefined : tab} close={onClose} />;
}
function Picker({ c, caps, first, close }: { c: ReturnType<typeof useCustom>; caps: Capabilities; first?: UniTab; close: () => void }) {
  const t = useTheme(), router = useRouter(), ways = waysOpen(caps), x = useUniverse(true, fromSettings(c.eff), ways, first), { u, setU, n, why } = x;
  return (
    <Sheet open onClose={close} title="Which stocks" testID="universe-sheet" footer={<>
      {why && <T size="sm" tone="down" accessibilityRole="alert">{why}</T>}
      <Button full primary label={`Done · ${stocksWord(n)}`} disabled={!!why} onPress={() => { c.setMany(toSettings(u)); close(); }} /></>}>
      <T size="xl" accessibilityLiveRegion="polite">{stocksWord(n)}</T>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} keyboardShouldPersistTaps="handled" style={{ flexGrow: 0, marginHorizontal: -t.space[5] }} contentContainerStyle={{ gap: t.space[1], paddingHorizontal: t.space[5] }} accessibilityRole="tablist" accessibilityLabel="Which stocks">
        {TABS.map((k) => { const on = x.tab === k; return (
          <Press key={k} accessibilityRole="tab" accessibilityLabel={k} accessibilityState={{ selected: on, disabled: x.shut[k] }} disabled={x.shut[k]} onPress={() => { if (!on) { buzz("tick"); x.go(k); } }}
            style={{ minHeight: t.size.tap, paddingHorizontal: t.space[4], borderRadius: t.radius.pill, borderWidth: 1, borderColor: on ? t.c.ink : t.c.control, backgroundColor: on ? t.c.ink : t.c.surface2, justifyContent: "center" }}><T size="sm" weight="600" style={{ color: on ? t.c.paper : t.c.text }}>{k}</T></Press>); })}
      </ScrollView>
      {x.later.length > 0 && <T size="cap" tone="text2">{`${x.later.join(" and ")}: ${SOON}.`}</T>}
      {x.tab === "S&P 500" && <>
        <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3] }}><View style={{ flex: 1 }}><T weight="600">The whole S&amp;P 500</T><T size="cap" tone="text2">as it is each day</T></View>
          <Toggle name="The whole S&P 500, as it is each day" on={u.mode === "sp500"} disabled={!ways.sectors} onChange={(on) => setU((v) => (on ? { ...v, mode: "sp500" } : { ...v, mode: "sectors", sectors: [] }))} /></View>
        <View accessibilityElementsHidden importantForAccessibility="no-hide-descendants" style={{ flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between", rowGap: t.space[2], opacity: u.mode === "sp500" ? 1 : 0.3 }}>
          {WALL.map((s) => <View key={s} style={{ width: "12.5%", alignItems: "center", opacity: x.ex.has(s) ? 0.3 : 1 }}><CompanyTile symbol={s} size={36} /></View>)}</View>
      </>}
      {x.tab === "Sectors" && <>
        <SectorBubbles picked={pickedSectors(u)} exclude={u.exclude} onTap={(k) => setU((v) => tapSector(v, k))} />
        <T size="cap" tone="text2">{u.mode === "sp500" ? "Tap a sector to take it out." : "Tap a sector to add it or take it out."}</T></>}
      {x.tab === "My lists" && (x.lists.isPending ? <T tone="text2">Reading your lists…</T> : x.lists.isError ? <T tone="down" accessibilityRole="alert">{`Your lists could not be read: ${rpcErrorText(x.lists.error)}`}</T>
        : !x.L.length ? <View><T tone="text2">No lists yet. Make one under Stock lists.</T><Button kind="link" label="Stock lists" onPress={() => { close(); router.push("/rule/lists" as never); }} /></View>
        : <View accessibilityRole="radiogroup" accessibilityLabel="My lists" style={{ gap: t.space[2] }}>{x.L.map((l) => { const on = u.mode === "list" && u.listId === l.id; return (
          <Press key={l.id} scale={0.99} accessibilityRole="radio" accessibilityLabel={`${l.name}, ${stocksWord(l.size)}`} accessibilityState={{ checked: on, selected: on }} onPress={() => { buzz("tick"); setU((v) => ({ ...v, mode: "list", listId: l.id })); }}
            style={{ gap: t.space[2], paddingVertical: t.space[3], paddingHorizontal: t.space[4], borderWidth: 2, borderColor: on ? t.c.sea : t.c.lineStrong, borderRadius: t.radius.row, backgroundColor: on ? t.c.seaTint : t.c.surface }}>
            <View style={{ flexDirection: "row", justifyContent: "space-between", gap: t.space[2] }}><T weight="600" style={{ flex: 1 }}>{l.name}</T><T tone="text2">{stocksWord(l.size)}</T></View>{l.symbols && <TileStack symbols={l.symbols} />}
          </Press>); })}</View>)}
      {x.tab === "Pick stocks" && <>
        <Search label="Find a stock" send={x.ask} error={x.typed} />
        <View accessibilityLabel="Checked stocks">{x.chk.items.map((i, k) => (
          <View key={i.symbol} style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: t.space[3], minHeight: t.size.row, borderTopWidth: k ? 1 : 0, borderTopColor: t.c.line }}>
            <T weight="600">{i.symbol}</T>
            {i.state === "checking" || i.state === "slow" ? <T tone="text2" accessibilityLiveRegion="polite">{i.state === "slow" ? "Waiting for the checker…" : "Checking…"}</T>
              : i.state === "accepted" ? (u.mode === "picked" && u.picked.includes(i.symbol) ? <T tone="text2">Added</T> : <Button small label="+ Add" accessibilityLabel={`Add ${i.symbol}`} disabled={u.picked.length >= MAX_PICKED} onPress={() => { buzz("tick"); x.pick(i.symbol); }} />)
              : <T size="sm" tone="down" accessibilityLiveRegion="polite" style={{ flex: 1, textAlign: "right" }}>{i.reason ?? "Not found"}</T>}
          </View>))}</View>
        <T weight="600">{u.picked.length ? "Only these stocks" : "No stocks picked yet. Add one and the run buys only from your picks."}</T>
        <Tray name="Picked stocks" symbols={u.picked} remove={(s) => setU((v) => ({ ...v, picked: v.picked.filter((p) => p !== s) }))} />
        <Suggest verb="Check" have={[...u.picked, ...x.chk.items.map((i) => i.symbol)]} tap={x.ask} />
        <T size="cap" tone="text2">{`${u.picked.length} of ${MAX_PICKED} picked.`}</T></>}
      {x.tab === "Exclude" && <>
        <Search label="Never buy" send={x.exclude} error={x.typed} />
        <T weight="600">{u.exclude.length ? "Never buy these" : "Nothing left out yet"}</T>
        <Tray name="Excluded stocks" symbols={u.exclude} remove={(s) => setU((v) => ({ ...v, exclude: v.exclude.filter((p) => p !== s) }))} />
        <Suggest verb="Leave out" have={u.exclude} tap={x.exclude} />
        {u.exclude.length > 0 && <T size="cap" tone="text2">{`${u.exclude.length} of ${MAX_EXCLUDE} excluded.`}</T>}</>}
    </Sheet>
  );
}
function Search({ label, send, error }: { label: string; send: (s: string) => void; error: string | null }) {
  const t = useTheme(), [text, setText] = useState(""), submit = () => { const s = text.trim().toUpperCase(); if (s) { send(s); setText(""); } };
  return (
    <View style={{ flexDirection: "row", gap: t.space[2], alignItems: "flex-end" }}>
      <View style={{ flex: 1 }}><Field label={label} value={text} onChangeText={setText} placeholder="Ticker, for example NVDA" error={error} autoCapitalize="characters" autoCorrect={false} autoComplete="off" spellCheck={false} returnKeyType="search" submitBehavior="submit" onSubmitEditing={submit} /></View>
      <Button label="Check" onPress={submit} style={error ? { alignSelf: "flex-start", marginTop: 26 } : { alignSelf: "flex-end" }} />
    </View>
  );
}
function Tray({ name, symbols, remove }: { name: string; symbols: string[]; remove: (s: string) => void }) {
  const t = useTheme(), still = useStill();
  return (
    <View accessibilityLabel={name} style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[3], minHeight: symbols.length ? 52 : 0 }}>
      {symbols.map((s) => <Animated.View key={s} entering={still ? undefined : ZoomIn.duration(t.duration.move)}><Press onPress={() => { buzz("tick"); remove(s); }} scale={0.92} accessibilityLabel={`Remove ${s}`} style={{ width: 52, height: 52, alignItems: "center", justifyContent: "center" }}>
        <CompanyTile symbol={s} size={48} /><View style={{ position: "absolute", right: -4, top: -4, width: 20, height: 20, borderRadius: 10, backgroundColor: t.c.ink, alignItems: "center", justifyContent: "center" }}><Icon d="close" size={12} color={t.c.paper} /></View></Press></Animated.View>)}
    </View>
  );
}
function Suggest({ verb, have, tap }: { verb: string; have: string[]; tap: (s: string) => void }): ReactNode {
  const t = useTheme(), list = suggest(have);
  if (!list.length) return null;
  return <View style={{ gap: t.space[1] }}><T size="cap" tone="text2">Or tap one</T><View style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[1], justifyContent: "space-between" }}>{list.map((s) => <Press key={s} onPress={() => { buzz("tick"); tap(s); }} scale={0.92} accessibilityLabel={`${verb} ${s}`} style={{ width: 44, height: 44, alignItems: "center", justifyContent: "center" }}><CompanyTile symbol={s} size={40} /></Press>)}</View></View>;
}
