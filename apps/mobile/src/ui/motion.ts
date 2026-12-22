import { Easing, useReducedMotion, type WithTimingConfig } from "react-native-reanimated";
import { duration, ease } from "@kaibot/shared/tokens";

const curve = (k: keyof typeof ease) => { const [a, b, c, d] = ease[k]; return Easing.bezier(a, b, c, d); };
/** The web's speeds and curves (v4tokens.css): `timing("move")` is 240 ms on --ease. */
export const timing = (d: keyof typeof duration, e: keyof typeof ease = "ease"): WithTimingConfig => ({ duration: duration[d], easing: curve(e) });
/** The web's --ease-spring: a damped spring that settles in about 440 ms. */
export const spring = { damping: 20, stiffness: 180, mass: 1 } as const;
const STILL = "kb-pause-animations";
/** Settings' "Pause animations", kept under the web's key when it has one. */
export const stillSaved = () => { try { return localStorage.getItem(STILL) === "1"; } catch { return false; } };
/** No motion: the phone's Reduce Motion, or Settings' Pause animations. */
export function useStill(): boolean { return useReducedMotion() || stillSaved(); }
