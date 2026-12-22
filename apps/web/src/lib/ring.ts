// The pot as a ring (owner, 22 Dec 2026: "a pie chart is better with cool animations here"): the geometry and the words,
// shared by the web and the phone app. A slice is a sector, in a fixed order, then cash; inside a slice hairlines show
// its single stocks. Angles are degrees clockwise from the top. Pure, but for useRing: the frames of its motion.
import { useEffect, useRef, useState } from "react";
import { money } from "./fmt";
import { SECTOR_ICON } from "./hues";
import { sectorName } from "./sectors";

export interface RingStock { symbol: string; value: number; sector: string | null }
export interface Slice { key: string; name: string; value: number; /** of the pot */ pct: number; from: number; to: number;
  /** the slice's stocks, largest first */ stocks: string[]; /** where a hairline stands between two of them */ cuts: number[] }

/** The box is 220 square; a picked slice moves out and grows, and still fits. */
export const RING = { size: 220, c: 110, inner: 68, outer: 97, lift: 5, grow: 5 } as const;
/** The drawing, a changed value's glide, and a pick, in ms. */
export const RING_MS = { open: 700, glide: 450, pick: 240 } as const;
/** No slice is thinner than this: one of 1% is still seen. Its words give the true share. */
const MIN = 7;
/** Two stocks nearer than this would run into one line. */
const MIN_CUT = 2;
const ORDER = [...Object.keys(SECTOR_ICON), "other"];

/** A sector this app has a hue and an icon for; anything else (no code, an unknown one) is "Other", in grey. */
export const knownSector = (s: string | null) => (s && Object.prototype.hasOwnProperty.call(SECTOR_ICON, s) ? s : "other");
/** Whether a row shows under the filter (null: every row). */
export const inFilter = (only: string | null, sector: string | null) => only === null || knownSector(sector) === only;

export function ringSlices(stocks: RingStock[], cash: number | null, pot: number): Slice[] {
  if (!(pot > 0)) return [];
  const by = new Map<string, RingStock[]>();
  for (const s of stocks) if (s.value > 0) by.set(knownSector(s.sector), [...(by.get(knownSector(s.sector)) ?? []), s]);
  const parts = ORDER.filter((k) => by.has(k)).map((k) => { const list = [...by.get(k)!].sort((a, b) => b.value - a.value);
    return { key: k, name: k === "other" ? "Other" : sectorName(k), list, value: list.reduce((n, s) => n + s.value, 0) }; });
  if (cash !== null && cash > 0) parts.push({ key: "cash", name: "Cash", list: [], value: cash });
  const total = parts.reduce((n, p) => n + p.value, 0);
  if (!(total > 0)) return [];
  // the thin ones get their least width, the others share what is left
  const raw = parts.map((p) => (p.value / total) * 360), thin = raw.map((d) => d < MIN), rest = raw.reduce((n, d, i) => n + (thin[i] ? 0 : d), 0), room = 360 - MIN * thin.filter(Boolean).length;
  let at = 0;
  return parts.map((p, i) => {
    const from = at, sweep = thin[i] && rest > 0 ? MIN : rest > 0 ? (raw[i] / rest) * room : raw[i], cuts: number[] = [];
    at = i === parts.length - 1 ? 360 : from + sweep;
    let run = 0, last = from;
    for (const s of p.list.slice(0, -1)) { run += s.value; const a = from + (run / p.value) * (at - from); if (a - last >= MIN_CUT && at - a >= MIN_CUT) { cuts.push(a); last = a; } }
    return { key: p.key, name: p.name, value: p.value, pct: (p.value / pot) * 100, from, to: at, stocks: p.list.map((s) => s.symbol), cuts };
  });
}

const n = (v: number) => Number(v.toFixed(2));
const point = (r: number, deg: number) => { const a = ((deg - 90) * Math.PI) / 180; return `${n(RING.c + r * Math.cos(a))},${n(RING.c + r * Math.sin(a))}`; };
/** A piece of the ring from one angle to another; a whole ring is two halves (an arc cannot end where it starts). */
export function arcPath(from: number, to: number, inner: number = RING.inner, outer: number = RING.outer): string {
  if (to - from <= 0.01) return "";
  if (to - from >= 359.99) return arcPath(from, from + 180, inner, outer) + arcPath(from + 180, from + 359.98, inner, outer);
  const big = to - from > 180 ? 1 : 0;
  return `M${point(outer, from)}A${outer},${outer} 0 ${big} 1 ${point(outer, to)}L${point(inner, to)}A${inner},${inner} 0 ${big} 0 ${point(inner, from)}Z`;
}
export interface Frame { /** how much of the ring is drawn, 0 to 1 */ open: number; slices: Slice[]; /** how far each slice is moved out, 0 to 1 */ lift: Record<string, number> }
/** One slice as drawn in a frame: its shape, its hairlines, and where it is moved to. */
export function sliceShape(s: Slice, f: Frame, alone: boolean) {
  const l = f.lift[s.key] ?? 0, end = 360 * f.open, gap = alone ? 0 : Math.min(0.8, (s.to - s.from) / 6), to = Math.min(s.to - gap, end), outer = RING.outer + RING.grow * l;
  const mid = (((s.from + s.to) / 2 - 90) * Math.PI) / 180, out = alone ? 0 : RING.lift * l;
  return { d: arcPath(s.from + gap, to, RING.inner, outer), cuts: s.cuts.filter((a) => a < end).map((a) => `M${point(RING.inner, a)}L${point(outer, a)}`).join(""), x: n(out * Math.cos(mid)), y: n(out * Math.sin(mid)) };
}
/** The slice under a finger, in the box's own units: "centre" inside the ring, null beside it. `loose`: a finger that
 *  drags round the ring may leave its band. */
