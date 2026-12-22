// The four profile cards (the web's profiles/Picker.tsx): one radio group, each card with its picture, its meter, its
// promise and its shields. The picked one takes a stronger fill, a tick, and its picture nods once.
import { LinearGradient } from "expo-linear-gradient";
import { useEffect } from "react";
import { View } from "react-native";
import Animated, { ZoomIn, useAnimatedStyle, useSharedValue, withDelay, withSpring, withTiming } from "react-native-reanimated";
import Svg, { Circle, Path } from "react-native-svg";
import { CARD, CUSTOM_NOTE, cardName, meterOf, shieldsOf } from "@kaibot/shared/profiles/cards";
import { ILL } from "@kaibot/shared/profiles/ill";
import { KINDS, type ProfileKind } from "@kaibot/shared/profiles/types";
import { useTheme } from "../theme";
import { Icon } from "../ui/Icon";
import { Tag } from "../ui/Pill";
import { Press } from "../ui/Press";
import { T } from "../ui/Text";
import { Picture } from "../ui/Tile";
import { spring, timing, useStill } from "../ui/motion";
import { buzz } from "../ui/platform";

const SHIELD = "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z";
export function Shields({ kind }: { kind: ProfileKind }) {
  const t = useTheme(), k = t.profile(kind);
  return (
    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: t.space[1] }}>
      {shieldsOf(kind).map((s) => <Svg key={s.key} width={13} height={15} viewBox="0 0 24 24"><Path d={SHIELD} fill={s.filled ? k.hue : "none"} stroke={k.hue} strokeWidth={2.5} />{!s.filled && <Circle cx={12} cy={12} r={2.5} fill={k.hue} />}</Svg>)}
    </View>
  );
}
function Bar({ i, on, picked, hue }: { i: number; on: boolean; picked: boolean; hue: string }) {
  const t = useTheme(), still = useStill(), x = useSharedValue(1);
  useEffect(() => { if (!picked || !on || still) { x.set(1); return; } x.set(0); x.set(withDelay((i * t.duration.fast) / 3, withTiming(1, timing("move")))); }, [picked, on, still, i, x, t.duration.fast]);
  const grow = useAnimatedStyle(() => ({ transform: [{ scaleX: x.get() }] }));
  return <Animated.View style={[{ width: 16, height: 7, borderRadius: 4, backgroundColor: on ? hue : t.c.lineStrong, transformOrigin: "left" }, grow]} />;
}
function Card({ k, on, off, pick }: { k: ProfileKind; on: boolean; off?: string; pick: () => void }) {
  const t = useTheme(), still = useStill(), c = CARD[k], p = t.profile(k), nod = useSharedValue(0);
  useEffect(() => { if (!on || still) { nod.set(0); return; } nod.set(1); nod.set(withSpring(0, spring)); }, [on, still, nod]);
  const pic = useAnimatedStyle(() => ({ transform: [{ rotate: `${nod.get() * -14}deg` }, { scale: 1 - nod.get() * 0.2 }] }));
  return (
    <Press onPress={() => { if (!on) buzz("tick"); pick(); }} disabled={!!off} accessibilityRole="radio" accessibilityState={{ checked: on, selected: on, disabled: !!off }} accessibilityLabel={off ? `${cardName(k)} ${off}` : cardName(k)} testID={`pick-${k}`}
      style={{ borderRadius: t.radius.card + 4, borderWidth: 4, margin: -4, borderColor: on ? `${t.c.sea}59` : "transparent", opacity: off ? 0.6 : 1 }}>
      <LinearGradient colors={on ? [p.fill2, p.fill] : [p.fill, p.tint]} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }}
        style={{ borderWidth: 2, borderColor: on ? t.c.sea : p.line, borderRadius: t.radius.card, padding: t.space[4], paddingBottom: t.space[5], gap: t.space[2], alignItems: "flex-start" }}>
        <Animated.View style={[{ position: "absolute", top: t.space[4], right: t.space[4] }, pic]}><Picture shapes={ILL[k]} hue={p.hue} size={92} /></Animated.View>
        {on && <Animated.View entering={still ? undefined : ZoomIn.duration(t.duration.move)} style={{ position: "absolute", zIndex: 1, top: t.space[2], right: t.space[2], width: 30, height: 30, borderRadius: 15, borderWidth: 3, borderColor: t.c.paper, backgroundColor: t.c.sea, alignItems: "center", justifyContent: "center" }}><Icon d="M5 12 L10 17 L19 7" size={14} stroke={4} color={t.c.onSea} /></Animated.View>}
        <View style={{ flexDirection: "row", gap: t.space[1], paddingHorizontal: t.space[2], paddingVertical: t.space[1], borderRadius: t.radius.tag, backgroundColor: `${t.c.paper}80` }}>{[0, 1, 2, 3].map((i) => <Bar key={i} i={i} on={i < meterOf(k)} picked={on} hue={p.hue} />)}</View>
        <T size="lg" weight="700" style={{ color: p.hue, maxWidth: "68%" }}>{c.title}</T>
        <T size="sm" tone="text2" style={{ maxWidth: "68%" }}>{c.promise}</T>
        <T size="sm" style={{ maxWidth: "68%" }}>{"You choose: "}<T size="sm" weight="600" style={{ color: p.hue }}>{c.choose}</T>{c.chooseLong ? <T size="sm" style={{ color: p.hue }}>{` ${c.chooseLong}`}</T> : null}</T>
        <Shields kind={k} />
        <T size="cap" tone="text2">{c.shields}</T>
        {k === "custom" && <><Tag tone="amber">Paper only</Tag><T size="cap" tone="text2">{CUSTOM_NOTE}</T></>}
        {off ? <T size="cap" tone="text2">{off}</T> : null}
      </LinearGradient>
    </Press>
  );
}
export function ProfilePicker({ selected, onSelect, unavailable, label }: { selected: ProfileKind; onSelect: (k: ProfileKind) => void; unavailable: Partial<Record<ProfileKind, string>>; label: string }) {
  const t = useTheme();
  return (
    <View style={{ gap: t.space[2] }}>
      <View accessibilityRole="radiogroup" accessibilityLabel={label} style={{ gap: t.space[3], paddingLeft: t.space[5] }}>
        <View style={{ position: "absolute", left: t.space[1], top: t.space[2], bottom: t.space[2], width: 2, backgroundColor: t.c.line }} />
        {KINDS.map((k) => <Card key={k} k={k} on={k === selected} off={unavailable[k]} pick={() => onSelect(k)} />)}
      </View>
      <T size="cap" tone="text3" accessibilityElementsHidden importantForAccessibility="no" style={{ paddingLeft: t.space[5] }}>more you choose ↓</T>
    </View>
  );
}
