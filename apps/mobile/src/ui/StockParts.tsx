// What Portfolio, a stock's sheet, a trade and Activity share in the clean-up (the web's components/StockParts.tsx): a
// stock's row, its result as a small chip, a row that opens in place, and the bar from the price paid to the price now.
import { type ReactNode, useEffect, useState } from "react";
import { View, useWindowDimensions } from "react-native";
import Animated, { useAnimatedStyle, useSharedValue, withTiming } from "react-native-reanimated";
import { CARD_ICON } from "@kaibot/shared/cardicons";
import { TILE_ICON } from "@kaibot/shared/tileicons";
import { type Tone, useTheme } from "../theme";
import { CardChip, type IconD, ListRow } from "./Cards";
import { CompanyTile } from "./CompanyTile";
import { Icon } from "./Icon";
import { Press } from "./Press";
import { Figure, T } from "./Text";
import { Tick } from "./Tick";
import { timing, useStill } from "./motion";

export const FLASK = "M9 3h6M10 3v6l-5 9a2 2 0 0 0 1.8 3h10.4a2 2 0 0 0 1.8-3l-5-9V3M7.5 15h9";
/** The experiment's mark after a rule's name; the row's label says it in words. */
export function Flask() { const t = useTheme(); return <Icon d={FLASK} size={14} color={t.c.ai} />; }

/** A gain or a loss as a chip; its sign and arrow say it too. */
export function Change({ v, from, children }: { v: number | null | undefined; from?: string; children: string }) {
  const t = useTheme();
  return <Tick end value={v ?? null} from={from}><View style={{ borderRadius: t.radius.pill, paddingHorizontal: t.space[2], paddingVertical: 2, backgroundColor: !v ? t.c.surface2 : v > 0 ? t.c.gainTint : t.c.lossTint }}><Figure v={v} size="cap" weight="600" numberOfLines={1}>{children}</Figure></View></Tick>;
}

/** One stock: its tile, its name, one grey line (cut with dots; the sheet has all of it), what stands at the right.
 *  `rule`: a rule's name before the line, with the flask when it is an experiment. `label`: all of it in words. */
export function StockRow({ symbol, name, lead, rule, flask = false, sub, lines = 1, more, end, onPress, label }: { symbol: string; name: string; lead?: ReactNode; rule?: string | null; flask?: boolean; sub: string; lines?: 1 | 3; more?: ReactNode; end: ReactNode; onPress?: () => void; label: string }) {
  const big = useWindowDimensions().fontScale > 1.15; // large text: the rule and the reason each get a line, not half of one
  const line = (x: string) => <T size="cap" tone="text2" numberOfLines={lines === 1 ? 1 : undefined} style={{ flexShrink: 1 }}>{x}</T>;
  return (
    <ListRow lead={lead ?? <CompanyTile symbol={symbol} size={40} />} chevron={false} onPress={onPress} label={label} hint={onPress ? "Opens the details" : undefined}
      title={<T size="sm" weight="600" numberOfLines={2}>{name}</T>}
      sub={<>{flask || rule ? <View style={{ flexDirection: "row", flexWrap: big ? "wrap" : "nowrap", alignItems: "center", columnGap: 4 }}>{rule ? <T size="cap" tone="text2" numberOfLines={1} style={{ flexShrink: 1 }}>{rule}</T> : null}{flask && <Flask />}{line(rule ? `· ${sub}` : sub)}</View> : line(sub)}{more}</>}
      end={<View style={{ alignItems: "flex-end", gap: 2, maxWidth: "46%" }}>{end}</View>} />
  );
}

/** A row that opens in place. */
export function FoldRow({ icon, tone, title, sub, open: first = false, children, testID }: { icon: IconD; tone: Tone; title: string; sub?: string; open?: boolean; children: ReactNode; testID?: string }) {
  const t = useTheme(), still = useStill(), [open, setOpen] = useState(first), r = useSharedValue(first ? 1 : 0);
  useEffect(() => { r.set(still ? Number(open) : withTiming(Number(open), timing("base"))); }, [open, r, still]);
  const turn = useAnimatedStyle(() => ({ transform: [{ rotate: `${r.get() * 90}deg` }] }));
  return (
    <View testID={testID}>
      <Press scale={0.985} onPress={() => setOpen(!open)} accessibilityState={{ expanded: open }} accessibilityLabel={sub ? `${title}, ${sub}` : title} style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: 60, paddingVertical: 11, paddingHorizontal: 14 }}>
        <CardChip icon={({ ...TILE_ICON, ...CARD_ICON } as Record<string, string>)[icon] ?? icon} tone={tone} />
        <View style={{ flex: 1, minWidth: 0 }}><T size="sm" weight="600">{title}</T>{sub ? <T size="cap" tone="text2">{sub}</T> : null}</View>
        <Animated.View style={turn}><Icon d="chevron" size={18} color={t.c.text3} /></Animated.View>
      </Press>
      {open && <View style={{ paddingHorizontal: t.space[4], paddingBottom: t.space[4], gap: t.space[3] }}>{children}</View>}
    </View>
  );
}

/** A fact as a row: its name at the left, its value at the right. */
export function FactRow({ icon, tone, k, sub, children }: { icon: IconD; tone: Tone; k: string; sub?: string; children: ReactNode }) {
  return <ListRow icon={icon} tone={tone} title={k} sub={sub} label={typeof children === "string" ? `${k}: ${children}${sub ? `, ${sub}` : ""}` : undefined}
    end={<View style={{ maxWidth: "60%" }}>{typeof children === "string" ? <T size="sm" weight="600" style={{ textAlign: "right" }}>{children}</T> : children}</View>} />;
}

/** The price paid and the price now, on one bar. */
export function PaidNow({ at, paid, now, nowLabel }: { at: { paid: number; now: number; up: boolean } | null; paid: string; now: string; nowLabel: string }) {
  const t = useTheme(), c = at?.up ? t.c.gain : t.c.loss, dot = (x: number, fill: string) => <View style={{ position: "absolute", left: `${x * 100}%`, top: -4, marginLeft: -7, width: 14, height: 14, borderRadius: 7, borderWidth: 2, borderColor: t.c.surface, backgroundColor: fill }} />;
  return (
    <View accessible accessibilityLabel={`Bought at ${paid}, ${nowLabel.toLowerCase()} ${now}`} style={{ gap: t.space[3] }}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", gap: t.space[3] }}>
        <View><T size="cap" tone="text2">Bought</T><T size="sm" weight="600">{paid}</T></View>
        <View style={{ alignItems: "flex-end" }}><T size="cap" tone="text2">{nowLabel}</T><T size="sm" weight="600" style={at ? { color: c } : undefined}>{now}</T></View>
      </View>
      {at && <View style={{ height: 6, borderRadius: 3, backgroundColor: t.c.surface2, marginVertical: t.space[1] }}>
        <View style={{ position: "absolute", left: `${Math.min(at.paid, at.now) * 100}%`, width: `${Math.abs(at.now - at.paid) * 100}%`, top: 0, bottom: 0, backgroundColor: c }} />{dot(at.paid, t.c.text2)}{dot(at.now, t.c.text)}</View>}
    </View>
  );
}
/** Said once under a list whose rows carry the flask. */
export function ExpNotes({ notes }: { notes: string[] }) {
  const t = useTheme();
  return <>{notes.map((n) => <View key={n} accessible style={{ flexDirection: "row", alignItems: "center", gap: t.space[2], marginHorizontal: 2 }}><Flask /><T size="cap" tone="ai" style={{ flex: 1 }}>{n}</T></View>)}</>;
}
