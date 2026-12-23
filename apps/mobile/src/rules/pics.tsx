// The rule builder's pictures (the web's components/builder/*), drawn from the shared numbers (lib/builderPics.ts,
// lib/signalPics.ts). Each picture is decoration or has its meaning in words beside it.
import { memo, useEffect, useRef, useState } from "react";
import { View, useWindowDimensions } from "react-native";
import Animated, { useAnimatedStyle, useSharedValue, withTiming } from "react-native-reanimated";
import Svg, { Path, Polyline, Rect } from "react-native-svg";
import { MARKET, SECTOR_OF, SLIP_MS, WALL, WALL_AS_OF, marketSay, nextMonth, slipLines } from "@kaibot/shared/builderPics";
import { companyName } from "@kaibot/shared/companies";
import { dateWord } from "@kaibot/shared/fmt";
import { MARKET_KEY, SLIP_START } from "@kaibot/shared/ruleWords";
import { type MarketFilter, WEEKDAYS, type Weekday } from "@kaibot/shared/rules";
import { SIGNAL_PATHS } from "@kaibot/shared/signalPics";
import { type HueColours, useTheme } from "../theme";
import { Tag } from "../ui/Pill";
import { CompanyTile } from "../ui/CompanyTile";
import { Press } from "../ui/Press";
import { Slider } from "../ui/Slider";
import { T } from "../ui/Text";
import { timing, useStill } from "../ui/motion";
import { buzz } from "../ui/platform";
import { HueIcon, Note, useSaid } from "./parts";

const hidden = { accessibilityElementsHidden: true, importantForAccessibility: "no-hide-descendants" } as const;
/** The white (or dark) box a picture lies in on the page. */
function Box({ children }: { children: React.ReactNode }) {
  const t = useTheme();
  return <View style={{ padding: t.space[3], gap: t.space[2], borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.row, backgroundColor: t.c.surface }}>{children}</View>;
}

/** Step 1: some of the index's companies; a tap says the name and the sector. */
export function StockWall() {
  const t = useTheme(), h = t.hue("from"), cols = Math.floor((useWindowDimensions().width - 32) / 44), [on, setOn] = useState<string | null>(null);
  const words = on ? `${on} · ${companyName(on)} · ${SECTOR_OF.get(on)}` : "";
  useSaid(words);
  return (
    <View style={{ gap: t.space[2] }}>
      <View accessibilityLabel="Some of its companies" style={{ flexDirection: "row", flexWrap: "wrap" }}>
        {WALL.map((s) => (
          <Press key={s} scale={0.92} accessibilityLabel={s} accessibilityState={{ selected: on === s }} onPress={() => { buzz("tick"); setOn(s); }}
            style={{ width: `${100 / cols}%`, minHeight: t.size.tap, alignItems: "center", justifyContent: "center", borderRadius: t.radius.input, borderWidth: 2, borderColor: on === s ? h.h : "transparent" }}><CompanyTile symbol={s} size={s.length > 4 ? 31 : 36} whole /></Press>
        ))}
      </View>
      <Note>{on ? <><T size="sm" weight="600">{on}</T>{` · ${companyName(on)} · ${SECTOR_OF.get(on)}`}</> : <><T size="sm" weight="600">{`and ${SECTOR_OF.size - WALL.length} more`}</T>{`, as of ${dateWord(WALL_AS_OF)}. Tap a tile for its name and sector.`}</>}</Note>
    </View>
  );
}

