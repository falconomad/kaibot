// Jest's stand-in for react-native-reanimated: every animation is already at its end, and its callback has run.
import { FlatList, Image, ScrollView, Text, View } from "react-native";

type Done = ((finished?: boolean) => void) | undefined;
const at = (v: unknown, _c?: unknown, done?: Done) => { if (done) setTimeout(() => done(true), 0); return v; };
export const makeMutable = <V>(v: V) => { const o = { value: v, get: () => o.value, set: (n: V | ((p: V) => V)) => { o.value = typeof n === "function" ? (n as (p: V) => V)(o.value) : n; }, modify: () => {}, addListener: () => {}, removeListener: () => {} }; return o; };
export const useSharedValue = <V>(v: V) => makeMutable(v);
export const useDerivedValue = <V>(f: () => V) => makeMutable(f());
export const useAnimatedStyle = (f: () => object) => f();
export const useAnimatedProps = (f: () => object) => f();
export const useAnimatedReaction = () => {};
export const useAnimatedScrollHandler = () => () => {};
export const useEvent = () => () => {}, useHandler = () => ({ context: {}, doDependenciesDiffer: false, useWeb: false }), setGestureState = () => {};
export const useReducedMotion = () => false;
export const withTiming = at, withSpring = at;
export const withDelay = (_ms: number, v: unknown) => v, withRepeat = (v: unknown) => v, withSequence = (...v: unknown[]) => v.at(-1);
export const cancelAnimation = () => {};
export const runOnJS = <F>(f: F) => f, runOnUI = <F>(f: F) => f;
export const interpolate = (x: number, [a, b]: number[], [c, d]: number[]) => c + ((Math.min(b, Math.max(a, x)) - a) / (b - a || 1)) * (d - c);
export const interpolateColor = (_x: number, _i: number[], o: string[]) => o[0];
const linear = (x: number) => x, make = () => linear;
export const Easing = { linear, ease: linear, bezier: make, in: make, out: make, inOut: make, cubic: linear, quad: linear };
const createAnimatedComponent = <C>(c: C) => c;
export default { View, Text, ScrollView, Image, FlatList, createAnimatedComponent };
/** Entering, leaving and layout animations: named, chainable, never run. */
const still: Record<string, () => unknown> = {};
for (const k of ["duration", "delay", "easing", "springify", "damping", "stiffness"]) still[k] = () => still;
export const ZoomIn = still, ZoomOut = still, FadeIn = still, FadeOut = still, FadeInDown = still, FadeInLeft = still, FadeInRight = still, LinearTransition = still;
