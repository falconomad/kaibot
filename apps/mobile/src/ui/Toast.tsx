import { createContext, type ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { AccessibilityInfo, View } from "react-native";
import Animated, { useAnimatedStyle, useSharedValue, withTiming } from "react-native-reanimated";
import { useTheme } from "../theme";
import { Button } from "./Button";
import { T } from "./Text";
import { timing, useStill } from "./motion";
import { useEdges } from "./platform";

interface Note { id: number; text: string; undo?: () => void; undoLabel?: string }
type Show = (text: string, o?: { undo?: () => void; undoLabel?: string }) => void;
const Ctx = createContext<Show>(() => {});
/** `const toast = useToast(); toast("NVDA removed", { undo })`: one line above the tab bar for 6 s, read aloud at once. */
export const useToast = () => useContext(Ctx);
const STAY = 6000;

export function ToastProvider({ children }: { children: ReactNode }) {
  const t = useTheme(), still = useStill(), edge = useEdges(), [note, setNote] = useState<Note | null>(null), n = useRef(0), v = useSharedValue(0);
  const show = useCallback<Show>((text, o) => { n.current += 1; setNote({ id: n.current, text, ...o }); AccessibilityInfo.announceForAccessibility(o?.undo ? `${text}. ${o.undoLabel ?? "Undo"} is available` : text); }, []);
  useEffect(() => {
    if (!note) return;
    v.set(still ? 1 : withTiming(1, timing("base")));
    const id = setTimeout(() => { v.set(0); setNote(null); }, STAY);
    return () => clearTimeout(id);
  }, [note, still, v]);
  const move = useAnimatedStyle(() => ({ opacity: v.get(), transform: [{ translateY: (1 - v.get()) * 16 }] }));
  const value = useMemo(() => show, [show]);
  return (
    <Ctx.Provider value={value}>
      {children}
      {note && (
        <View pointerEvents="box-none" style={{ position: "absolute", left: 0, right: 0, bottom: edge.bottom + t.size.tabItem + t.space[6], alignItems: "center", paddingHorizontal: t.space[4] }}>
          <Animated.View key={note.id} accessibilityLiveRegion="polite" style={[{ flexDirection: "row", alignItems: "center", gap: t.space[4], maxWidth: 520, minHeight: t.size.btn, paddingVertical: t.space[1], paddingLeft: t.space[5], paddingRight: note.undo ? t.space[4] : t.space[5], borderRadius: t.radius.row, borderWidth: 1, borderColor: t.c.lineStrong, backgroundColor: t.c.surface2 }, move]}>
            <T size="sm" weight="500" style={{ flexShrink: 1 }}>{note.text}</T>
            {note.undo && <Button kind="link" label={note.undoLabel ?? "Undo"} onPress={() => { note.undo?.(); setNote(null); }} />}
          </Animated.View>
        </View>
      )}
    </Ctx.Provider>
  );
}
