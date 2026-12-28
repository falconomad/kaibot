// The plain cards of the clean-up (owner, 22 Dec 2026; values: cleanup.md 1), the web's components/Cards.tsx under the same
// names and props: one list card with rows, a section's head, the status card with its ring, three facts under a hairline,
// one card for "nothing here", an error or loading. The colour lives in the small icon squares and the state words.
import { openPage } from "@/openPage";
import { Children, Fragment, type ReactNode, isValidElement, useEffect } from "react";
import { useRouter } from "expo-router";
import { Linking, View, useWindowDimensions } from "react-native";
import Animated, { useAnimatedStyle, useSharedValue, withTiming } from "react-native-reanimated";
import Svg, { Circle } from "react-native-svg";
import { CARD_ICON, type CardIcon, STATE_MARK, type StateTone } from "@kaibot/shared/cardicons";
import { TILE_ICON, type TileIcon } from "@kaibot/shared/tileicons";
import { type Tone, useTheme } from "../theme";
import { useArrival } from "./arrive";
import { Icon } from "./Icon";
import { Press } from "./Press";
import { Bar } from "./Skeleton";
import { MAX_SCALE, T } from "./Text";
import { timing, useStill } from "./motion";
import { face } from "./platform";

/** An icon's name in either set, or any path on a 24 box. */
export type IconD = TileIcon | CardIcon | (string & {});
const ICONS: Record<string, string> = { ...TILE_ICON, ...CARD_ICON };
const path = (d: IconD) => ICONS[d] ?? d;
const hidden = { accessibilityElementsHidden: true, importantForAccessibility: "no-hide-descendants" } as const;
const CORNER = 20;
const useCard = () => { const t = useTheme(); return { backgroundColor: t.c.surface, borderWidth: 1, borderColor: t.c.line, borderRadius: CORNER, overflow: "hidden" as const }; };

/** The rows of `children`, fragments opened, so the line stands between any two. */
const flat = (n: ReactNode): ReactNode[] => Children.toArray(n).flatMap((c) => (isValidElement<{ children?: ReactNode }>(c) && c.type === Fragment ? flat(c.props.children) : [c]));
export function ListCard({ children, label, testID }: { children: ReactNode; label?: string; testID?: string }) {
  const t = useTheme(), card = useCard();
  return <Animated.View entering={useArrival()} style={card} accessibilityLabel={label} testID={testID}>{flat(children).map((c, i) => <View key={isValidElement(c) && c.key !== null ? c.key : i} style={i ? { borderTopWidth: 1, borderTopColor: t.c.line } : undefined}>{c}</View>)}</Animated.View>;
}

export interface RowState { tone: StateTone; word: string; /** when it was so */ time?: string | null; /** another mark than the tone's own */ mark?: StateTone }
export interface ListRowProps { icon?: IconD; tone?: Tone; /** in place of the icon: a company's tile, a picture */ lead?: ReactNode; title: ReactNode; sub?: ReactNode;
  state?: RowState; end?: ReactNode; /** a page */ to?: string; /** an address outside the app: opens in the browser */ href?: string; /** a sheet */ onPress?: () => void; /** a command at once, no page or sheet: no chevron */ onAct?: () => void; /** false: a row that opens its sheet without one */ chevron?: boolean; /** opens in place, under the card */ expanded?: boolean; danger?: boolean; selected?: boolean; label?: string; hint?: string; testID?: string;
  /** a second control beside the row, outside its target (a draft's "…") */ extra?: ReactNode }

export function CardChip({ icon, tone = "grey", big = false }: { icon: IconD; tone?: Tone; big?: boolean }) {
  const t = useTheme(), k = t.tone(tone), box = big ? 56 : 36;
  return <View {...hidden} style={{ width: box, height: box, borderRadius: big ? t.radius.row : t.radius.input, borderWidth: 1, borderColor: k.l, backgroundColor: k.t, alignItems: "center", justifyContent: "center" }}><Icon d={path(icon)} size={big ? 28 : 20} color={k.c} /></View>;
}

