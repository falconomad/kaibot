// The pot as a ring (owner, 22 Dec 2026: "a pie chart is better with cool animations here"): the geometry and the words,
// shared by the web and the phone app. A slice is a sector, in a fixed order, then cash. Its look is one set of
// numbers (RING) and one set of colours (RING_COLOURS). Angles are degrees clockwise from the top. Pure, but for useRing: the frames of its motion.
import { useEffect, useRef, useState } from "react";
import { money } from "./fmt";
import { SECTOR_ICON } from "./hues";
import { nearCap, sectorName } from "./sectors";

export interface RingStock { symbol: string; value: number; sector: string | null }
export interface Slice { key: string; name: string; value: number; /** of the pot */ pct: number; from: number; to: number;
  /** the slice's stocks, largest first */ stocks: string[] }

/** The ring's look, in the units of its box (work/ios/ring_versions.md): other numbers are another look. */
export interface RingLook { size: number; c: number; inner: number; outer: number; /** each piece's round corners */ corner: number; /** between two pieces, as wide inside as outside */ gap: number;
  /** how much black stands in a piece's colour at its inner edge, and how much white at its outer: [every sector, cash] */ shade: [number, number]; light: [number, number];
  /** a picked piece: how far it grows out and in, and how far it moves out */ growOut: number; growIn: number; lift: number }
/** Thick pieces with round corners and a soft gradient. */
export const RING: RingLook = { size: 260, c: 130, inner: 80, outer: 118, corner: 8, gap: 4, shade: [0.2, 0.12], light: [0.12, 0.05], growOut: 6, growIn: 2, lift: 0 };
/** A sector's colour in the ring and on its chip: [dark, light]. Checked for colour-blind neighbours in this order; the
 *  gap, the chip's icon and its words say it too. */
export const RING_COLOURS: Record<string, [dark: string, light: string]> = {
  XLK: ["#0BA9B9", "#0A8FAE"], XLC: ["#4A84FF", "#1F45D8"], XLY: ["#B512C8", "#B858F2"], XLP: ["#C09800", "#A87B00"], XLV: ["#E4156F", "#C8105C"], XLF: ["#12B5A0", "#0A9A8E"],
  XLI: ["#F56E0A", "#E25C00"], XLE: ["#99660A", "#87560A"], XLU: ["#30B558", "#2F9A3C"], XLRE: ["#DC3048", "#A8163A"], XLB: ["#7D6BF0", "#6A56E0"], other: ["#8E97A6", "#6D7685"], cash: ["#3B424E", "#C5CBD5"],
};
/** The drawing, a changed value's glide, and a pick, in ms. */
export const RING_MS = { open: 700, glide: 450, pick: 240 } as const;
/** No slice is thinner than this: one of 1% is still seen. Its words give the true share. */
const MIN = 7;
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
    const from = at, sweep = thin[i] && rest > 0 ? MIN : rest > 0 ? (raw[i] / rest) * room : raw[i];
    at = i === parts.length - 1 ? 360 : from + sweep;
    return { key: p.key, name: p.name, value: p.value, pct: (p.value / pot) * 100, from, to: at, stocks: p.list.map((s) => s.symbol) };
  });
}

const n = (v: number) => Number(v.toFixed(2)), rad = (deg: number) => (deg * Math.PI) / 180;
/** A piece of the ring from one angle to another, its four corners round and its sides parallel to its neighbours', so
 *  the gap is as wide inside as outside. A thin piece has smaller corners; one too thin to draw is "". `whole`: no gap. */
