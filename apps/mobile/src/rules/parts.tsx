// The small pieces of the Rules screens: the web's .banner, .rules-note, .rules-label, .gc cards, choices and <details>,
// on the kit. A hue is a label, never a meaning: a word or a tick is always beside it.
import { LinearGradient } from "expo-linear-gradient";
import { Children, type ComponentRef, type ReactNode, type RefObject, useEffect, useRef, useState } from "react";
import { AccessibilityInfo, type StyleProp, View, type ViewStyle, useWindowDimensions } from "react-native";
import { HUE_ICONS, type IconName } from "@kaibot/shared/hueIcons";
import { type HueColours, useTheme } from "../theme";
import { Button, type ButtonProps } from "../ui/Button";
import { Tick } from "../ui/Picked";
import { Icon } from "../ui/Icon";
import { Press } from "../ui/Press";
import { T, type TProps } from "../ui/Text";
import { TileStack } from "../ui/TileStack";
import { buzz } from "../ui/platform";

/** The web's max-height of a "short" window, and how wide two cards beside each other must be at least. */
export const HueIcon = ({ name, size = 18, color, stroke }: { name: IconName; size?: number; color?: string; stroke?: number }) => <Icon d={HUE_ICONS[name]} size={size} color={color} stroke={stroke} />;
export const Note = ({ children, tone = "text2", ...p }: TProps) => <T size="sm" tone={tone} {...p}>{children}</T>;
export const Label = ({ children, ...p }: TProps) => <T size="cap" weight="600" tone="text2" {...p}>{children}</T>;
/** A card's heading (the web's `.card h2`: the body's size). */
export const H2 = ({ children, ...p }: TProps) => <T weight="600" accessibilityRole="header" {...p}>{children}</T>;
export const Alert = ({ children }: { children: ReactNode }) => <T size="sm" tone="down" accessibilityRole="alert" accessibilityLiveRegion="polite">{children}</T>;
/** Says a change a sighted reader sees (the web's role="status"). */
export const say = (words: string) => { if (words) AccessibilityInfo.announceForAccessibility(words); };
/** Moves the screen reader to a heading or a message. */
export type ViewRef = ComponentRef<typeof View>;
export const focusOn = (r: RefObject<ViewRef | null>) => { if (r.current && "sendAccessibilityEvent" in AccessibilityInfo) AccessibilityInfo.sendAccessibilityEvent(r.current, "focus"); };
/** `words` is said each time it changes, not when it first shows. */
export function useSaid(words: string) {
  const was = useRef(words);
  useEffect(() => { if (words !== was.current) { was.current = words; say(words); } }, [words]);
}

