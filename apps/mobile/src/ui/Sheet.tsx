// The web's sheet (components/Sheet.tsx), native: it comes up from the bottom, at most 88% of the screen, with a handle,
// a title, a close button and a body that scrolls. Drag it down by its head to close; let go early and it springs back.
// Android's back button closes it before the page behind moves (platform.ts). While `busy` nothing closes it.
import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { KeyboardAvoidingView, Modal, Pressable, ScrollView, StyleSheet, View, useWindowDimensions } from "react-native";
import { Gesture, GestureDetector, GestureHandlerRootView } from "react-native-gesture-handler";
import Animated, { useAnimatedStyle, useSharedValue, withSpring, withTiming } from "react-native-reanimated";
import { scheduleOnRN } from "react-native-worklets";
import { useTheme } from "../theme";
import { Icon } from "./Icon";
import { Press } from "./Press";
import { T } from "./Text";
import { spring, timing, useStill } from "./motion";
import { keyboardBehavior, useEdges } from "./platform";

/** A sheet's buttons take no touch in its first moment: the second tap of a double tap, on the button that opened it,
 *  would otherwise land on "Sell". A screen reader's activation is no touch and is not held back. */
export const SETTLE = 400;
export interface SheetNav { prev?: (() => void) | null; next?: (() => void) | null; prevLabel?: string; nextLabel?: string }
export interface SheetProps { open: boolean; onClose: () => void; title: ReactNode; /** what the sheet is called when the title is not plain text */ label?: string; children: ReactNode;
  /** before the title: a tile, an icon */ start?: ReactNode; nav?: SheetNav; /** stays under the scrolling body: the sheet's buttons */ footer?: ReactNode; /** a command is being sent */ busy?: boolean;
  /** answers come after it opens: as tall as it can be, or two thirds of the screen, from the start, so that none of them moves its top (owner, 26 Dec 2026) */ hold?: "tall" | "half"; testID?: string }

