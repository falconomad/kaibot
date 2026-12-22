// One handle on a line, and the two-handle one of the web's DualRange. A sideways drag or a tap moves a handle, one buzz per
// value; up and down stays the page's scroll. A screen reader swipes up or down on it. The handles stop 32 in from the screen's
// edge, outside Android's edge-back strip, and every slider has buttons (or arrows) that do the same.
import { useEffect, useRef, useState } from "react";
import { type AccessibilityActionEvent, View } from "react-native";
import { Gesture, GestureDetector } from "react-native-gesture-handler";
import { type HueColours, useTheme } from "../theme";
import { Press } from "./Press";
import { T } from "./Text";
import { buzz } from "./platform";

const THUMB = 32;
export interface LaneProps { label: string; value: number; min: number; max: number; /** its value in words */ say: string; onChange: (v: number) => void; /** the finger left it */ onEnd?: () => void; disabled?: boolean }
const clamp = (v: number, a: number, b: number) => Math.min(b, Math.max(a, v));
/** The value under `x` on a lane `w` wide whose axis runs from..to between the first and the last handle's centre. */
export const valueAt = (x: number, w: number, from: number, to: number, min: number, max: number) =>
  clamp(Math.round(from + ((x - THUMB / 2) / Math.max(1, w - THUMB)) * (to - from)), min, max);

function Lane({ label, value, min, max, say, onChange, onEnd, disabled = false, from, to, colour }: LaneProps & { from: number; to: number; colour: string }) {
  const t = useTheme(), [w, setW] = useState(0), last = useRef(value);
  useEffect(() => { last.current = value; }, [value]);
  const off = disabled || min >= max;
  const put = (v: number) => { if (v === last.current) return; last.current = v; buzz("tick"); onChange(v); };
  const at = (x: number) => { if (w) put(valueAt(x, w, from, to, min, max)); };
  const pan = Gesture.Pan().enabled(!off).runOnJS(true).activeOffsetX([-6, 6]).failOffsetY([-14, 14]).onUpdate((e) => at(e.x)).onFinalize(() => onEnd?.());
  const tap = Gesture.Tap().enabled(!off).runOnJS(true).onEnd((e) => at(e.x));
  const act = (e: AccessibilityActionEvent) => { if (!off) put(clamp(value + (e.nativeEvent.actionName === "increment" ? 1 : -1), min, max)); };
  const share = (value - from) / Math.max(1, to - from);
  return (
    <GestureDetector gesture={Gesture.Race(pan, tap)}>
      <View accessible accessibilityRole="adjustable" accessibilityLabel={label} accessibilityValue={{ min, max, now: value, text: say }} accessibilityState={{ disabled: off }} accessibilityActions={[{ name: "increment" }, { name: "decrement" }]} onAccessibilityAction={act}
        onLayout={(e) => setW(e.nativeEvent.layout.width)} style={{ height: t.size.tap, justifyContent: "center", opacity: off ? 0.5 : 1 }}>
        <View style={{ position: "absolute", left: share * Math.max(0, w - THUMB), width: THUMB, height: THUMB, borderRadius: THUMB / 2, borderWidth: 4, borderColor: colour, backgroundColor: t.scheme === "light" ? t.c.surface : t.c.text }} />
      </View>
    </GestureDetector>
  );
}
function Line({ parts, style }: { parts: { share: number; colour: string }[]; style?: object }) {
  const t = useTheme();
  return (
    <View pointerEvents="none" style={[{ position: "absolute", left: THUMB / 2, right: THUMB / 2, height: 6, borderRadius: 3, overflow: "hidden", backgroundColor: t.c.lineStrong }, style]}>
      {parts.map((p, i) => <View key={i} style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: `${clamp(p.share, 0, 1) * 100}%`, backgroundColor: p.colour }} />)}
    </View>
  );
}

export function Slider({ colour, ...p }: LaneProps & { colour?: string }) {
  const t = useTheme(), c = colour ?? t.c.accent;
  return <View style={{ justifyContent: "center" }}><Line parts={[{ share: (p.value - p.min) / Math.max(1, p.max - p.min), colour: c }]} /><Lane {...p} from={p.min} to={p.max} colour={c} /></View>;
}

export interface RangeEnd extends LaneProps { /** the names of its two buttons */ fewer: string; more: string }
/** Two numbers on one line: the first handle above it, the second below, so they never sit on each other. */
export function RangeSlider({ lo, hi, from, to, hue }: { lo: RangeEnd; hi: RangeEnd; from: number; to: number; hue: HueColours }) {
  const t = useTheme(), at = (v: number) => (v - from) / Math.max(1, to - from);
  return (
    <View style={{ gap: t.space[1] }}>
      <View style={{ flexDirection: "row", gap: t.space[5] }}><Num e={lo} hue={hue} /><Num e={hi} hue={hue} /></View>
      <View>
        <Lane {...lo} from={from} to={to} colour={hue.h} />
        <Line parts={[{ share: at(hi.value), colour: hue.hl }, { share: at(lo.value), colour: hue.h }]} style={{ top: t.size.tap - 2 }} />
        <Lane {...hi} from={from} to={to} colour={hue.h} />
      </View>
    </View>
  );
}
/** A 44 square with a sign on it, as the web's stepper buttons. */
export function StepButton({ by, label, disabled, onPress }: { by: 1 | -1; label: string; disabled: boolean; onPress: () => void }) {
  const t = useTheme();
  return (
    <Press onPress={() => { buzz("tick"); onPress(); }} disabled={disabled} accessibilityLabel={label} style={{ width: t.size.tap, height: t.size.tap, borderRadius: t.radius.input, borderWidth: 1, borderColor: t.c.control, backgroundColor: t.c.surface2, alignItems: "center", justifyContent: "center" }}>
      <T size="lg">{by < 0 ? "−" : "+"}</T></Press>
  );
}
function Num({ e, hue }: { e: RangeEnd; hue: HueColours }) {
  const t = useTheme();
  return (
    <View style={{ flex: 1, gap: t.space[1] }}>
      <T size="cap" weight="600" style={{ textAlign: "center" }} accessibilityElementsHidden importantForAccessibility="no">{e.label}</T>
      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
        <StepButton by={-1} label={e.fewer} disabled={e.value <= e.min} onPress={() => e.onChange(e.value - 1)} />
        <T size="lg" weight="700" style={{ color: hue.h }} accessibilityLabel={`${e.label}: ${e.value}`}>{e.value}</T>
        <StepButton by={1} label={e.more} disabled={e.value >= e.max} onPress={() => e.onChange(e.value + 1)} />
      </View>
    </View>
  );
}
