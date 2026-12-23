// "Picks from: one of my lists" (the web's RuleListPick): the saved lists as cards, and the live check of the chosen one.
import { useQuery } from "@tanstack/react-query";
import { router } from "expo-router";
import { View } from "react-native";
import { hueOf } from "@kaibot/shared/hues";
import { LIST_MIN, type ListInfo, listFit } from "@kaibot/shared/rules";
import { type Item, isMissingFunction, rpcErrorText, savedSymbols } from "@kaibot/shared/tickers";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { CompanyTile } from "../ui/CompanyTile";
import { Bar } from "../ui/Skeleton";
import { T } from "../ui/Text";
import { api } from "../webapi";
import { Grid, GroupBody, HueCard, Note, useSaid } from "./parts";
import { LISTS, listHref } from "./nav";

export function ListPicker({ value, onChange }: { value: string | null; onChange: (name: string) => void }) {
  const t = useTheme();
  const lists = useQuery({ queryKey: ["tickerLists"], queryFn: api.tickerLists, staleTime: 60_000, retry: (n, e) => !isMissingFunction(e) && n < 1 });
  if (lists.isPending) return <View accessible accessibilityRole="progressbar" accessibilityLabel="Loading your lists"><Bar h={96} s="box" /></View>;
  if (lists.isError) return <Note>{isMissingFunction(lists.error) ? "Saved lists need a database update that isn't applied yet." : `Couldn't load your lists: ${rpcErrorText(lists.error)}`}</Note>;
  const saved = lists.data.lists;
  if (!saved.length) return <View><Note>You have no saved lists yet.</Note><Button kind="link" go label="Make one in My lists" onPress={() => router.push(LISTS as never)} /></View>;
  return (
    <View accessibilityRole="radiogroup" accessibilityLabel="My lists"><Grid cols={1} gap={t.space[3]}>
      {saved.map((l) => {
        const syms = savedSymbols(l), on = l.name === value, hue = t.hue(hueOf(syms));
        return <HueCard key={l.name} hue={hue} on={on} onPress={() => onChange(l.name)} accessibilityRole="radio" accessibilityState={{ selected: on, checked: on }} accessibilityLabel={`${l.name}: ${syms.length} tickers`} accessibilityHint={syms.slice(0, 8).join(", ")}>
          <GroupBody name={l.name} symbols={syms} on={on} open={on} hue={hue} meta={`${syms.length} ticker${syms.length === 1 ? "" : "s"} · ${listFit(syms.length)}`} /></HueCard>;
      })}</Grid></View>
  );
}

const order = (i: Item) => (i.state === "refused" || i.state === "error" ? 0 : i.state === "slow" || i.state === "checking" ? 1 : 2);
/** A tally, then the refused and still-checking tickers with their reason, then the rest. */
export function ListCheck({ items, info, retry, editLink = true, holds = null }: { items: Item[]; info: ListInfo; retry: (s: string) => void; editLink?: boolean; /** the rule's "Buys from the top" */ holds?: number | null }) {
  const t = useTheme(), need = Math.max(LIST_MIN, holds ?? LIST_MIN);
  const tally = `${info.accepted} accepted${info.refused.length ? ` · ${info.refused.length} refused` : ""}${info.checking ? ` · ${info.checking} checking` : ""}${info.accepted < need && !info.checking ? (holds ? ` · the rule holds ${holds}, so it needs at least ${need}` : ` · a rule needs at least ${need}`) : ""}`;
  useSaid(info.checking ? "" : tally);
  return (
    <View style={{ gap: t.space[3] }}>
      <Note>{tally}</Note>
      <View accessibilityLabel={`Tickers in ${info.name}`} style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[2] }}>
        {[...items].sort((a, b) => order(a) - order(b)).map((i) => {
          const no = i.state === "refused" || i.state === "error", wait = i.state === "checking" || i.state === "slow";
          return (
            <View key={i.symbol} accessible={i.state !== "slow"} accessibilityLabel={i.state === "accepted" ? `${i.symbol}, accepted` : i.state === "checking" ? `${i.symbol}, checking` : i.state === "slow" ? `${i.symbol}, waiting for the checker` : `${i.symbol}, refused: ${i.reason ?? ""}`}
              style={{ flexDirection: "row", alignItems: "center", gap: t.space[2], minHeight: t.size.tap, maxWidth: "100%", paddingHorizontal: t.space[3], paddingVertical: t.space[1], borderRadius: no ? t.radius.row : t.radius.pill, borderWidth: 1, borderStyle: wait ? "dashed" : "solid", borderColor: no ? t.c.lossLine : t.c.line, backgroundColor: no ? t.c.lossTint : t.c.surface2 }}>
              {i.state === "accepted" && <CompanyTile symbol={i.symbol} size={28} />}
              <T size="sm" weight="600" style={i.state === "refused" ? { textDecorationLine: "line-through" } : undefined}>{i.symbol}</T>
              {i.state === "checking" && <Note>Checking</Note>}
              {i.state === "slow" && <><Note>Waiting for the checker</Note><Button kind="link" label="Retry" onPress={() => retry(i.symbol)} /></>}
              {no && <T size="cap" style={{ flexShrink: 1 }}>{`${i.state === "error" ? "Not checked" : "Refused"} · ${i.reason}`}</T>}
            </View>
          );
        })}
      </View>
      {editLink && <View><Note>To change this list, edit it in My lists.</Note><Button kind="link" go label="My lists" onPress={() => router.push(listHref(info.name) as never)} /></View>}
    </View>
  );
}