export function Sheet({ open, onClose, title, label, children, start, nav, footer, busy = false, hold, testID }: SheetProps) {
  const t = useTheme(), still = useStill(), edge = useEdges(), { height, width, fontScale } = useWindowDimensions();
  // on a narrow phone or with larger text the two arrows would break the title's words: they get a line of their own
  const under = !!nav && (width <= 420 || fontScale > 1.1);
  const [shown, setShown] = useState(open), since = useRef(0);
  if (open && !shown) setShown(true);
  useEffect(() => { if (open) since.current = Date.now(); }, [open]);
  const y = useSharedValue(height), light = useSharedValue(0);
  const gone = useCallback(() => setShown(false), []);
  useEffect(() => {
    if (!shown) return;
    if (open) { y.set(still ? 0 : withTiming(0, timing("sheet"))); light.set(still ? 1 : withTiming(1, timing("base"))); return; }
    if (still) { y.set(height); light.set(0); const id = setTimeout(gone, 0); return () => clearTimeout(id); }
    light.set(withTiming(0, timing("sheetOut", "easeOut")));
    y.set(withTiming(height, timing("sheetOut", "easeOut"), () => { scheduleOnRN(gone); }));
    // the callback above does not run when the app is put away mid-animation: the sheet still leaves
    const id = setTimeout(gone, t.duration.sheetOut + 200);
    return () => clearTimeout(id);
  }, [open, shown, still, height, y, light, gone, t.duration.sheetOut]);
  const close = useCallback(() => { if (!busy) onClose(); }, [busy, onClose]);
  // the web's release rule (#1662): past a quarter of its height, or a flick down faster than 500 px a second
  const tall = useSharedValue(0), scrolled = useSharedValue(0), from = useSharedValue<number | null>(null);
  const release = (dy: number, v: number) => {
    "worklet";
    if (dy > 0 && ((tall.get() > 0 && dy > tall.get() / 4) || (v > 500 && dy > 12))) scheduleOnRN(close); else y.set(withSpring(0, spring));
  };
  const drag = Gesture.Pan().enabled(!busy).activeOffsetY(6).failOffsetX([-24, 24])
    .onUpdate((e) => { y.set(Math.max(0, e.translationY)); }).onEnd((e) => release(e.translationY, e.velocityY));
  // from the body too, once it is scrolled to its top
  const list = Gesture.Native();
  const pull = Gesture.Pan().enabled(!busy).activeOffsetY(8).failOffsetX([-16, 16]).simultaneousWithExternalGesture(list)
    .onUpdate((e) => {
      if (scrolled.get() > 0) { from.set(null); return; }
      if (from.get() === null) from.set(e.translationY);
      y.set(Math.max(0, e.translationY - (from.get() ?? 0)));
    })
    .onEnd((e) => { if (from.get() !== null) release(e.translationY - (from.get() ?? 0), e.velocityY); from.set(null); });
  const move = useAnimatedStyle(() => ({ transform: [{ translateY: y.get() }] }));
  const dim = useAnimatedStyle(() => ({ opacity: light.get() }));
  if (!shown) return null;
  const arrows = nav && <><Round d="back" label={nav.prevLabel ?? "Previous"} onPress={nav.prev ?? null} /><Round d="chevron" label={nav.nextLabel ?? "Next"} onPress={nav.next ?? null} /></>;
  const name = label ?? (typeof title === "string" ? title : undefined);
  return (
    <Modal visible transparent animationType="none" statusBarTranslucent navigationBarTranslucent onRequestClose={close}>
      {/* on its way out it takes no press: its command was answered, and the same button would send a second one (R21-APP-3) */}
      <GestureHandlerRootView style={{ flex: 1 }} pointerEvents={open ? "auto" : "none"}>
        <Animated.View style={[StyleSheet.absoluteFill, { backgroundColor: t.c.scrim }, dim]}>
          <Pressable style={{ flex: 1 }} onPress={close} accessibilityLabel="Close" accessibilityRole="button" importantForAccessibility="no" accessibilityElementsHidden />
        </Animated.View>
        <KeyboardAvoidingView behavior={keyboardBehavior} pointerEvents="box-none" style={{ flex: 1, justifyContent: "flex-end" }}>
          <Animated.View accessibilityViewIsModal accessibilityLabel={name} testID={testID} onAccessibilityEscape={close} onStartShouldSetResponderCapture={() => Date.now() - since.current < SETTLE} onLayout={(e) => { tall.set(e.nativeEvent.layout.height); }}
            style={[{ height: hold && Math.round(height * (hold === "tall" ? 0.88 : 0.64)), maxHeight: Math.round(height * 0.88), flexShrink: 1, width: "100%", maxWidth: 560, alignSelf: "center", backgroundColor: t.c.surface, borderTopLeftRadius: t.radius.card, borderTopRightRadius: t.radius.card, borderWidth: 1, borderBottomWidth: 0, borderColor: t.c.lineStrong }, move]}>
            <GestureDetector gesture={drag}>
              <View style={{ flexDirection: "row", alignItems: "center", gap: t.space[3], paddingTop: t.space[5], paddingBottom: t.space[2], paddingLeft: t.space[5], paddingRight: t.space[3] }}>
                <View style={{ position: "absolute", top: t.space[2], left: 0, right: 0, alignItems: "center" }}><View style={{ width: 40, height: 4, borderRadius: 2, backgroundColor: t.c.lineStrong }} /></View>
                {start}
                <View style={{ flex: 1 }}>{typeof title === "string" ? <T size="lg" weight="600" accessibilityRole="header">{title}</T> : title}</View>
                {!under && arrows}
                <Round d="close" label="Close" onPress={busy ? null : close} />
              </View>
            </GestureDetector>
            {under && <View style={{ flexDirection: "row", justifyContent: "flex-end", gap: t.space[3], paddingRight: t.space[3], paddingBottom: t.space[2] }}>{arrows}</View>}
            <GestureDetector gesture={Gesture.Simultaneous(list, pull)}>
            <ScrollView bounces={false} overScrollMode="never" scrollEventThrottle={16} onScroll={(e) => { scrolled.set(e.nativeEvent.contentOffset.y); }} style={{ flexGrow: hold ? 1 : 0 }} contentContainerStyle={{ paddingHorizontal: t.space[5], paddingTop: t.space[1], paddingBottom: footer ? t.space[4] : t.space[6] + edge.bottom, gap: t.space[3] }}
              keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false}>
              {typeof children === "string" ? <T>{children}</T> : children}
            </ScrollView>
            </GestureDetector>
            {footer && <View style={{ paddingHorizontal: t.space[5], paddingTop: t.space[3], paddingBottom: t.space[4] + edge.bottom, gap: t.space[3], borderTopWidth: 1, borderTopColor: t.c.line }}>{footer}</View>}
          </Animated.View>
        </KeyboardAvoidingView>
      </GestureHandlerRootView>
    </Modal>
  );
}
function Round({ d, label, onPress }: { d: "back" | "chevron" | "close"; label: string; onPress: (() => void) | null }) {
  const t = useTheme();
  return <Press onPress={onPress ?? undefined} disabled={!onPress} accessibilityLabel={label} style={{ width: t.size.tap, height: t.size.tap, borderRadius: t.radius.pill, backgroundColor: t.c.surface2, alignItems: "center", justifyContent: "center" }}><Icon d={d} size={18} color={t.c.text} /></Press>;
}