export function piecePath(from: number, to: number, inner: number, outer: number, corner: number, gap: number, whole = false): string {
  const c = RING.c;
  if (whole && to - from >= 359.9) {
    const ring = (r: number, way: 0 | 1) => `M${n(c)},${n(c - r)}A${n(r)},${n(r)} 0 1 ${way} ${n(c)},${n(c + r)}A${n(r)},${n(r)} 0 1 ${way} ${n(c)},${n(c - r)}Z`;
    return ring(outer, 1) + ring(inner, 0);
  }
  const half = Math.min(90, (to - from) / 2), sin = Math.sin(rad(half)), room = half > 60 ? corner : (inner * sin - gap / 2) / (1 - sin) - 0.4;
  const r = Math.min(corner, (outer - inner) / 2 - 0.01, room);
  if (!(r > 0.3)) return "";
  // each corner's circle stands at this angle inside its edge, on the outer and on the inner side
  const off = (R: number) => (Math.asin((gap / 2 + r) / R) * 180) / Math.PI, ro = outer - r, ri = inner + r, a0 = from + off(ro), a1 = to - off(ro), b0 = from + off(ri), b1 = to - off(ri);
  const at = (R: number, deg: number, edge = 0, side = 0) => `${n(c + R * Math.sin(rad(deg)) + side * r * Math.cos(rad(edge)))},${n(c - R * Math.cos(rad(deg)) + side * r * Math.sin(rad(edge)))}`;
  const turn = `A${n(r)},${n(r)} 0 0 1 `, big = (x: number, y: number) => (y - x > 180 ? 1 : 0);
  return `M${at(outer, a0)}A${n(outer)},${n(outer)} 0 ${big(a0, a1)} 1 ${at(outer, a1)}${turn}${at(ro, a1, to, 1)}L${at(ri, b1, to, 1)}${turn}${at(inner, b1)}`
    + `A${n(inner)},${n(inner)} 0 ${big(b0, b1)} 0 ${at(inner, b0)}${turn}${at(ri, b0, from, -1)}L${at(ro, a0, from, -1)}${turn}${at(outer, a0)}Z`;
}
export interface Frame { /** how much of the ring is drawn, 0 to 1 */ open: number; slices: Slice[]; /** how far each slice is moved out, 0 to 1 */ lift: Record<string, number> }
/** One slice as drawn in a frame: its shape, and where it is moved to. */
export function sliceShape(s: Slice, f: Frame, alone: boolean, look: RingLook = RING) {
  const l = f.lift[s.key] ?? 0, mid = rad((s.from + s.to) / 2), out = alone ? 0 : look.lift * l;
  return { d: piecePath(s.from, Math.min(s.to, 360 * f.open), look.inner - look.growIn * l, look.outer + look.growOut * l, look.corner, look.gap, alone), x: n(out * Math.sin(mid)), y: n(-out * Math.cos(mid)) };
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
/** The words in the middle: what is invested, or the picked slice; a sector beside the level's sector `limit` in percent
 *  (`near`: from 90% of it, lib/sectors.nearCap). */
export function ringCentre(slices: Slice[], only: string | null, pot: number, limit: number | null = null) {
  const s = slices.find((x) => x.key === only), invested = slices.reduce((v, x) => v + (x.key === "cash" ? 0 : x.value), 0);
  return s ? { key: s.key, title: s.name, pct: s.pct, amount: money(s.value), ...(limit !== null && s.key !== "cash" && s.key !== "other" ? { limit: `limit ${limit}%`, near: nearCap(s.pct, limit) } : { limit: null, near: false }) } : { key: "all", title: "Invested", pct: pot > 0 ? (invested / pot) * 100 : 0, amount: money(invested), limit: null, near: false };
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
    return { ...s, from: f, to: e };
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
    let id = 0;
    // from now, not from the first frame: on a busy machine the ring is late in its drawing, never late with its figures
    const start = performance.now();
    const step = () => {
      const t = Math.min(1, (performance.now() - start) / ms), k = ease(t);
      put({ open: mix(a.open, 1, k), slices: mixSlices(a.slices, target, k), lift: lift(k) });
      if (t < 1) id = requestAnimationFrame(step);
    };
    id = requestAnimationFrame(step);
    return () => cancelAnimationFrame(id);
  }, [target, only, still]);
  return frame;
}