/** A signal's small chart; when it is picked its line is drawn from the left, once. */
export function SignalPic({ id, draw = false }: { id: string; draw?: boolean }) {
  const t = useTheme(), still = useStill(), h = t.hue("look"), p = SIGNAL_PATHS[id], x = useSharedValue(draw && !still ? 0 : 100);
  useEffect(() => { if (draw && !still) { x.value = 0; x.value = withTiming(100, timing("spring")); } else x.value = 100; }, [draw, still, x]);
  const open = useAnimatedStyle(() => ({ width: `${x.value}%` }));
  if (!p) return null;
  return (
    <View {...hidden} style={{ height: 46 }}><Animated.View style={[{ height: 46, overflow: "hidden" }, open]}>
      <Svg width={150} height={46} viewBox="0 0 140 46" preserveAspectRatio="none" fill="none">
        <Path d={p.guide} stroke={t.c.text2} strokeWidth={1.5} strokeDasharray="4 4" strokeLinecap="round" />
        {p.rest && <Path d={p.rest} stroke={t.c.text3} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" />}
        <Path d={p.line} stroke={h.h} strokeWidth={3} strokeLinecap="round" strokeLinejoin="round" />
      </Svg></Animated.View></View>
  );
}

const Cells = memo(function Cells({ n, m, count, w, hue }: { n: number; m: number; count: number; w: number; hue: HueColours }) {
  const t = useTheme();
  return (
    <>{Array.from({ length: count }, (_, i) => {
      const [bg, line, ink] = i < n ? [hue.h, hue.h, t.c.bg] : i < m ? [hue.ht, hue.hl, hue.h] : ["transparent", t.c.lineStrong, t.c.text3];
      return <View key={i} style={{ width: w, height: 18, borderRadius: 5, borderWidth: 1, borderColor: line, backgroundColor: bg, alignItems: "center", justifyContent: "center" }}><T maxFontSizeMultiplier={1} weight="600" style={{ fontSize: 11, lineHeight: 14, color: ink }}>{i + 1}</T></View>;
    })}</>
  );
});
/** Step 3: the ranking as places: bought, kept, the rest. "Watch one slip" moves a mark down and says what the rule does. */
export function RankGrid({ n, m, size }: { n: number; m: number; /** the chosen list's size; null for the S&P 500 */ size: number | null }) {
  const t = useTheme(), still = useStill(), hue = t.hue("hold"), count = size === null ? 100 : Math.max(1, Math.min(100, size));
  const [w, setW] = useState(0), [at, setAt] = useState<number | null>(null), timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const cell = Math.max(0, (w - 9 * 4) / 10), lines = slipLines(n, m, count), x = useSharedValue(0), y = useSharedValue(0);
  const stop = () => { if (timer.current) clearTimeout(timer.current); };
  const key = `${n}/${m}/${count}`, [was, setWas] = useState(key);
  if (key !== was) { setWas(key); setAt(null); }
  useEffect(() => stop, [key]);
  const show = (i: number, jump: boolean) => {
    setAt(i);
    const p = lines[i].at - 1, tx = (p % 10) * (cell + 4), ty = Math.floor(p / 10) * 22;
    x.value = jump ? tx : withTiming(tx, timing("slow")); y.value = jump ? ty : withTiming(ty, timing("slow"));
  };
  const play = () => {
    stop();
    if (still) { show(2, true); return; }
    const next = (i: number) => { show(i, i === 0); buzz("tick"); if (i < 2) timer.current = setTimeout(() => next(i + 1), SLIP_MS); };
    next(0);
  };
  const mark = useAnimatedStyle(() => ({ transform: [{ translateX: x.value }, { translateY: y.value }, { scale: 1.35 }] }));
  const words = at === null ? SLIP_START : still ? lines.map((l) => l.say).join(" ") : lines[at].say;
  useSaid(words);
  return (
    <View style={{ gap: t.space[2] }}>
      <View {...hidden} onLayout={(e) => setW(Math.floor(e.nativeEvent.layout.width))} style={{ flexDirection: "row", flexWrap: "wrap", gap: 4, minHeight: Math.ceil(count / 10) * 22 - 4 }}>
        {w > 0 && <Cells n={n} m={m} count={count} w={cell} hue={hue} />}
        {at !== null && <Animated.View style={[{ position: "absolute", left: 0, top: 0, width: cell, height: 18, borderRadius: 5, backgroundColor: t.c.text, alignItems: "center", justifyContent: "center" }, mark]}><T maxFontSizeMultiplier={1} weight="700" style={{ fontSize: 11, lineHeight: 14, color: t.c.bg }}>{lines[at].at}</T></Animated.View>}
      </View>
      <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], minHeight: t.size.row }}>
        <Press onPress={play} accessibilityLabel="Watch one stock slip down the ranking" style={{ width: t.size.tap, height: t.size.tap, borderRadius: t.size.tap / 2, backgroundColor: hue.h, alignItems: "center", justifyContent: "center" }}><HueIcon name="play" size={20} color={t.c.bg} /></Press>
        <Note style={{ flex: 1 }}>{words}</Note>
      </View>
    </View>
  );
}

