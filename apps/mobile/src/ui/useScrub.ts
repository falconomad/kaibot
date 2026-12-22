import { useEffect, useState } from "react";
import { Gesture } from "react-native-gesture-handler";
import { buzz } from "./platform";

/** A finger on a chart reads it: press and drag sideways; a vertical swipe still scrolls the page. `index` is the point
 *  under the finger, null when there is none. */
export function useScrub(n: number, width: number, left: number, right: number) {
  const [index, setIndex] = useState<number | null>(null);
  const at = (x: number) => (n < 2 || width <= left + right ? 0 : Math.max(0, Math.min(n - 1, Math.round(((x - left) / (width - left - right)) * (n - 1)))));
  const held = index !== null;
  useEffect(() => { if (held) buzz("tick"); }, [held]);
  const pan = Gesture.Pan().runOnJS(true).activeOffsetX([-6, 6]).failOffsetY([-10, 10]).onStart((e) => setIndex(at(e.x))).onUpdate((e) => setIndex(at(e.x))).onFinalize(() => setIndex(null));
  const press = Gesture.LongPress().runOnJS(true).minDuration(120).maxDistance(10_000).onStart((e) => setIndex(at(e.x))).onFinalize(() => setIndex(null));
  return { index: index !== null && index < n ? index : null, gesture: Gesture.Simultaneous(pan, press) };
}