/** A row of 92 with a picture (More). */
export const Big = ({ children }: { children: ReactNode }) => <View style={{ minHeight: 92, justifyContent: "center" }}>{children}</View>;
/** 13 pt words under a list. */
export const Note = ({ children, mid = false }: { children: ReactNode; mid?: boolean }) => <T size="cap" tone="text2" style={{ marginHorizontal: 2, textAlign: mid ? "center" : "left" }}>{children}</T>;

/** One row; the whole row is the target. The chevron shows only where a tap leads somewhere. */
export function ListRow({ icon, tone = "grey", lead, title, sub, state, end, to, href, onPress, onAct, chevron = true, expanded, danger, selected, label, hint, testID, extra }: ListRowProps) {
  const t = useTheme(), router = useRouter(), go = to ? () => router.push(to as never) : href ? () => { void Linking.openURL(href); } : onPress ?? onAct;
  const box = { flexDirection: "row" as const, alignItems: "center" as const, gap: t.space[3], minHeight: 60, paddingVertical: 11, paddingHorizontal: 14, backgroundColor: selected && !onAct ? t.c.surface2 : undefined };
  const inside = (<>
    {lead ?? (icon ? <CardChip icon={icon} tone={tone} /> : null)}
    <View style={{ flex: 1, minWidth: 0 }}>
      {typeof title === "string" ? <T size="sm" weight="600" tone={danger ? "down" : "text"}>{title}</T> : title}
      {typeof sub === "string" ? <T size="cap" tone="text2">{sub}</T> : sub}
    </View>
    {state && <View style={{ maxWidth: "46%", alignItems: "flex-end" }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[1] }}><Icon d={STATE_MARK[state.mark ?? state.tone]} size={14} stroke={3} color={t.tone(state.tone).c} /><T size="cap" weight="600" style={{ color: t.tone(state.tone).c, flexShrink: 1, textAlign: "right" }}>{state.word}</T></View>
      {state.time ? <T size="cap" tone="text2">{state.time}</T> : null}</View>}
    {end}
    {go && chevron && !onAct && <View style={expanded ? { transform: [{ rotate: "90deg" }] } : undefined}><Icon d="chevron" size={18} color={t.c.text3} /></View>}
  </>);
  const row = go ? <Press scale={0.985} onPress={go} accessibilityRole={to || href ? "link" : "button"} accessibilityState={selected === undefined && expanded === undefined ? undefined : { selected, expanded }} accessibilityLabel={label} accessibilityHint={hint ?? (href ? "Opens in the browser" : undefined)} testID={testID} style={[box, extra ? { flex: 1, paddingRight: t.space[1] } : undefined]}>{inside}</Press>
    : <View accessible={!end || label !== undefined} accessibilityLabel={label} testID={testID} style={[box, extra ? { flex: 1, paddingRight: t.space[1] } : undefined]}>{inside}</View>;
  return extra ? <View style={{ flexDirection: "row", alignItems: "stretch" }}>{row}{extra}</View> : row;
}

/** A group's heading, with a count or one small way on at its right. */
export function SectionHead({ children, count, countTone, action }: { children: string; count?: string; countTone?: Tone; action?: { label: string; /** its name for a screen reader, when the words alone do not say it */ spoken?: string; to?: string; onPress?: () => void; /** it opens another page: an arrow after the words */ go?: boolean } }) {
  const t = useTheme();
  return (
    <Animated.View entering={useArrival()} style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: t.space[3], marginTop: t.space[2], marginBottom: -6, marginHorizontal: 2 }}>
      <T weight="600" accessibilityRole="header" style={count ? { flexShrink: 0, maxWidth: "62%" } : { flexShrink: 1 }}>{children}</T>
      {count ? <T size="cap" weight="500" tone="text2" style={[{ flexShrink: 1, textAlign: "right" }, countTone && { color: t.tone(countTone).c }]}>{count}</T> : null}
      {action && <Press accessibilityRole={action.to ? "link" : "button"} accessibilityLabel={action.spoken ?? action.label} onPress={action.to ? () => openPage(action.to as never) : action.onPress} style={{ minHeight: t.size.tap, minWidth: t.size.tap, marginVertical: -t.space[3], flexDirection: "row", justifyContent: "flex-end", alignItems: "center", gap: 2 }}><T size="sm" weight="500" tone="accent">{action.label}</T>{action.go && <Icon d="chevron" size={16} stroke={2.2} color={t.c.accentText} />}</Press>}
    </Animated.View>
  );
}