function Dot({ icon, hue, size = 24 }: { icon: "moon" | "send"; hue: HueColours; size?: number }) {
  const t = useTheme();
  return <View style={{ width: size, height: size, borderRadius: size / 2, backgroundColor: hue.h, alignItems: "center", justifyContent: "center" }}><HueIcon name={icon} size={size > 30 ? 18 : 14} color={t.c.bg} /></View>;
}
function Moments({ first, then }: { first: string; then: string }) {
  const t = useTheme();
  const line = (icon: "moon" | "send", hue: HueColours, when: string, what: string) => (
    <View accessible style={{ flexDirection: "row", gap: t.space[2] }}><Dot icon={icon} hue={hue} /><T size="sm" style={{ flex: 1 }}><T size="sm" weight="600">{when}</T>{` ${what}`}</T></View>
  );
  return <View style={{ gap: t.space[2] }}>{line("moon", t.hue("when"), first, "it ranks and decides")}{line("send", t.hue("XLB"), then, "orders go out")}</View>;
}
/** Step 4, weekly: five days to choose from, with the two moments under them. */
export function WeekStrip({ day, onChange }: { day: Weekday; onChange: (d: Weekday) => void }) {
  const t = useTheme(), still = useStill(), hue = t.hue("when"), i = day - 1, [w, setW] = useState(0), a = useSharedValue(i), b = useSharedValue(i + 1);
  useEffect(() => { a.value = still ? i : withTiming(i, timing("slow")); b.value = still ? i + 1 : withTiming(i + 1, timing("spring")); }, [i, still, a, b]);
  const col = w / 6;
  const moon = useAnimatedStyle(() => ({ transform: [{ translateX: a.value * col }] })), send = useAnimatedStyle(() => ({ transform: [{ translateX: b.value * col }] }));
  return (
    <Box>
      <View onLayout={(e) => setW(e.nativeEvent.layout.width)}>
        <View accessibilityRole="radiogroup" accessibilityLabel="After the close of" style={{ flexDirection: "row" }}>
          {WEEKDAYS.map((d) => {
            const on = d.day === day;
            return (
              <Press key={d.day} scale={0.95} accessibilityRole="radio" accessibilityState={{ selected: on, checked: on }} accessibilityLabel={d.long} onPress={() => { if (!on) { buzz("tick"); onChange(d.day); } }}
                style={{ flex: 1, height: 88, marginHorizontal: 2, paddingTop: t.space[3], alignItems: "center", gap: t.space[2], borderWidth: 2, borderRadius: t.radius.input, borderColor: on ? hue.h : t.c.lineStrong, backgroundColor: on ? hue.ht : t.c.surface2, overflow: "hidden" }}>
                <T size="sm" weight="600" maxFontSizeMultiplier={1.15} style={{ color: on ? hue.h : t.c.text2 }}>{d.short}</T>
                <View style={{ width: 26, height: 26, borderRadius: 13, backgroundColor: on ? hue.h : t.c.control, transform: [{ translateY: on ? 18 : 0 }] }} />
              </Press>
            );
          })}
          <View {...hidden} style={{ flex: 1, height: 88, marginHorizontal: 2, paddingTop: t.space[3], alignItems: "center", borderWidth: 2, borderStyle: "dashed", borderColor: t.c.lineStrong, borderRadius: t.radius.input }}><T size="sm" tone="text3" maxFontSizeMultiplier={1.15}>Mon</T></View>
        </View>
        <View {...hidden} style={{ height: 48, marginTop: t.space[2] }}>
          <Animated.View style={[{ position: "absolute", width: col, alignItems: "center" }, moon]}><Dot icon="moon" hue={hue} size={40} /></Animated.View>
          <Animated.View style={[{ position: "absolute", width: col, alignItems: "center" }, send]}><Dot icon="send" hue={t.hue("XLB")} size={40} /></Animated.View>
        </View>
      </View>
      <Moments first={`After ${WEEKDAYS[i].long}'s close`} then={`Near ${i === 4 ? "Monday" : WEEKDAYS[i + 1].long}'s close`} />
    </Box>
  );
}
/** Step 4, monthly: next month's real calendar; kaibo sets the day. */
export function MonthCard({ today }: { today: string }) {
  const t = useTheme(), hue = t.hue("when"), m = nextMonth(today);
  const weeks: (NonNullable<typeof m>["days"][number] | null)[][] = [];
  if (m) { const all = [...Array.from({ length: m.lead }, () => null), ...m.days]; for (let i = 0; i < all.length; i += 5) weeks.push(all.slice(i, i + 5)); }
  return (
    <Box>
      {m && <><T weight="600">{m.title}</T>
        <View {...hidden} style={{ gap: 4 }}>
          <View style={{ flexDirection: "row", gap: 4 }}>{WEEKDAYS.map((d) => <T key={d.day} size="cap" tone="text2" style={{ flex: 1, textAlign: "center" }}>{d.short}</T>)}</View>
          {weeks.map((w, k) => <View key={k} style={{ flexDirection: "row", gap: 4 }}>{Array.from({ length: 5 }, (_, i) => {
            const x = w[i];
            if (!x) return <View key={i} style={{ flex: 1 }} />;
            const dec = x.d === m.first, ord = x.d === m.then, o = t.hue("XLB");
            return <View key={i} style={{ flex: 1, minHeight: 28, borderRadius: t.radius.tag, borderWidth: 2, alignItems: "center", justifyContent: "center", borderColor: ord ? o.h : "transparent", backgroundColor: dec ? hue.h : ord ? o.ht : x.open ? t.c.surface2 : "transparent" }}>
              <T size="cap" weight={dec || ord ? "700" : "500"} style={{ color: dec ? t.c.bg : ord ? t.c.text : x.open ? t.c.text2 : t.c.text3, textDecorationLine: x.open ? "none" : "line-through" }}>{Number(x.d.slice(8))}</T></View>;
          })}</View>)}
        </View></>}
      <Moments first={m ? `After the close of ${dateWord(m.first)}` : "After the first session's close"} then={m ? `Near the close of ${dateWord(m.then)}` : "Near the next session's close"} />
    </Box>
  );
}

