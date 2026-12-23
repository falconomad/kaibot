// The web's filled tiles (components/Tiles.tsx): a tile that leads somewhere or opens a sheet, an icon on its tinted
// square, a card's title line, the small pictures. Decorative parts are hidden from screen readers: the words say it all.
import type { ReactNode } from "react";
import { View } from "react-native";
import Svg, { Circle, Path, Rect } from "react-native-svg";
import { type Shape, TILE_ICON, type TileIcon } from "@kaibot/shared/tileicons";
import { type Tone, useTheme } from "../theme";
import { Icon } from "./Icon";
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
  return <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], marginBottom: t.space[1] }}><IconChip icon={icon} tone={tone} tinted /><T weight="600" accessibilityRole="header" style={{ flex: 1 }}>{children}</T>{right}</View>;
}
/** A picture from shared shapes (lib/tileicons.ts PIC, profiles/ill.ts), in one hue. */
export function Picture({ shapes, hue, size = 56 }: { shapes: Shape[]; hue: string; size?: number }) {
  // on a white card the white parts are grey, or the card would swallow them (the web's tiles.css .ti-pic)
  const t = useTheme(), light = t.scheme === "light", ink = light ? { c: hue, k: "#40454F", w: "#CDD1D9" } : { c: hue, k: t.c.paper, w: t.c.ink }, line = light ? { ...ink, w: "#40454F" } : ink;
  return (
    <Svg {...hidden} width={size} height={size} viewBox="0 0 96 96">
      {shapes.map((s, i) => "d" in s ? <Path key={i} d={s.d} fill={s.s ? "none" : ink[s.c]} stroke={s.s ? line[s.c] : undefined} opacity={s.o} strokeWidth={s.s} strokeLinecap="round" strokeLinejoin="round" />
        : "r" in s ? <Circle key={i} cx={s.cx} cy={s.cy} r={s.r} fill={ink[s.c]} opacity={s.o} /> : <Rect key={i} x={s.x} y={s.y} width={s.w} height={s.h} rx={s.rx} fill={ink[s.c]} opacity={s.o} />)}
    </Svg>
  );
}
