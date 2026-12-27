// One stock's price in its sheet (the web's components/PriceChart.tsx): the price in ink, its 100-day average thin, the
// first buy as a point with its label. The line above reads the day under the finger, or the last close.
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { ScrollView, View } from "react-native";
import { GestureDetector } from "react-native-gesture-handler";
import Svg, { Circle, Line, Path } from "react-native-svg";
import { day, px } from "@kaibot/shared/fmt";
import { STALE } from "@kaibot/shared/poll";
import { type PricePoint, parsePrices } from "@kaibot/shared/pricehistory";
import { useTheme } from "../theme";
import { api } from "../webapi";
import { Button } from "./Button";
import { Bar, Ghost } from "./Skeleton";
import { T } from "./Text";
import { Arrive } from "./arrive";
import { useScrub } from "./useScrub";

/** The first buy's day and the holding's average cost, which is no price of that day (R19-APP-2, as on the web): the point is that day's close (the next one, where that day has none). */
export interface PriceMark { session: string; price: number }
const dm = (s: string) => new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }).format(new Date(`${s}T00:00:00Z`));

export function PriceChartBlock({ symbol, mark }: { symbol: string; mark?: PriceMark | null }) {
  const q = useQuery({ queryKey: ["price-history", symbol], queryFn: () => api.priceHistory(symbol, 90), staleTime: STALE.daily, retry: false });
  const room = (says?: string, more?: ReactNode) => <PriceRoom price={mark?.price ?? 100} says={says}>{more}</PriceRoom>;
  if (q.isPending) return room();
  if (q.isError) return room("Price history not loaded.", <Button kind="link" label="Try again" onPress={() => { void q.refetch(); }} style={{ alignSelf: "center" }} />);
  const pts = parsePrices(q.data);
  if (q.data === null) return room("Price history: not available yet.");
  if (pts.length < 2) return room("Price history: not enough closes yet.");
  return <Arrive><PriceChart pts={pts} mark={mark ?? null} /></Arrive>;
}
const H = 180, M = { t: 18, r: 12, b: 6, l: 58 };
/** The chart's own room, part for part, before its closes are here and when there are none: whatever the answer is, nothing
 *  under it moves (owner, 26 Dec 2026). `price`: about what the stock costs, so that the grey line is as long as the real one. */
