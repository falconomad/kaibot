import { useEffect, useState } from "react";
import { View } from "react-native";
import { Gesture, GestureDetector } from "react-native-gesture-handler";
import Svg, { Circle, Path } from "react-native-svg";
import { BOOK_LEVELS, LEVELS } from "@kaibot/shared/model";
import type { Level } from "@kaibot/shared/types";
import { useTheme } from "../theme";
import { T } from "./Text";
import { buzz, face } from "./platform";

const ORDER: Level[] = ["conservative", "balanced", "aggressive"];
const CX = 159, CY = 142, R = 112; // the web's drawing (profiles/LevelPage.tsx), 318 by 158
const angleOf = (p: number) => Math.PI * (1 - (0.1 + p * 0.4));
const pt = (a: number) => [CX + R * Math.cos(a), CY - R * Math.sin(a)] as const;

/** How bold: an arc with three stops. The knob follows the finger, buzzes as it passes a stop and settles on the nearest;
 *  VoiceOver and TalkBack swipe up and down to change it. The big figure is the share of the pot in stocks. */
export function LevelGauge({ level, onChange }: { level: Level; onChange: (l: Level) => void }) {
  const t = useTheme(), [drag, setDrag] = useState<number | null>(null), [w, setW] = useState(318);
  const idx = ORDER.indexOf(level), p = drag ?? idx, shown = ORDER[Math.round(p)], colour = { conservative: t.c.lvSteady, balanced: t.c.lvBalanced, aggressive: t.c.lvHunter }[shown];
  const at = (x: number, y: number) => {
    const s = 318 / w, ang = Math.atan2(CY - y * s, x * s - CX);
    return Math.max(0, Math.min(2, (1 - (ang < -Math.PI / 2 ? Math.PI : Math.max(0, ang)) / Math.PI - 0.1) / 0.4));
  };
  const passed = drag === null ? null : Math.round(drag); // a buzz each time the finger passes into another level
  useEffect(() => { if (passed !== null) buzz("tick"); }, [passed]);
  const step = (d: number) => { const n = ORDER[Math.max(0, Math.min(2, idx + d))]; if (n !== level) { buzz("tick"); onChange(n); } };
  const pan = Gesture.Pan().runOnJS(true).minDistance(0).onBegin((e) => setDrag(at(e.x, e.y))).onUpdate((e) => setDrag(at(e.x, e.y)))
    .onFinalize((e) => { setDrag(null); onChange(ORDER[Math.round(at(e.x, e.y))]); });
  const [x0, y0] = pt(angleOf(0)), [x2, y2] = pt(angleOf(2)), [kx, ky] = pt(angleOf(p));
  return (
    <GestureDetector gesture={pan}>
      <View accessible accessibilityRole="adjustable" accessibilityLabel="How bold" accessibilityValue={{ min: 0, max: 2, now: Math.round(p), text: LEVELS[shown].name }}
        accessibilityActions={[{ name: "increment" }, { name: "decrement" }]} onAccessibilityAction={(e) => step(e.nativeEvent.actionName === "increment" ? 1 : -1)}
        onLayout={(e) => setW(e.nativeEvent.layout.width)} style={{ width: "100%", maxWidth: 318, aspectRatio: 318 / 158, alignSelf: "center" }}>
        <Svg width="100%" height="100%" viewBox="0 0 318 158">
          <Path d={`M${x0},${y0}A${R},${R} 0 0 1 ${x2},${y2}`} fill="none" stroke={t.c.line} strokeWidth={18} strokeLinecap="round" />
          <Path d={`M${x0},${y0}A${R},${R} 0 0 1 ${kx},${ky}`} fill="none" stroke={colour} strokeWidth={18} strokeLinecap="round" />
          {[0, 1, 2].map((i) => { const [x, y] = pt(angleOf(i)); return <Circle key={i} cx={x} cy={y} r={4} fill={t.c.bg} />; })}
          <Circle cx={kx} cy={ky} r={24} fill={colour} opacity={0.22} /><Circle cx={kx} cy={ky} r={15} fill={t.c.ink} stroke={colour} strokeWidth={4} />
        </Svg>
        <View pointerEvents="none" style={{ position: "absolute", left: 0, right: 0, top: "42%", alignItems: "center" }}>
          <T size="hero" maxFontSizeMultiplier={1.1} style={{ color: t.scheme === "light" ? t.c.accentText : colour, fontFamily: face("700") }}>{`${BOOK_LEVELS[shown].capPct}%`}</T>
        </View>
        <View pointerEvents="none" style={{ position: "absolute", left: 0, right: 0, top: "80%", alignItems: "center" }}><T size="cap" tone="text2">of the pot in stocks</T></View>
      </View>
    </GestureDetector>
  );
}
