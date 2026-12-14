// The pot chart's maths, the same as the web's PotChart (apps/web/src/components/PotChart.tsx, charts_v1 section 2):
// three views ($, %, Below peak), one y-axis each; the axis padding, the nice steps and the tick words. Pure, so the
// native chart (react-native-svg) and its tests share it; the web's chart moves onto it when its lane settles.
import type { Curve } from "./model";

export type ChartView = "usd" | "pct" | "peak";
export const VIEWS: [ChartView, string][] = [["usd", "$"], ["pct", "%"], ["peak", "Below peak"]];
export const RANGES = [["1W", 5, "1W"], ["1M", 21, "1M"], ["3M", 63, "3M"], ["ALL", 0, "All"]] as const;
export type RangeKey = (typeof RANGES)[number][0];
/** Only ranges that show less than All (stakeholder, 19 Nov 2026). */
export const rangesFor = (points: number): RangeKey[] => RANGES.filter(([, keep]) => keep === 0 || points > keep + 1).map(([k]) => k);

export function niceStep(raw: number): number {
  if (!(raw > 0) || !Number.isFinite(raw)) return 1;
  const p = 10 ** Math.floor(Math.log10(raw)); const f = raw / p;
  return (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * p;
}
const whole = (v: number) => `$${Math.round(v).toLocaleString("en-US")}`;
export function tick(v: number, step: number): string {
  if (Math.abs(v) >= 1e6 && step >= 1000) return `$${(v / 1e6).toFixed(step >= 1e6 ? 0 : step >= 1e5 ? 1 : step >= 1e4 ? 2 : 3)}M`;
  return step >= 1000 ? `$${(v / 1000).toFixed(0)}k` : whole(v);
}
export const pctText = (v: number) => `${v > 0.05 ? "+" : v < -0.05 ? "−" : ""}${Math.abs(v).toFixed(1)}%`;
export const belowText = (v: number) => (v < 0.05 ? "At its peak" : `${Number(v.toFixed(1))}% below peak`);

/** How far each point is under the run's running peak, in per cent, from the run's start (Live.tsx). */
export function belowPeak(c: Pick<Curve, "pot">[], start: number): number[] {
  let peak = start;
  return c.map((p) => { peak = Math.max(peak, p.pot); return peak > 0 ? Math.max(0, (1 - p.pot / peak) * 100) : 0; });
}

export interface ChartInput {
  data: Curve[]; start: number; view: ChartView; peaks?: number[]; endLine?: number | null;
  /** where each line's change is measured from (the run's start for All, the range's first point otherwise) */
  base?: { pot: number; spy: number; same?: number };
  /** the dotted line is the same amount in SPY (every point carries `spyMatched`) */ same?: boolean;
  width: number; height: number; pad?: { t: number; r: number; b: number; l: number };
}
export interface ChartGeometry {
  pot: string; spy: string; area: string; ticks: { v: number; y: number; label: string }[];
  zeroY: number; endY: number | null; last: { x: number; y: number } | null; lo: number; hi: number;
}

export function chartGeometry(x: ChartInput): ChartGeometry {
  const M = x.pad ?? { t: 8, r: 8, b: 8, l: 8 };
  const W = x.width, H = x.height, data = x.data, view = x.view;
  const same = !!x.same && data.length > 0 && data.every((d) => d.spyMatched !== undefined);
  const spyOf = (d: Curve) => (same ? d.spyMatched! : d.spy);
  const b0 = { pot: x.base?.pot ?? x.start, spy: same ? x.base?.same ?? x.base?.pot ?? x.start : x.base?.spy ?? x.start };
  const pts = data.map((d, i) => view === "pct" ? { a: (d.pot / b0.pot - 1) * 100, b: (spyOf(d) / b0.spy - 1) * 100 as number | null }
    : view === "peak" ? { a: -(x.peaks?.[i] ?? 0), b: null } : { a: d.pot, b: spyOf(d) as number | null });
  let lo: number, hi: number;
  if (view === "usd") {
    const vals = data.flatMap((d) => [d.pot, spyOf(d)]).concat(x.start);
    lo = Math.min(...vals); hi = Math.max(...vals);
    const pad = (hi - lo) * 0.08 || x.start * 0.01 || 1; lo -= pad; hi += pad;
  } else if (view === "pct") {
    const vals = pts.flatMap((p) => [p.a, p.b ?? 0]).concat(0);
    lo = Math.min(...vals); hi = Math.max(...vals);
    const pad = (hi - lo) * 0.08 || 0.5; lo -= pad; hi += pad;
  } else {
    const deepest = Math.max(0, ...pts.map((p) => -p.a));
    const end = x.endLine ?? null;
    lo = -(end && end > 0 ? Math.max(end, deepest) * 1.1 : Math.max(deepest * 1.25, 1)); hi = 0;
  }
  const px = (i: number) => M.l + (data.length > 1 ? (i / (data.length - 1)) * (W - M.l - M.r) : 0);
  const py = (v: number) => M.t + (1 - (v - lo) / (hi - lo)) * (H - M.t - M.b);
  const step = niceStep((hi - lo) / 4);
  const ticks: ChartGeometry["ticks"] = [];
  for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + 1e-9; v += step) {
    const t = Math.abs(v) < 1e-9 ? 0 : v;
    ticks.push({ v: t, y: py(t), label: view === "usd" ? tick(t, step) : view === "pct" ? pctText(t) : `${Number((-t).toFixed(1))}%` });
  }
  const line = (k: "a" | "b") => pts.map((p, i) => `${i ? "L" : "M"}${px(i).toFixed(1)},${py(p[k] ?? 0).toFixed(1)}`).join("");
  const pot = line("a");
  const area = !pts.length ? "" : view === "peak"
    ? `${pot}L${px(pts.length - 1).toFixed(1)},${py(0).toFixed(1)}L${px(0).toFixed(1)},${py(0).toFixed(1)}Z`
    : `${pot}L${px(pts.length - 1).toFixed(1)},${H - M.b}L${px(0).toFixed(1)},${H - M.b}Z`;
  const endLine = view === "peak" && x.endLine && x.endLine > 0 ? py(-x.endLine) : null;
  const lastPt = pts.at(-1);
  return { pot, spy: view === "peak" ? "" : line("b"), area, ticks, zeroY: py(view === "usd" ? x.start : 0), endY: endLine,
    last: lastPt ? { x: px(pts.length - 1), y: py(lastPt.a) } : null, lo, hi };
}
