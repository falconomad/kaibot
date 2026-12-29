// The way in's page and its parts: one card in the middle of the glow (app.css `.center .card`), the large logo with
// PAPER at its top right, and the web's field. The card scrolls above the keyboard, so its button is never covered.
import { type ComponentRef, type ReactNode, useEffect, useRef } from "react";
import { AccessibilityInfo, KeyboardAvoidingView, ScrollView, type Text, TextInput, type TextInputProps, View } from "react-native";
import Animated, { FadeIn, FadeInDown } from "react-native-reanimated";
import { useTheme } from "../theme";
import { Button, type ButtonProps } from "../ui/Button";
import { Logo } from "../ui/Logo";
import { MAX_SCALE, T } from "../ui/Text";
import { useStill } from "../ui/motion";
import { face, flat, fontBox, keyboardBehavior, useEdges, useSaid } from "../ui/platform";
import { Glow } from "./Glow";

/** What stands behind the card. The glow is for signing in and registering only: a member's page and "not your account" are
 *  plain, as on the web. It is drawn once around the steps, so it does not sweep in again from one to the next. */
export function WayIn({ glow, children }: { glow: boolean; children: ReactNode }) {
  const t = useTheme();
  return <View style={{ flex: 1, backgroundColor: t.c.bg }}>{glow && <Glow />}{children}</View>;
}
/** The card rises as its page comes; from one `step` to the next it stays, and only its words change. */
export function InPage({ children, logo = true, step = "first" }: { children: ReactNode; logo?: boolean; step?: string }) {
  const t = useTheme(), edge = useEdges(), still = useStill();
  return (
    <KeyboardAvoidingView behavior={keyboardBehavior} style={{ flex: 1 }}>
      <ScrollView keyboardShouldPersistTaps="handled" keyboardDismissMode="on-drag" showsVerticalScrollIndicator={false}
        contentContainerStyle={{ flexGrow: 1, justifyContent: "center", alignItems: "center", padding: t.space[6], paddingTop: edge.top + t.space[6], paddingBottom: edge.bottom + t.space[4] }}>
        <Animated.View entering={still ? undefined : FadeInDown.duration(t.duration.slow)} style={[flat, { width: "100%", maxWidth: 440, gap: t.space[4], padding: t.space[8], borderWidth: 1, borderColor: t.c.line, borderRadius: t.radius.card, backgroundColor: t.c.surface }]}>
          {logo && <Brand />}
          <Animated.View key={step} entering={still || step === "first" ? undefined : FadeIn.duration(t.duration.move)} style={{ gap: t.space[4] }}>{children}</Animated.View>
        </Animated.View>
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
/** The logo at sign-in's size (the web's SIZE.large on a phone) and the PAPER tag on its top right. */
export function Brand() {
  const t = useTheme();
  return (
    <View style={{ flexDirection: "row", alignItems: "flex-start", gap: 5, marginBottom: t.space[1] }}>
      <View style={{ transform: [{ translateY: -4 }] }}><Logo size={50} /></View>
      <View style={{ marginTop: -4.4, backgroundColor: t.c.warn, borderRadius: t.radius.pill, paddingHorizontal: 4.5, paddingVertical: 2 }}>
        <T maxFontSizeMultiplier={1.1} style={{ fontSize: t.type.cap, lineHeight: t.type.cap, letterSpacing: t.type.cap * 0.08, fontFamily: face("700"), color: t.c.onWarn }}>PAPER</T>
      </View>
    </View>
  );
}
export const Title = ({ children }: { children: ReactNode }) => <T size="lg" weight="400" accessibilityRole="header" style={{ letterSpacing: 0 }}>{children}</T>;
export const Small = ({ children }: { children: ReactNode }) => <T size="cap" tone="text2">{children}</T>;
/** A page's title that a screen reader goes to when the page comes. */
export function Head({ children, size = "xl", here = true }: { children: string; size?: "xl" | "hero"; here?: boolean }) {
  const ref = useRef<ComponentRef<typeof Text>>(null);
  useEffect(() => { if (!here) return; const id = setTimeout(() => { if (ref.current) AccessibilityInfo.sendAccessibilityEvent(ref.current as never, "focus"); }, 100); return () => clearTimeout(id); }, [here]);
  return <T ref={ref} size={size} weight="600" accessibilityRole="header">{children}</T>;
}
export function Problem({ children }: { children: ReactNode }) {
  useSaid(typeof children === "string" ? children : null);
  return <T tone="down" accessibilityRole="alert" accessibilityLiveRegion="assertive">{children}</T>;
}

/** A labelled field as the web's: the small capitals over a 48 px box. */
export function Field({ label, style, ...rest }: TextInputProps & { label: string }) {
  const t = useTheme();
  return (
    <View style={{ gap: t.space[4] }}>
      <T size="cap" caps tone="text3" accessible={false} importantForAccessibility="no">{label}</T>
      <TextInput accessibilityLabel={label} maxFontSizeMultiplier={MAX_SCALE} placeholderTextColor={t.c.text3} selectionColor={t.c.accent} autoCorrect={false} spellCheck={false} keyboardAppearance={t.scheme} {...rest}
        style={[fontBox, { minHeight: 48, borderRadius: t.radius.input, borderWidth: 1, borderColor: t.c.control, backgroundColor: t.c.surface, color: t.c.text, paddingHorizontal: t.space[4], paddingVertical: 0, fontSize: t.type.md, fontFamily: face("400") }, style]} />
    </View>
  );
}
/** The web's ordinary button: 44 high, 17 px words, the card's full width. */
export function Act(p: ButtonProps) { const t = useTheme(); return <Button full {...p} style={{ minHeight: t.size.tap }} />; }
/** "Got an invite? Register with your code.": the last words are the link, with a finger's height around them. */
export function LineLink({ before, link, after = ".", onPress }: { before: string; link: string; after?: string; onPress: () => void }) {
  return (
    <T size="cap" tone="text2" accessibilityRole="link" accessibilityLabel={`${before} ${link}`} onPress={onPress} suppressHighlighting style={{ paddingVertical: 13, marginVertical: -13 }}>
      {before} <T size="cap" tone="accent" style={{ textDecorationLine: "underline" }}>{link}</T>{after}
    </T>
  );
}
