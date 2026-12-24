// Nothing moves while a page loads (owner, 24 Dec 2026; the web's components/Reserve.tsx): cards that come in late, one
// under the other, each shown once it and every one above it has its answer; one grey block stands for the rest.
import { type ReactNode, createContext, useCallback, useContext, useEffect, useLayoutEffect, useRef, useState } from "react";
import { View } from "react-native";
import Animated from "react-native-reanimated";
import { useTheme } from "../theme";
import { Bar } from "./Skeleton";
import { useStill } from "./motion";

const HoldContext = createContext<(() => () => void) | null>(null);
/** This card's first answer is on its way. Outside an InOrder it does nothing. */
export function useHold(waiting: boolean) {
  const hold = useContext(HoldContext);
  useLayoutEffect(() => (waiting && hold ? hold() : undefined), [waiting, hold]);
}

/** A card that never answers does not keep the ones under it away for longer than this. */
const PART_MS = 4_000;

export function InOrder({ parts, gap }: { parts: ReactNode[]; gap: number }) {
  const [done, setDone] = useState<readonly number[]>([]);
  const first = parts.findIndex((_, i) => !done.includes(i)), next = first < 0 ? parts.length : first;
  const settled = useCallback((i: number) => setDone((d) => (d.includes(i) ? d : [...d, i])), []);
  return <>{parts.map((p, i) => <Part key={i} i={i} gap={gap} shown={i < next} settled={settled}>{p}</Part>)}
    {next < parts.length && <Bar h={96} s="card" />}</>;
}
function Part({ i, gap, shown, settled, children }: { i: number; gap: number; shown: boolean; settled: (i: number) => void; children: ReactNode }) {
  const t = useTheme(), still = useStill(), holds = useRef(0), [empty, setEmpty] = useState(false);
  const hold = useCallback(() => { holds.current += 1; return () => { holds.current -= 1; if (holds.current === 0) settled(i); }; }, [settled, i]);
  // the cards inside have said that they wait before this runs (a child's effects come first); silence is an answer
  useEffect(() => { if (holds.current === 0) settled(i); }, [settled, i]);
  useEffect(() => { const id = setTimeout(() => settled(i), PART_MS); return () => clearTimeout(id); }, [settled, i]);
  // a card with nothing to say takes no room and no gap; one whose turn it is fades in where the grey block stood
  return (
    <View style={shown ? { marginTop: empty ? -gap : 0 } : { display: "none" }}>
      <Animated.View style={{ gap: t.space[4], opacity: shown ? 1 : 0, transitionProperty: "opacity", transitionDuration: still ? 0 : t.duration.slow }} onLayout={(e) => { if (shown) setEmpty(e.nativeEvent.layout.height === 0); }}><HoldContext.Provider value={hold}>{children}</HoldContext.Provider></Animated.View>
    </View>
  );
}