/** Step 5: what the filter does on a drawn sample market; the slider walks along it. */
export function MarketScene({ filter }: { filter: MarketFilter }) {
  const t = useTheme(), hue = t.hue("out"), sea = t.hue("XLB"), [at, setAt] = useState(12), [w, setW] = useState(0);
  const i = Math.round((at / 100) * (MARKET.n - 1)), out = filter === "index_trend", { low, head, say } = marketSay(i, filter);
  return (
    <Box>
      <T size="sm" style={{ minHeight: 44 }}><T size="sm" weight="600" tone={low ? "amber" : "text"}>{head}</T>{` ${say}`}</T>
      <View {...hidden} onLayout={(e) => setW(e.nativeEvent.layout.width - 32)} style={{ paddingHorizontal: 16 }}>
        <View style={{ height: 110, borderRadius: t.radius.input, backgroundColor: t.c.surface2, overflow: "hidden" }}>
          {w > 0 && <Svg width={w} height={110} viewBox={`0 0 ${MARKET.w} ${MARKET.h}`} preserveAspectRatio="none" fill="none">
            {out && <Rect x={MARKET.bad.x} y={0} width={MARKET.bad.w} height={MARKET.h} fill={t.c.bg} opacity={0.75} />}
            <Polyline points={MARKET.avg} stroke={t.c.text2} strokeWidth={2} strokeDasharray="5 4" /><Polyline points={MARKET.price} stroke={sea.h} strokeWidth={3} strokeLinejoin="round" />
          </Svg>}
          <View style={{ position: "absolute", top: 0, bottom: 0, width: 2, left: Math.max(0, (i / (MARKET.n - 1)) * w - 1), backgroundColor: t.c.text }} />
        </View>
        <View style={{ flexDirection: "row", justifyContent: "space-between", marginTop: t.space[2], marginHorizontal: -6 }}>
          {MARKET.days.map((d) => { const no = out && MARKET.below(d); return <View key={d} style={{ width: 12, height: 12, borderRadius: 6, borderWidth: 2, borderColor: no ? t.c.control : hue.h, backgroundColor: no ? "transparent" : hue.h, transform: [{ scale: no ? 0.8 : 1 }] }} />; })}
        </View>
      </View>
      <Slider label="Move through the sample market" value={at} min={0} max={100} say={`${head} ${say}`} onChange={setAt} colour={hue.h} />
      <View style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: t.space[3], rowGap: t.space[1] }}>
        <Key colour={sea.h} words="S&P 500" /><Key colour={t.c.text2} dashed words="200-day average" /><View style={{ marginLeft: "auto" }}><Tag dashed>Sample</Tag></View>
      </View>
      <Note>{MARKET_KEY}</Note>
    </Box>
  );
}
/** A line's key: how it is drawn, and its name. */
export function Key({ colour, words, dashed = false }: { colour: string; words: string; dashed?: boolean }) {
  return <View style={{ flexDirection: "row", alignItems: "center", gap: 4 }}><Svg width={16} height={4}><Path d="M0 2 H16" stroke={colour} strokeWidth={dashed ? 2 : 3} strokeDasharray={dashed ? "4 3" : undefined} /></Svg><T size="cap" tone="text2">{words}</T></View>;
}