export interface CardFact { label: string; value: string; /** on its way: a grey bar in its place */ wait?: boolean; icon?: IconD; tone?: Tone; /** the value's own colour: an old check-in */ valueTone?: Tone }
/** Three facts under a card's head. `widths`: the outer two fixed, as on the status card. */
export function FactStrip({ facts, fixed = false }: { facts: CardFact[]; fixed?: boolean }) {
  const t = useTheme(), w = useWindowDimensions(), big = w.fontScale > 1.1, icons = w.width > 360 && !big;
  return (
    <View style={{ flexDirection: big ? "column" : "row", borderTopWidth: 1, borderTopColor: t.c.line }}>
      {facts.map((f, i) => (
        <View key={f.label} accessible accessibilityLabel={`${f.label}: ${f.value}`} style={[{ paddingTop: big ? t.space[2] : 11, paddingBottom: big ? t.space[2] : t.space[3], paddingLeft: i && !big ? 9 : 14, paddingRight: t.space[1], borderColor: t.c.line },
          i > 0 && (big ? { borderTopWidth: 1 } : { borderLeftWidth: 1 }), big ? { flexDirection: "row", justifyContent: "space-between", gap: t.space[3], paddingRight: 14 } : fixed && i !== 1 ? { width: i ? 112 : 106 } : { flex: 1, minWidth: 0 }]}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[1] }}>{f.icon && icons ? <Icon d={path(f.icon)} size={14} color={t.tone(f.tone ?? "grey").c} /> : null}<T size="cap" tone="text2" style={{ letterSpacing: -0.13 }}>{f.label}</T></View>
          {f.wait ? <View style={{ height: 20 * Math.min(w.fontScale, MAX_SCALE), justifyContent: "center" }}><Bar w={72} /></View> : <T size="sm" weight="600" style={[{ fontSize: 14.5, lineHeight: 20, flexShrink: 1 }, f.valueTone && { color: t.tone(f.valueTone).c }]}>{f.value}</T>}
        </View>))}
    </View>
  );
}