export function Banner({ children, tone, style, alert = false }: { children: ReactNode; tone?: "loss" | "warn"; style?: StyleProp<ViewStyle>; alert?: boolean }) {
  const t = useTheme();
  const [bg, line] = tone === "loss" ? [t.c.lossTint, t.c.lossLine] : tone === "warn" ? [t.c.warnTint, t.c.warnLine] : [t.c.surface, t.c.line];
  return (
    <View accessibilityRole={alert ? "alert" : undefined} accessibilityLiveRegion={alert ? "polite" : "none"} style={[{ borderWidth: 1, borderColor: line, backgroundColor: bg, borderRadius: t.radius.row, paddingHorizontal: t.space[5], paddingVertical: t.space[4], gap: t.space[2] }, style]}>
      {typeof children === "string" ? <T size="sm">{children}</T> : children}
    </View>
  );
}
/** One group of the page: its small heading and what is under it. */
export function Group({ title, children }: { title: string; children: ReactNode }) {
  const t = useTheme();
  return <View style={{ gap: t.space[3], marginTop: t.space[2] }}><T size="cap" weight="700" caps tone="text3" accessibilityRole="header" accessibilityLabel={title}>{title}</T>{children}</View>;
}
/** The round "i" that opens an explanation. */
export function InfoButton({ label, onPress }: { label: string; onPress: () => void }) {
  const t = useTheme();
  return (
    <Press onPress={onPress} accessibilityLabel={label} style={{ width: t.size.tap, height: t.size.tap, alignItems: "center", justifyContent: "center" }}>
      <View style={{ width: 30, height: 30, borderRadius: 15, borderWidth: 1, borderColor: t.c.control, alignItems: "center", justifyContent: "center" }}><T size="sm" weight="600" style={{ fontStyle: "italic" }}>i</T></View>
    </Press>
  );
}
/** The web's <details>: a line that opens what is under it. `open` changes when the facts change (a refused ticker). */
export function Disclosure({ title, children, open: first = false, head, style, a11y }: { title?: ReactNode; /** drawn in place of a plain title */ head?: ReactNode; children: ReactNode; open?: boolean; style?: StyleProp<ViewStyle>; a11y?: string }) {
  const t = useTheme(), [open, setOpen] = useState(first), [was, setWas] = useState(first);
  if (first !== was) { setWas(first); if (first) setOpen(true); }
  return (
    <View style={style}>
      <Press scale={0.99} onPress={() => setOpen(!open)} accessibilityState={{ expanded: open }} accessibilityLabel={a11y ?? (typeof title === "string" ? title : undefined)} style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: t.size.tap }}>
        <View style={{ flex: 1 }}>{head ?? <T size="sm" weight="600">{title}</T>}</View>
        <View style={{ transform: [{ rotate: open ? "180deg" : "0deg" }] }}><Icon d="chevronDown" size={16} /></View>
      </Press>
      {open && <View style={{ paddingBottom: t.space[3], gap: t.space[2] }}>{children}</View>}
    </View>
  );
}
/** Equal columns, row by row, each row as high as its highest card. */
export function Grid({ cols, gap = 8, children }: { cols: number; gap?: number; children: ReactNode }) {
  const items = Children.toArray(children), rows: ReactNode[][] = [];
  for (let i = 0; i < items.length; i += cols) rows.push(items.slice(i, i + cols));
  return (
    <View style={{ gap }}>
      {rows.map((r, i) => <View key={i} style={{ flexDirection: "row", gap }}>{Array.from({ length: cols }, (_, k) => <View key={k} style={{ flex: 1, minWidth: 0 }}>{r[k] ?? null}</View>)}</View>)}
    </View>
  );
}
/** How many cards of at least `min` fit beside each other on this phone; larger text needs wider cards. */
export function useCols(min: number, gap = 8, sides = 32): number {
  const { width, fontScale } = useWindowDimensions();
  return Math.max(1, Math.floor((width - sides + gap) / (min * Math.max(1, Math.min(fontScale, 1.3)) + gap)));
}
/** A card in a hue: the tint runs out into the surface; picked, its frame takes the hue. */
export function HueCard({ hue, on = false, flat = false, children, onPress, style, disabled, ...a11y }: { hue?: HueColours; on?: boolean; /** one even tint (a picked choice), not one that runs out */ flat?: boolean; children: ReactNode; onPress?: () => void; style?: StyleProp<ViewStyle>; disabled?: boolean;
  accessibilityRole?: "button" | "radio" | "checkbox"; accessibilityLabel?: string; accessibilityHint?: string; accessibilityState?: object }) {
  const t = useTheme();
  const inner = (
    <LinearGradient colors={hue ? [hue.ht, flat ? hue.ht : t.c.surface] : [t.c.bg, t.c.bg]} locations={[0, 0.85]} start={{ x: 0, y: 0 }} end={{ x: 0.7, y: 1 }}
      style={[{ flexGrow: 1, minHeight: t.size.row, borderWidth: hue || on ? 2 : 1, margin: hue || on ? 0 : 1, borderColor: on ? hue?.h ?? t.c.text : hue?.hl ?? t.c.line, borderRadius: t.radius.row, padding: t.space[3], gap: t.space[2] }, style]}>{children}</LinearGradient>
  );
  return onPress ? <Press onPress={() => { buzz("tick"); onPress(); }} disabled={disabled} scale={0.98} style={{ flexGrow: 1 }} {...a11y}>{inner}</Press> : <View style={{ flexGrow: 1 }}>{inner}</View>;
}
/** One group of stocks as a card (the web's GroupCard): name, tiles, count, and a tick when picked. */
export function GroupBody({ name, symbols, meta, on, icon, hue, narrow = false, open = false }: { name: string; symbols: string[]; meta: string; on: boolean; icon?: IconName; hue: HueColours;
  /** two cards beside each other: three tiles and +N */ narrow?: boolean; /** picked: every tile, in rows */ open?: boolean }) {
  const t = useTheme(), small = narrow ? 28 : 32;
  return (
    <>
      <View style={{ flexDirection: "row", alignItems: narrow ? "center" : "flex-start", gap: narrow ? t.space[1] : t.space[2], minHeight: narrow ? 40 : 32 }}>
        {icon && <View style={{ width: small, height: small, borderRadius: narrow ? t.radius.tag : t.radius.input, backgroundColor: t.c.surface, alignItems: "center", justifyContent: "center" }}><HueIcon name={icon} color={hue.h} /></View>}
        <T size="sm" weight="600" style={{ flex: 1, lineHeight: 19, alignSelf: "center" }}>{name}</T>{!narrow && <Tick on={on} colour={hue.h} />}
      </View>
      <TileStack symbols={symbols} full={narrow ? 3 : 5} show={narrow ? 3 : 4} open={open} ring={hue.ht} />
      <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[1], minHeight: 24, marginTop: "auto" }}>
        <T size="cap" weight="600" style={{ flex: 1, color: hue.h }}>{meta}</T>{narrow && on && <Tick on colour={hue.h} />}
      </View>
    </>
  );
}
/** A label over what it names (the web's `dl.rule-lines` on a phone). */
export function Lines({ rows }: { rows: { label: string; text: ReactNode }[] }) {
  const t = useTheme();
  return <View style={{ gap: t.space[3] }}>{rows.map((l) => <View key={l.label} accessible style={{ gap: 2 }}><Label>{l.label}</Label>{typeof l.text === "string" ? <T>{l.text}</T> : l.text}</View>)}</View>;
}
/** The web's ordinary button: 44 high with the body's text size. */
export const Btn = (p: ButtonProps) => <Button small text="md" {...p} />;
export const Actions = ({ children }: { children: ReactNode }) => <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 12, alignItems: "center" }}>{children}</View>;
export const errText = (e: unknown) => String((e as Error)?.message ?? e ?? "");