function PriceRoom({ price, says, children }: { price: number; says?: string; children?: ReactNode }) {
  const t = useTheme(), words = [`${px(price)} at the close on 24 Dec`, `100-day avg ${px(price)}`];
  return (
    <View {...(says ? {} : { accessible: true, accessibilityRole: "progressbar" as const, accessibilityLabel: "Loading the price history" })} style={{ gap: t.space[2] }}>
      <View style={{ height: t.size.tap, marginVertical: -6 }} />
      <View style={{ opacity: says ? 0 : 1 }} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
        {words.map((x) => (says ? <T key={x} size="sm">{x}</T> : <Ghost key={x} size="sm">{x}</Ghost>))}</View>
      <View style={{ height: H, justifyContent: "center" }}>{says ? <><T size="sm" tone="text2" style={{ textAlign: "center" }}>{says}</T>{children}</> : <Bar h={H} s="box" />}</View>
      <T size="cap" style={{ opacity: 0 }} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">{" "}</T>
    </View>
  );
}
export function PriceChart({ pts, mark }: { pts: PricePoint[]; mark: PriceMark | null }) {
  const t = useTheme(), [w, setW] = useState(0), [table, setTable] = useState(false), { index, gesture } = useScrub(pts.length, w, M.l, M.r);
  // a buy before the first close shown has no place on the chart; its day is in the fact row above
  const mi = mark && mark.session >= pts[0].session ? pts.findIndex((p) => p.session >= mark.session) : -1;
  const vals = pts.flatMap((p) => (p.avg !== null ? [p.close, p.avg] : [p.close]));
  const rawLo = Math.min(...vals), rawHi = Math.max(...vals), pad = (rawHi - rawLo) * 0.08 || rawHi * 0.01, lo = rawLo - pad, hi = rawHi + pad;
  const x = (i: number) => M.l + (i / (pts.length - 1)) * (w - M.l - M.r), y = (v: number) => M.t + (1 - (v - lo) / (hi - lo)) * (H - M.t - M.b);
  const first = mi >= 0 && mark ? `First bought ${dm(mark.session)} · average ${px(mark.price)}` : "";
  const line = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.close).toFixed(1)}`).join("");
  const avg = pts.map((p, i) => (p.avg === null ? "" : `${i > 0 && pts[i - 1].avg !== null ? "L" : "M"}${x(i).toFixed(1)},${y(p.avg).toFixed(1)}`)).join("");
  const last = pts[pts.length - 1], h = index !== null ? pts[index] : null;
  const read = (p: PricePoint, at: boolean) => <>{at && <T size="sm" weight="600">{dm(p.session)}</T>}<T size="sm" tone="text2"><T size="sm" weight="600">{px(p.close)}</T>{at ? "" : ` at the close on ${dm(last.session)}`}</T>{p.avg !== null ? <T size="sm" tone="text2">{`100-day avg ${px(p.avg)}`}</T> : at ? null : <T size="sm">{" "}</T>}</>;
  return (
    <View style={{ gap: t.space[2] }}>
      <Button kind="link" label={table ? "Show chart" : "Show table"} onPress={() => setTable(!table)} style={{ marginVertical: -6 }} />
      {table ? (
        <ScrollView nestedScrollEnabled style={{ maxHeight: 220 }} accessibilityLabel="Price by session">
          {[...pts].reverse().map((p) => <View key={p.session} accessible style={{ flexDirection: "row", gap: t.space[2], paddingVertical: t.space[2], borderTopWidth: 1, borderTopColor: t.c.line }}>
            <T size="cap" style={{ flex: 1 }}>{day(p.session)}</T><T size="cap" style={{ flex: 1, textAlign: "right" }}>{px(p.close)}</T><T size="cap" tone="text2" style={{ flex: 1, textAlign: "right" }}>{`avg ${px(p.avg)}`}</T></View>)}
        </ScrollView>
      ) : (
        <>
          {/* a line each: whether both fit on one hangs on the price. The last close keeps its lines under a finger; the day lies over them (shorter words would let the chart jump up) */}
          <View>
            <View testID="price-rest" accessibilityElementsHidden={!!h} importantForAccessibility={h ? "no-hide-descendants" : "auto"} style={{ opacity: h ? 0 : 1 }}>{read(last, false)}</View>
            {h && <View testID="price-read" style={{ position: "absolute", top: 0, left: 0, right: 0, flexDirection: "row", flexWrap: "wrap", columnGap: t.space[4] }}>{read(h, true)}</View>}
          </View>
          <GestureDetector gesture={gesture}>
            <View accessible accessibilityRole="image" accessibilityLabel={`Price ${px(last.close)} at the last close${last.avg !== null ? `, 100-day average ${px(last.avg)}` : ""}${first && `; f${first.slice(1).replace(" ·", ",")}`}`}
              onLayout={(e) => setW(e.nativeEvent.layout.width)} style={{ height: H }}>
              {w > 0 && <>
                <Svg width={w} height={H} style={{ position: "absolute" }}>
                  {avg ? <Path d={avg} fill="none" stroke={t.c.control} strokeWidth={1} /> : null}
                  <Path d={line} fill="none" stroke={t.c.ink} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
                  {first !== "" && <Circle cx={x(mi)} cy={y(pts[mi].close)} r={4} fill={t.c.ink} stroke={t.c.surface} strokeWidth={2} />}
                  {h && index !== null && <><Line x1={x(index)} x2={x(index)} y1={M.t} y2={H - M.b} stroke={t.c.stale} strokeWidth={1} strokeDasharray="3 3" /><Circle cx={x(index)} cy={y(h.close)} r={4} fill={t.c.ink} stroke={t.c.surface} strokeWidth={2} /></>}
                </Svg>
                {[rawLo, rawHi].map((v) => <T key={v} size="cap" tone="text2" maxFontSizeMultiplier={1.1} style={{ position: "absolute", left: 0, width: M.l - 6, textAlign: "right", top: y(v) - 9 }}>{px(v)}</T>)}
                {first !== "" && <T size="cap" numberOfLines={1} maxFontSizeMultiplier={1.1} style={{ position: "absolute", top: Math.max(y(pts[mi].close) - 26, 0), left: Math.max(0, Math.min(x(mi) + 8, w - first.length * 7.5)) }}>{first}</T>}
              </>}
            </View>
          </GestureDetector>
          <View style={{ flexDirection: "row", justifyContent: "space-between", paddingLeft: M.l, paddingRight: M.r }}><T size="cap" tone="text2">{dm(pts[0].session)}</T><T size="cap" tone="text2">{dm(last.session)}</T></View>
        </>
      )}
    </View>
  );
}