const ROUND = 2 * Math.PI * 35;
function Ring({ tone, icon, share = 0.25 }: { tone: Tone; icon?: IconD; share?: number }) {
  const t = useTheme(), k = t.tone(tone), still = useStill(), a = useSharedValue(still || !icon ? 1 : 0);
  useEffect(() => { if (!still && icon) a.set(withTiming(1, timing("slow"))); }, [a, icon, still]);
  const turn = useAnimatedStyle(() => ({ transform: [{ rotate: `${(a.get() - 1) * 270}deg` }] }));
  return (
    <View {...hidden} style={{ width: 76, height: 76, alignItems: "center", justifyContent: "center" }}>
      <Svg width={76} height={76} viewBox="0 0 76 76" style={{ position: "absolute" }}><Circle cx={38} cy={38} r={35} stroke={k.l} strokeWidth={2} fill="none" /><Circle cx={38} cy={38} r={27} fill={k.t} /></Svg>
      {icon ? <><Animated.View style={[{ position: "absolute", width: 76, height: 76 }, turn]}><Svg width={76} height={76} viewBox="0 0 76 76">{share > 0 && <Circle cx={38} cy={38} r={35} transform="rotate(-90 38 38)" stroke={k.c} strokeWidth={3.5} strokeLinecap="round" fill="none" strokeDasharray={[Math.min(1, share) * ROUND, ROUND]} />}</Svg></Animated.View><View style={{ position: "absolute" }}><Icon d={path(icon)} size={32} stroke={1.9} color={k.c} /></View></> : null}
    </View>
  );
}
/** A page's one state: the ring with its icon, the word, one sentence, the facts. `loading` keeps its height. */
export function StatusCard({ tone, icon, title, line, facts, onPress, loading = false, label, share, children, testID }: { tone: Tone; icon: IconD; title: string; line?: string; facts?: CardFact[];
  /** how much of the ring is filled, 0 to 1 (a result: never an alert) */ share?: number; /** rows under the head */ children?: ReactNode;
  onPress?: () => void; loading?: boolean; label?: string; testID?: string }) {
  const t = useTheme(), card = useCard();
  const box = { flexDirection: "row" as const, alignItems: "center" as const, gap: t.space[4], paddingVertical: t.space[4], paddingLeft: t.space[4], paddingRight: t.space[3] };
  const inside = (<>
    <Ring key={loading ? "wait" : `${tone}${icon}`} tone={loading ? "grey" : tone} icon={loading ? undefined : icon} share={share} />
    <View style={{ flex: 1, minWidth: 0, gap: loading ? t.space[2] : 3 }}>
      {loading ? <><Bar w="45%" h={22} /><Bar w="80%" h={14} /></> : <>
        <T maxFontSizeMultiplier={MAX_SCALE} style={{ fontSize: 24, lineHeight: 28, letterSpacing: -0.24, fontFamily: face("600") }}>{title}</T>
        {line ? <T size="sm" tone="text2" style={{ lineHeight: 20 }}>{line}</T> : null}</>}
    </View>
    {onPress && !loading ? <Icon d="chevron" size={18} color={t.c.text3} /> : null}
  </>);
  const said = line ? `${title}. ${line}` : title, alert = tone === "red" && share === undefined && !loading;
  return (
    <View style={card} testID={testID} accessibilityLiveRegion={alert ? "assertive" : "none"}>
      {onPress && !loading ? <Press scale={0.985} onPress={onPress} accessibilityLabel={said} accessibilityHint="Opens the details" style={box}>{inside}</Press>
        : <View accessible accessibilityRole={loading ? "progressbar" : alert ? "alert" : undefined} accessibilityLabel={loading ? label ?? "Loading" : said} style={box}>{inside}</View>}
      {facts && <FactStrip fixed facts={facts} />}
      {flat(children).map((c, i) => <View key={i} style={{ borderTopWidth: 1, borderTopColor: t.c.line }}>{c}</View>)}
    </View>
  );
}

/** Nothing here yet, or an error: what it is, what comes next, one way on. */
export function StateCard({ icon = "empty", tone = "grey", title, children, action }: { icon?: IconD; tone?: Tone; title: string; children?: ReactNode; action?: ReactNode }) {
  const t = useTheme(), card = useCard();
  return (
    <View accessibilityRole={tone === "amber" || tone === "red" ? "alert" : undefined} style={[card, { alignItems: "center", gap: t.space[2], paddingVertical: 26, paddingHorizontal: 22 }]}>
      <CardChip big icon={icon} tone={tone} /><T weight="600" style={{ textAlign: "center" }} accessibilityRole="header">{title}</T>
      {typeof children === "string" ? <T size="sm" tone="text2" style={{ textAlign: "center" }}>{children}</T> : children}{action}
    </View>
  );
}

/** The place of a row that is still on its way. */
export function RowWait({ line = true }: { line?: boolean }) {
  const t = useTheme();
  return (
    <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: 60, paddingHorizontal: 14, borderTopWidth: line ? 1 : 0, borderTopColor: t.c.line }}>
      <Bar w={36} h={36} s="box" /><View style={{ flex: 1, gap: t.space[2] }}><Bar w="40%" h={12} /><Bar w="65%" h={10} /></View></View>
  );
}
/** A list card at its final height while its rows load. */
export function ListLoading({ rows = 4, label = "Loading" }: { rows?: number; label?: string }) {
  const card = useCard();
  return <View accessible accessibilityRole="progressbar" accessibilityLabel={label} style={card}>{Array.from({ length: rows }, (_, i) => <RowWait key={i} line={i > 0} />)}</View>;
}
