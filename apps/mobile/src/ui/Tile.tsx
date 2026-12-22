// The web's filled tiles (components/Tiles.tsx): a tile that leads somewhere or opens a sheet, an icon on its tinted
// square, a card's title line, the small pictures. Decorative parts are hidden from screen readers: the words say it all.
import { LinearGradient } from "expo-linear-gradient";
import type { ReactNode } from "react";
import { View } from "react-native";
import Svg, { Circle, Path, Polygon, Polyline, Rect } from "react-native-svg";
import { type Shape, TILE_ICON, type TileIcon, miniChart } from "@kaibot/shared/tileicons";
import { type Tone, useTheme } from "../theme";
import { Icon } from "./Icon";
import { Press } from "./Press";
import { T } from "./Text";

const hidden = { accessibilityElementsHidden: true, importantForAccessibility: "no-hide-descendants" } as const;

/** An icon on its tinted square: 36, "s" 28, "l" 48. `d`: a tile icon's name or any 24-box path. `tick`: a check inside a shield. */
export function IconChip({ icon, tone = "blue", size, tick, colors, tinted = false }: { icon: TileIcon | (string & {}); tone?: Tone; size?: "s" | "l"; tick?: boolean; /** a hue of its own: the icon and its line */ colors?: { c: string; l: string; t?: string }; /** on a plain surface: its own tint behind the icon */ tinted?: boolean }) {
  const t = useTheme(), k = colors ?? t.tone(tone), box = size === "s" ? 28 : size === "l" ? 48 : 36, px = size === "s" ? 15 : size === "l" ? 26 : 19;
  const d = (TILE_ICON as Record<string, string>)[icon] ?? icon;
  return (
    <View {...hidden} style={{ width: box, height: box, borderRadius: size === "s" ? t.radius.tag : size === "l" ? t.radius.row : t.radius.input, borderWidth: 1, borderColor: k.l, backgroundColor: tinted ? k.t ?? t.c.surface2 : `${t.c.paper}80`, alignItems: "center", justifyContent: "center" }}>
      <Icon d={tick ? `${d} M8.5 12 L11 14.5 L15.5 9.5` : d} size={px} color={k.c} />
    </View>
  );
}
/** A card's title line: the chip, then the heading. */
export function CardHead({ icon, tone = "blue", children, right }: { icon: TileIcon | (string & {}); tone?: Tone; children: string; right?: ReactNode }) {
  const t = useTheme();
  return <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], marginBottom: t.space[1] }}><IconChip icon={icon} tone={tone} /><T weight="600" accessibilityRole="header" style={{ flex: 1 }}>{children}</T>{right}</View>;
}
export interface TileCardProps { title: string; sub?: ReactNode; tone?: Tone; /** a profile's own fill and line */ colors?: [string, string]; line?: string; ink?: string; lead?: ReactNode; pic?: ReactNode; end?: ReactNode;
  onPress?: () => void; /** a way on (a page) or a sheet */ role?: "link" | "button"; big?: boolean; selected?: boolean; chevron?: boolean; testID?: string; accessibilityLabel?: string }
export function TileCard({ title, sub, tone = "blue", colors, line, ink, lead, pic, end, onPress, role = "button", big = false, selected = false, chevron = !!onPress, testID, accessibilityLabel }: TileCardProps) {
  const t = useTheme(), k = t.tone(tone);
  const inner = (
    <LinearGradient colors={colors ?? [k.f, k.t]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 0.6 }}
      style={{ flexDirection: "row", alignItems: "center", gap: t.space[4], minHeight: big ? 112 : t.size.row, paddingVertical: t.space[3], paddingHorizontal: t.space[4], borderWidth: selected ? 2 : 1, borderColor: selected ? ink ?? k.c : line ?? k.l, borderRadius: t.radius.row, overflow: "hidden" }}>
      {lead}
      <View style={{ flex: 1, minWidth: 0, gap: 2 }}>
        <T weight="600" size={big ? "lg" : "md"}>{title}</T>
        {typeof sub === "string" ? <T size="sm" tone="text2">{sub}</T> : sub}
      </View>
      {end}{pic}
      {chevron && <Icon d="chevron" size={18} color={ink ?? k.c} />}
    </LinearGradient>
  );
  return onPress ? <Press onPress={onPress} accessibilityRole={role} testID={testID} accessibilityLabel={accessibilityLabel}>{inner}</Press> : <View accessible testID={testID} accessibilityLabel={accessibilityLabel}>{inner}</View>;
}
/** A picture from shared shapes (lib/tileicons.ts PIC, profiles/ill.ts), in one hue. */
export function Picture({ shapes, hue, size = 56 }: { shapes: Shape[]; hue: string; size?: number }) {
  const t = useTheme(), ink = { c: hue, k: t.c.paper, w: t.c.ink };
  return (
    <Svg {...hidden} width={size} height={size} viewBox="0 0 96 96">
      {shapes.map((s, i) => "d" in s ? <Path key={i} d={s.d} fill={s.s ? "none" : ink[s.c]} stroke={s.s ? ink[s.c] : undefined} strokeWidth={s.s} strokeLinecap="round" strokeLinejoin="round" />
        : "r" in s ? <Circle key={i} cx={s.cx} cy={s.cy} r={s.r} fill={ink[s.c]} /> : <Rect key={i} x={s.x} y={s.y} width={s.w} height={s.h} rx={s.rx} fill={ink[s.c]} />)}
    </Svg>
  );
}
export function MiniChart({ values, tone = "cyan" }: { values: number[]; tone?: Tone }) {
  const t = useTheme(), m = miniChart(values), k = t.tone(tone);
  return m && <Svg {...hidden} width={88} height={41} viewBox="0 0 116 54"><Polygon points={m.area} fill={k.c} opacity={0.28} /><Polyline points={m.line} fill="none" stroke={k.c} strokeWidth={3} strokeLinejoin="round" strokeLinecap="round" /><Circle cx={m.end.x} cy={m.end.y} r={4} fill={t.c.ink} /></Svg>;
}
/** The page's one status sentence as a banner (the web's `.ti-panel`). */
export function TonePanel({ tone, start, children, alert = false }: { tone: Tone; start?: ReactNode; children: ReactNode; alert?: boolean }) {
  const t = useTheme(), k = t.tone(tone);
  return (
    <View accessibilityRole={alert ? "alert" : undefined} accessibilityLiveRegion={alert ? "polite" : "none"}>
      <LinearGradient colors={[k.f, k.t]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 0.6 }} style={{ flexDirection: "row", alignItems: "center", gap: t.space[4], paddingVertical: t.space[3], paddingHorizontal: t.space[4], borderWidth: 1, borderColor: k.l, borderRadius: t.radius.row }}>
        {start}<View style={{ flex: 1, gap: 2 }}>{children}</View>
      </LinearGradient>
    </View>
  );
}
/** A small heading over a group (the web's `.section-h`). */
export const SectionHead = ({ children }: { children: string }) => <T size="cap" tone="text3" weight="700" caps accessibilityRole="header">{children}</T>;
