// "What it would pick today" (the web's RulePreview): symbols, names and ranks from the last close; never a return or anything
// about the future. It uses no test. While there is no real order to show, the strip draws nothing.
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { View } from "react-native";
import { dateWord } from "@kaibot/shared/fmt";
import { PREVIEW_ABOUT, PREVIEW_OFF, type Preview, filterLine, previewError, previewFrom, previewRule } from "@kaibot/shared/rulePreview";
import type { RuleFields } from "@kaibot/shared/rules";
import { rulesRpc } from "@kaibot/shared/rulesRpc";
import { useTheme } from "../theme";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { CompanyTile } from "../ui/CompanyTile";
import { Bar } from "../ui/Skeleton";
import { T } from "../ui/Text";
import { H2, Note } from "./parts";

const SHOWN = 10;
function useSettled<V>(v: V, ms: number): V {
  const [x, setX] = useState(v);
  useEffect(() => { const id = setTimeout(() => setX(v), ms); return () => clearTimeout(id); }, [v, ms]);
  return x;
}
function usePreview(fields: RuleFields) {
  const wire = previewRule(fields), key = useSettled(wire ? JSON.stringify(wire) : null, 600);
  const q = useQuery({ queryKey: ["rulePreview", key], enabled: key !== null, staleTime: 5 * 60_000, retry: false,
    queryFn: async (): Promise<Preview> => { try { return previewFrom(await rulesRpc.preview(JSON.parse(key!) as Record<string, unknown>)); } catch (e) { return previewError(e); } } });
  return { wire, q };
}
/** Step 2: the first eight of the same real order, as tiles. */
export function RankStrip({ fields }: { fields: RuleFields }) {
  const t = useTheme(), { wire, q } = usePreview(fields), p = q.data;
  if (wire === null || p?.kind !== "ok" || !p.picks.length) return null;
  const top = p.picks.slice(0, 8);
  return (
    <View style={{ padding: t.space[3], gap: t.space[2], borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.row, backgroundColor: t.c.surface }}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", gap: t.space[2] }}><T size="sm" weight="600">How it lines them up</T><Note>{p.asOf ? dateWord(p.asOf) : "last close"}</Note></View>
      <View style={{ flexDirection: "row", flexWrap: "wrap", rowGap: t.space[2] }}>
        {top.map((x) => <View key={x.symbol} accessible accessibilityLabel={`${x.symbol}, rank ${x.rank}`} style={{ width: "16.66%", alignItems: "center" }}><CompanyTile symbol={x.symbol} size={32} whole /><T size="cap" weight="600">{x.symbol}</T><T size="cap" tone="text2">{x.rank}</T></View>)}
      </View>
      <Note>{`Best first: ${top.slice(0, 3).map((x) => x.symbol).join(", ")}. Names only, no returns.`}</Note>
    </View>
  );
}
export function RulePreview({ fields }: { fields: RuleFields }) {
  const t = useTheme(), { wire, q } = usePreview(fields), [all, setAll] = useState(false), p = q.data;
  return (
    <Card>
      <H2>What it would pick today</H2>
      {wire === null ? <Note>{`Choose what the rule looks for${fields.universe === "list" ? " and a list" : ""} to see the stocks it would pick.`}</Note>
        : !p ? <View accessible accessibilityRole="progressbar" accessibilityLabel="Loading the picks"><Bar h={120} s="card" /></View>
        : p.kind === "off" ? <Note>{PREVIEW_OFF}</Note>
        : p.kind === "error" ? <><T size="sm" accessibilityRole="alert">{`Couldn't get the picks: ${p.text}.`}</T><Button small label="Try again" onPress={() => { void q.refetch(); }} /></>
        : !p.picks.length ? <Note>{p.note ?? "It would pick no stock today."}</Note>
        : <>
          <Note>{`${p.asOf ? `From the close of ${dateWord(p.asOf)}` : "From the last close"} · ${p.picks.length} stock${p.picks.length === 1 ? "" : "s"}${p.universeSize ? ` of ${p.universeSize}` : ""}${q.isFetching ? " · updating…" : ""}`}</Note>
          <View accessibilityRole="list" accessibilityLabel="Stocks it would pick today">
            {(all ? p.picks : p.picks.slice(0, SHOWN)).map((x, i) => (
              <View key={x.symbol} accessible accessibilityLabel={`rank ${x.rank}, ${x.symbol}${x.name ? `, ${x.name}` : ""}`} style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: t.size.tap, borderTopWidth: i ? 1 : 0, borderTopColor: t.c.line }}>
                <T size="cap" tone="text2" style={{ width: 24, textAlign: "right" }}>{x.rank}</T><CompanyTile symbol={x.symbol} size={28} /><T size="sm" weight="600">{x.symbol}</T>{x.name && <Note numberOfLines={1} style={{ flex: 1 }}>{x.name}</Note>}
              </View>
            ))}
          </View>
          {p.picks.length > SHOWN && <Button kind="link" label={all ? "Show fewer" : `Show all ${p.picks.length}`} onPress={() => setAll((v) => !v)} />}
          {p.filterToday && <T size="sm">{filterLine(p.filterToday)}</T>}
          {p.note && <Note>{p.note}</Note>}
        </>}
      <T size="cap" tone="text2">{PREVIEW_ABOUT}</T>
    </Card>
  );
}
