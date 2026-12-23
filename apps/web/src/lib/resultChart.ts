// S7-3 (#1643), C7-6 (#1614): what a rule's result chart draws, without drawing it: the year table, the year marks, where the
// unseen prices start, and the lines' geometry. Only what the test sent (`res.series`). Shared by the web and the native app.
export type ResultPoint = { d: string; rule: number; spy: number };
/** "+6.8%", with a real minus. */
export const pct = (v: number) => `${v > 0.05 ? "+" : v < -0.05 ? "−" : ""}${Math.abs(v).toFixed(1)}%`;

/** Each calendar year in the series: the change of the rule and of the same amount in SPY, from the year's last close
 *  before it (the series' first point for the first year) to its last close. A part year says so. */
export function yearRows(s: ResultPoint[]): { year: string; rule: number; spy: number; part: boolean }[] {
  const out: { year: string; rule: number; spy: number; part: boolean }[] = [];
  let from = s[0];
  for (let i = 0; i < s.length; i++) {
    const y = s[i].d.slice(0, 4);
    const end = i === s.length - 1 || s[i + 1].d.slice(0, 4) !== y;
    if (!end) continue;
    const first = from === s[0] && s[0].d.slice(0, 4) === y;
    out.push({ year: y, rule: (s[i].rule / from.rule - 1) * 100, spy: (s[i].spy / from.spy - 1) * 100,
      part: (first && s[0].d.slice(5) > "01-10") || (i === s.length - 1 && s[i].d.slice(5) < "12-20") });
    from = s[i];
  }
  return out;
}

/** Up to four year marks: the first point of a year, every k-th year so that no more than four are shown. */
export function yearMarks(s: ResultPoint[]): { i: number; label: string }[] {
  const all = s.flatMap((p, i) => (i > 0 && p.d.slice(0, 4) !== s[i - 1].d.slice(0, 4) ? [{ i, label: p.d.slice(0, 4) }] : []));
  const k = Math.ceil(all.length / 4);
  return all.filter((_, j) => j % k === 0);
}

/** C7-6 (#1614): the first point on or after a date (YYYY-MM-DD...), or null when the date is outside the series. */
export function indexFrom(s: ResultPoint[], date: string | null | undefined): number | null {
  if (!date || s.length < 2) return null;
  const d = date.slice(0, 10);
  if (d <= s[0].d.slice(0, 10) || d > s[s.length - 1].d.slice(0, 10)) return null;
  const i = s.findIndex((p) => p.d.slice(0, 10) >= d);
  return i > 0 ? i : null;
}

/** The chart's box in px: `m` its margins, `h` the lines' height, `s` the below-peak strip's. */
export const RESULT_BOX = { h: 200, s: 60, m: { t: 10, r: 10, b: 22, l: 44 } };
/** The lines' and the strip's paths for a chart `W` px wide with `R` px kept free at the right. */
export function resultGeometry(s: ResultPoint[], W: number, R: number) {
  const { h: H, s: S, m: M } = RESULT_BOX;
  const rule = s.map((x) => (x.rule / s[0].rule) * 100), spy = s.map((x) => (x.spy / s[0].spy) * 100);
  const lo = Math.min(...rule, ...spy), hi = Math.max(...rule, ...spy);
  const xs = (i: number) => M.l + (i / (s.length - 1)) * (W - M.l - R);
  const ys = (v: number) => M.t + (1 - (v - lo) / (hi - lo || 1)) * (H - M.t - M.b);
  const path = (vs: number[]) => vs.map((v, i) => `${i ? "L" : "M"}${xs(i).toFixed(1)},${ys(v).toFixed(1)}`).join(" ");
  let peak = -Infinity;
  const dd = rule.map((v) => { peak = Math.max(peak, v); return ((peak - v) / peak) * 100; });
  const ddMax = Math.max(...dd, 0.0001);
  const top = H + 6, depth = S - 28;
  const strip = `M${M.l},${top} ` + dd.map((d, i) => `L${xs(i).toFixed(1)},${(top + (d / ddMax) * depth).toFixed(1)}`).join(" ") + ` L${W - R},${top} Z`;
  const deepest = dd.indexOf(Math.max(...dd));
  return { rule, spy, lo, hi, xs, ys, path, dd, ddMax, strip, deepest, top, depth };
}
