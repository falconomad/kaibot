// The five drawings of the sign-up's statements, as the web's components/StatementArt.tsx (owner approved, 23 Dec 2026).
// One blue point, the point of the logo, goes through all of them. Drawn by place: a sixth statement stands without one.
import { useEffect } from "react";
import { View } from "react-native";
import Animated, { type SharedValue, useAnimatedProps, useSharedValue, withDelay, withTiming } from "react-native-reanimated";
import Svg, { Circle, Path, Text } from "react-native-svg";
import { useTheme } from "../theme";
import { timing, useStill } from "../ui/motion";
import { face } from "../ui/platform";

const APath = Animated.createAnimatedComponent(Path), ACircle = Animated.createAnimatedComponent(Circle);
interface Part { d: string; /** the line's length, when it is drawn from its start */ long?: number; ghost?: boolean; thin?: boolean; dash?: string }
interface Art { label: string; parts: Part[]; at: [number, number]; r?: number; coin?: boolean; words?: { x: number; y: number; text: string; strong?: boolean }[] }
const ART: Art[] = [
  { label: "An empty coin", coin: true, parts: [{ d: "M104 100H176", ghost: true }], at: [140, 100] },
  { label: "A line that rises and then falls lower", parts: [{ d: "M22 178H258", ghost: true, thin: true }, { d: "M30 122L78 66L118 96L160 34L236 148", long: 336 }], at: [236, 148] },
  { label: "Two lines: paper ends higher than real", parts: [{ d: "M30 160C90 150 120 60 214 34", ghost: true, dash: "1 23" }, { d: "M30 160C100 152 140 120 214 108", long: 192 }], at: [30, 160],
    words: [{ x: 232, y: 40, text: "Paper" }, { x: 232, y: 114, text: "Real", strong: true }] },
  { label: "A speech bubble with nothing in it", parts: [{ d: "M62 24H218A24 24 0 0 1 242 48V118A24 24 0 0 1 218 142H122L82 178V142H62A24 24 0 0 1 38 118V48A24 24 0 0 1 62 24Z", long: 653 }, { d: "M92 84h.1M188 84h.1", ghost: true }], at: [140, 84], r: 13 },
  { label: "A road that forks", parts: [{ d: "M140 184V112" }, { d: "M140 112C140 66 100 74 64 30", long: 117 }, { d: "M140 112C140 66 180 74 216 30", long: 117 }, { d: "M64 66V30H100M216 66V30H180" }], at: [140, 116] },
];

export function StatementArt({ index }: { index: number }) {
  const t = useTheme(), still = useStill(), line = useSharedValue(still ? 1 : 0), point = useSharedValue(still ? 1 : 0), a = ART[index];
  useEffect(() => { if (still) return; line.set(withTiming(1, timing("glow"))); point.set(withDelay(t.duration.glow, withTiming(1, timing("slow")))); }, [still, line, point, t.duration.glow]);
  const r = a?.r ?? 17, dot = useAnimatedProps(() => ({ r: r * point.get() }));
  // the coin's ring turns a quarter as it comes: its dashes run along it by a quarter of its length
  const turn = useAnimatedProps(() => ({ strokeDashoffset: 122.5 * (1 - line.get()) }));
  if (!a) return null;
  const pen = { fill: "none", strokeWidth: 14, strokeLinecap: "round", strokeLinejoin: "round" } as const;
  return (
    <View accessible accessibilityRole="image" accessibilityLabel={a.label} style={{ width: "80%", maxWidth: 250, aspectRatio: 280 / 200, alignSelf: "center" }}>
      <Svg width="100%" height="100%" viewBox="0 0 280 200" style={{ overflow: "visible" }}>
        {a.coin && <ACircle cx={140} cy={100} r={78} {...pen} stroke={t.c.ink} strokeDasharray="1 23.5" animatedProps={turn} />}
        {a.parts.map((p) => (p.long ? <Drawn key={p.d} d={p.d} long={p.long} at={line} pen={pen} ink={t.c.ink} />
          : <Path key={p.d} d={p.d} {...pen} strokeWidth={p.thin ? 6 : 14} stroke={p.ghost ? t.c.lineStrong : t.c.ink} strokeDasharray={p.dash} />))}
        <ACircle cx={a.at[0]} cy={a.at[1]} fill={t.c.sea} animatedProps={dot} />
        {a.words?.map((w) => <Text key={w.text} x={w.x} y={w.y} fontSize={17} fontFamily={face("600")} fill={w.strong ? t.c.ink : t.c.text2}>{w.text}</Text>)}
      </Svg>
    </View>
  );
}
function Drawn({ d, long, at, pen, ink }: { d: string; long: number; at: SharedValue<number>; pen: object; ink: string }) {
  // unseen until it starts: a round cap would leave a dot at the line's first point
  const drawn = useAnimatedProps(() => ({ strokeDashoffset: long * (1 - at.get()), strokeOpacity: at.get() > 0 ? 1 : 0 }));
  return <APath d={d} {...pen} stroke={ink} strokeDasharray={`${long} ${long + 20}`} animatedProps={drawn} />;
}