export function sliceAt(slices: Slice[], x: number, y: number, loose = false): string | null {
  const dx = x - RING.c, dy = y - RING.c, r = Math.hypot(dx, dy);
  if (r < (loose ? 18 : RING.inner - 6)) return "centre";
  if (!loose && r > RING.outer + 10) return null;
  const a = (((Math.atan2(dy, dx) * 180) / Math.PI) + 90 + 360) % 360;
  return slices.find((s) => a >= s.from && a < s.to)?.key ?? null;
}

const share = (p: number) => (p > 0 && p < 1 ? "<1%" : `${Math.round(p)}%`);
/** The words in the middle: what is invested, or the picked slice. */
export function ringCentre(slices: Slice[], only: string | null, pot: number) {
  const s = slices.find((x) => x.key === only), invested = slices.reduce((v, x) => v + (x.key === "cash" ? 0 : x.value), 0);
  return s ? { key: s.key, title: s.name, pct: s.pct, amount: money(s.value) } : { key: "all", title: "Invested", pct: pot > 0 ? (invested / pot) * 100 : 0, amount: money(invested) };
}
export const shareText = share;
/** What a screen reader hears for the picture. */
export function ringSentence(slices: Slice[], pot: number): string {
  const c = ringCentre(slices, null, pot);
  return `The pot by sector: ${share(c.pct)} invested, ${c.amount}. ${slices.map((s) => `${s.name} ${share(s.pct)}`).join(", ")}.`;
}

const ease = (t: number) => 1 - (1 - t) ** 3;
const mix = (a: number, b: number, t: number) => a + (b - a) * t;
/** Between two rings: a slice glides from its old angles to its new ones; a new one grows where it belongs. */
export function mixSlices(a: Slice[], b: Slice[], t: number): Slice[] {
  if (t >= 1) return b;
  const was = new Map(a.map((s) => [s.key, s]));
  let edge = 0;
  return b.map((s) => {
    const o = was.get(s.key), from = o ? o.from : edge, to = o ? o.to : edge, f = mix(from, s.from, t), e = mix(to, s.to, t);
    edge = to;
    return { ...s, from: f, to: e, cuts: s.cuts.map((c) => f + ((c - s.from) / (s.to - s.from)) * (e - f)) };
  });
}
const moved = (a: Slice[], b: Slice[]) => a.length !== b.length || b.some((s, i) => s.key !== a[i].key || Math.abs(s.to - a[i].to) > 0.4);

/** The ring's frames: it draws itself once, glides when a value changes, and moves the picked slice out. `still`
 *  (reduced motion): every state at once. */
export function useRing(target: Slice[], only: string | null, still: boolean): Frame {
  const [frame, setFrame] = useState<Frame>(() => ({ open: still ? 1 : 0, slices: target, lift: {} })), now = useRef(frame);
  useEffect(() => {
    const put = (f: Frame) => { now.current = f; setFrame(f); };
    const a = now.current, lift = (t: number) => Object.fromEntries(target.map((s) => [s.key, mix(a.lift[s.key] ?? 0, s.key === only ? 1 : 0, t)]));
    const glide = moved(a.slices, target), picks = target.some((s) => (a.lift[s.key] ?? 0) !== (s.key === only ? 1 : 0));
    if (still || (a.open >= 1 && !glide && !picks)) { put({ open: 1, slices: target, lift: lift(1) }); return; }
    const ms = a.open < 1 ? RING_MS.open * (1 - a.open) : glide ? RING_MS.glide : RING_MS.pick;
    let id = 0, start: number | null = null;
    const step = (ts: number) => {
      start ??= ts;
      const t = Math.min(1, (ts - start) / ms), k = ease(t);
      put({ open: mix(a.open, 1, k), slices: mixSlices(a.slices, target, k), lift: lift(k) });
      if (t < 1) id = requestAnimationFrame(step);
    };
    id = requestAnimationFrame(step);
    return () => cancelAnimationFrame(id);
  }, [target, only, still]);
  return frame;
}
