// One safety check as a tile that turns over (the web's components/CheckTile.tsx): dark when it passes, amber or red with
// its problem on the front when it does not. A tap turns it; "Details" opens the check's sheet. One button, heard whole.
import { LinearGradient } from "expo-linear-gradient";
import { type ReactNode, useEffect, useState } from "react";
import { StyleSheet, View } from "react-native";
import Animated, { interpolate, useAnimatedStyle, useSharedValue, withTiming } from "react-native-reanimated";
import { CHECK_WORD, type CheckState } from "@kaibot/shared/safetychecks";
import { type Theme, useTheme } from "../theme";
import { Press } from "../ui/Press";
import { Sheet } from "../ui/Sheet";
import { T } from "../ui/Text";
import { IconChip } from "../ui/Tile";
import { timing, useStill } from "../ui/motion";

const TONE = { ok: "green", problem: "red", unknown: "amber", asleep: "grey" } as const;
const look = (t: Theme, s: CheckState): [[string, string], string] => (s === "ok" ? [[t.c.checkTile, t.c.checkTile2], t.c.checkTileLine]
  : s === "asleep" ? [[t.c.surface, t.c.surface], t.c.lineStrong] : s === "unknown" ? [[t.c.fillAmber, t.c.warnTint], t.c.warn] : [[t.c.fillRed, t.c.lossTint], t.c.loss]);

export function CheckTile({ state, name, line, word, children, open, setOpen, wide = false, testID }: { state: CheckState; name: string; line: string; word?: string; children: ReactNode;
  open: boolean; setOpen: (v: boolean) => void; wide?: boolean; testID?: string }) {
  const t = useTheme(), still = useStill(), [over, setOver] = useState(false), r = useSharedValue(0);
  const needs = state === "problem" || state === "unknown", said = word ?? CHECK_WORD[state], [fill, edge] = look(t, state);
  useEffect(() => { r.set(still ? Number(over) : withTiming(Number(over), timing("slow"))); }, [over, r, still]);
  const front = useAnimatedStyle(() => ({ opacity: r.get() < 0.5 ? 1 : 0, transform: [{ perspective: 700 }, { rotateY: `${interpolate(r.get(), [0, 1], [0, 180])}deg` }] }));
  const back = useAnimatedStyle(() => ({ opacity: r.get() < 0.5 ? 0 : 1, transform: [{ perspective: 700 }, { rotateY: `${interpolate(r.get(), [0, 1], [180, 360])}deg` }] }));
  const more = over || needs;
  const face = { flex: 1, alignItems: "center", justifyContent: "center", gap: t.space[2], padding: t.space[3], paddingBottom: more ? t.size.tap + 4 : t.space[3], borderWidth: 1, borderColor: edge, borderRadius: t.radius.row } as const;
  return (
    <View testID={testID} style={{ width: wide ? "100%" : "46%", flexGrow: 1, minHeight: 112 }}>
      <Press scale={0.98} onPress={() => setOver(!over)} accessibilityLabel={`${name} ${line} ${said}`} accessibilityState={{ expanded: over }} style={{ flex: 1, minHeight: 112 }}>
        <Animated.View style={[{ flex: 1 }, front]}>
          <LinearGradient colors={fill} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={face}>
            <IconChip icon={state === "ok" || state === "asleep" ? "safety" : "warn"} size="l" tone={TONE[state]} tick={state === "ok"} />
            <T size="sm" weight="600" style={{ textAlign: "center" }}>{name}</T>
            {state !== "ok" && <T size="cap" style={{ textAlign: "center" }}>{state === "asleep" ? said : line}</T>}
          </LinearGradient>
        </Animated.View>
        <Animated.View style={[StyleSheet.absoluteFill, back]} pointerEvents="none">
          <LinearGradient colors={fill} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={face}>
            <T size="sm" weight="600" style={{ textAlign: "center" }}>{name}</T>
            <T size="cap" style={{ textAlign: "center" }}>{line}</T>
          </LinearGradient>
        </Animated.View>
      </Press>
      {more && (
        <View style={{ position: "absolute", left: 0, right: 0, bottom: 4, alignItems: "center" }}>
          <Press onPress={() => setOpen(true)} accessibilityLabel={`Details: ${name}`} style={{ minHeight: t.size.tap, justifyContent: "center", paddingHorizontal: t.space[3] }}>
            <T size="cap" weight="600" style={{ textDecorationLine: "underline" }}>Details ›</T>
          </Press>
        </View>
      )}
      <Sheet open={open} onClose={() => setOpen(false)} title={name}>{children}</Sheet>
    </View>
  );
}
