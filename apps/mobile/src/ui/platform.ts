// Every difference between the two phones, in one place. Screens never ask Platform.OS themselves.
import * as Haptics from "expo-haptics";
import { useFocusEffect, useNavigation } from "expo-router";
import { useCallback, useEffect, useRef } from "react";
import { useWhileOpen } from "@kaibot/shared/profiles/useStart";
import { AccessibilityInfo, BackHandler, Platform, type TextStyle, type ViewStyle } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";

export const android = Platform.OS === "android";
/** Which app this is, for the record of an agreement (migration 0123). */
export const app = android ? "android" as const : "ios" as const;

/** Android pads a line of text for accents above and below, so it sits lower than on the web and on an iPhone. */
export const fontBox: TextStyle = android ? { includeFontPadding: false, textAlignVertical: "center" } : {};

/** Outfit by weight: each weight is its own file, and Android draws a wrong bold when a weight is asked of one file. */
const FACE = { 400: "Outfit_400Regular", 500: "Outfit_500Medium", 600: "Outfit_600SemiBold", 700: "Outfit_700Bold" } as const;
export type Weight = "400" | "500" | "600" | "700";
export const face = (w: Weight): string => FACE[w];

/** Cards are drawn with borders, as on the web: no Android elevation, no iOS shadow. */
export const flat: ViewStyle = android ? { elevation: 0 } : {};

/** The press the web has: the control shrinks a little and dims. No ripple beside it on Android. */
export const pressed = (on: boolean, scale = 0.97): ViewStyle => (on ? { transform: [{ scale }], opacity: 0.85 } : {});

/** How a form keeps its field above the keyboard, on both phones: the view measures how far the keyboard covers it and pads by
 *  that much. Where Android already made the window smaller (app.json "resize") the overlap is 0 and nothing is added; inside a
 *  full-screen sheet that draws edge to edge it may not have. */
export const keyboardBehavior = "padding" as const;

/** The free edges of the screen: status bar, Dynamic Island or cut-out, home indicator or Android's navigation bar.
 *  Both phones draw edge to edge. `bottom` is never less than 8, so a bar's last row keeps air on a phone without either. */
export function useEdges() {
  const i = useSafeAreaInsets();
  return { top: i.top, bottom: Math.max(i.bottom, 8), left: i.left, right: i.right };
}

/** Android's back button or gesture closes this layer (a sheet, a menu) before it leaves the page. While `busy` (a
 *  command is being sent) back does nothing: a confirmation is never left half sent. A page that another one covers stays
 *  alive and keeps its layer, but the button is the covering page's. iPhone has no such button. */
export function useBackCloses(open: boolean, close: () => void, busy = false) {
  const page = useNavigation(), now = useRef({ close, busy, page });
  useEffect(() => { now.current = { close, busy, page }; });
  useEffect(() => {
    if (!open) return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => {
      if (!now.current.page.isFocused()) return false;
      if (!now.current.busy) now.current.close();
      return true;
    });
    return () => sub.remove();
  }, [open]);
}

/** `go`, but only on the page the owner is looking at. A page under another tab stays alive: a late answer waits there until
 *  the owner is back on it, and never takes them away from where they went. */
export function useWhenShown<A extends unknown[]>(go: (...a: A) => void) {
  const page = useNavigation(), run = useRef(useWhileOpen(go)), held = useRef<A | null>(null);
  useFocusEffect(useCallback(() => { const a = held.current; held.current = null; if (a) run.current(...a); }, []));
  return (...a: A) => { if (page.isFocused()) run.current(...a); else held.current = a; };
}

/** Says `words` on an iPhone, a moment after the screen has settled: VoiceOver has no live regions. Android's are read by themselves. */
export function useSaid(words: string | null) {
  useEffect(() => { if (android || !words) return; const id = setTimeout(() => AccessibilityInfo.announceForAccessibility(words), 600); return () => clearTimeout(id); }, [words]);
}

/** A short buzz: `tick` (a slider's stop, a segment), `toggle`, `lock` (a hold that completed), `warn` (a refusal). A phone
 *  without a motor does nothing. */
export function buzz(kind: "tick" | "toggle" | "lock" | "warn") {
  const p = kind === "tick" ? Haptics.selectionAsync() : kind === "toggle" ? Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light)
    : Haptics.notificationAsync(kind === "lock" ? Haptics.NotificationFeedbackType.Success : Haptics.NotificationFeedbackType.Warning);
  void Promise.resolve(p).catch(() => {});
}
