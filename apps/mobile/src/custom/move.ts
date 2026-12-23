import { useEffect } from "react";
import { useSharedValue, withTiming } from "react-native-reanimated";
import { timing, useStill } from "../ui/motion";

/** A number that glides to its new value (the web's transitions on --d-slow); at once with motion off. */
export function useMove(to: number, d: "slow" | "move" | "base" = "slow") {
  const still = useStill(), v = useSharedValue(to);
  useEffect(() => { v.set(still ? to : withTiming(to, timing(d))); }, [to, still, v, d]);
  return v;
}
