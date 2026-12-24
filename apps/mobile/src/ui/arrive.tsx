// What was on its way fades in where its grey block stood (owner, 24 Dec 2026; the web's lib/arrive.ts). A card that is
// drawn while something grey is still on the screen takes that block's place, so it fades in; a card drawn at once, from
// answers that are here already, does not. Opacity only: nothing moves, and a tap works from the first frame.
import { type ReactNode, useLayoutEffect, useState } from "react";
import Animated, { FadeIn } from "react-native-reanimated";
import { useTheme } from "../theme";
import { useStill } from "./motion";

/** The grey blocks on the screen now. */
const grey = { n: 0 };
export function useGrey() { useLayoutEffect(() => { grey.n += 1; return () => { grey.n -= 1; }; }, []); }

/** For an Animated.View's `entering`: decided once, as the card is first drawn. */
export function useArrival() {
  const t = useTheme(), still = useStill(), [came] = useState(() => grey.n > 0);
  return came && !still ? FadeIn.duration(t.duration.slow) : undefined;
}
export function Arrive({ children, gap, testID }: { children: ReactNode; gap?: number; testID?: string }) {
  return <Animated.View entering={useArrival()} testID={testID} style={{ gap }}>{children}</Animated.View>;
}
