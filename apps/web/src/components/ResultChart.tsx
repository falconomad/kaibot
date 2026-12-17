// S7-3 (#1643, with C7-5 and B7-14 of audit 7): a rule's test result as a chart that can be read. The rule and the same
// amount in SPY from 100 at the start, a below-peak strip under them, a value scale on the left and up to four year marks.
// A finger (or the mouse) on the chart shows the day, both lines and how far the rule was below its peak, in the line
// above the chart. Under it, a year table from the same series. No new figure: only what the test sent (`res.series`).
// The strip marks where the deepest fall was, without a number: the series can be sparser than the test, whose own
// "Deepest fall" figure stays the one stated. Part of the rule result page's chunk (lazy); no chart library.
import { useMemo, useState } from "react";
import { dateWord } from "../lib/fmt";
import { pointAt, scrubHandlers, useChartWidth } from "./useChartWidth";
import "./resultchart.css";

type Pt = { d: string; rule: number; spy: number };
const H = 200, S = 60, M = { t: 10, r: 10, b: 22, l: 44 };
const pct = (v: number) => `${v > 0.05 ? "+" : v < -0.05 ? "−" : ""}${Math.abs(v).toFixed(1)}%`;

/** Each calendar year in the series: the change of the rule and of the same amount in SPY, from the year's last close
 *  before it (the series' first point for the first year) to its last close. A part year says so. */
export function yearRows(s: Pt[]): { year: string; rule: number; spy: number; part: boolean }[] {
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
export function yearMarks(s: Pt[]): { i: number; label: string }[] {
  const all = s.flatMap((p, i) => (i > 0 && p.d.slice(0, 4) !== s[i - 1].d.slice(0, 4) ? [{ i, label: p.d.slice(0, 4) }] : []));
  const k = Math.ceil(all.length / 4);
  return all.filter((_, j) => j % k === 0);
}

export function ResultChart({ series: s }: { series: Pt[] }) {
  const [boxRef, bw] = useChartWidth<HTMLElement>(640);
  const W = Math.max(280, bw);
  const [hover, setHover] = useState<number | null>(null);
  const g = useMemo(() => {
    const rule = s.map((x) => (x.rule / s[0].rule) * 100), spy = s.map((x) => (x.spy / s[0].spy) * 100);
    const lo = Math.min(...rule, ...spy), hi = Math.max(...rule, ...spy);
    const xs = (i: number) => M.l + (i / (s.length - 1)) * (W - M.l - M.r);
    const ys = (v: number) => M.t + (1 - (v - lo) / (hi - lo || 1)) * (H - M.t - M.b);
    const path = (vs: number[]) => vs.map((v, i) => `${i ? "L" : "M"}${xs(i).toFixed(1)},${ys(v).toFixed(1)}`).join(" ");
    let peak = -Infinity;
    const dd = rule.map((v) => { peak = Math.max(peak, v); return ((peak - v) / peak) * 100; });
    const ddMax = Math.max(...dd, 0.0001);
    const top = H + 6, depth = S - 28;
    const strip = `M${M.l},${top} ` + dd.map((d, i) => `L${xs(i).toFixed(1)},${(top + (d / ddMax) * depth).toFixed(1)}`).join(" ") + ` L${W - M.r},${top} Z`;
    const deepest = dd.indexOf(Math.max(...dd));
    return { rule, spy, lo, hi, xs, ys, path, dd, ddMax, strip, deepest, top, depth };
  }, [s, W]);
  const years = useMemo(() => yearRows(s), [s]);
  const marks = useMemo(() => yearMarks(s), [s]);
  const scrub = scrubHandlers((i) => setHover(i), (e) => pointAt(e.clientX, (e.currentTarget as Element).getBoundingClientRect(), W, M.l, M.r, s.length));
  const n = s.length - 1, at = hover ?? n;
  const last = g.rule[n], lastSpy = g.spy[n];
  return (
    <figure className="rules-chart result-chart" style={{ margin: 0 }} ref={boxRef}>
      {/* the line above the chart: the end values, or the day under the finger */}
      <p className="legend chart-legend result-readout num" data-readout={hover !== null ? "" : undefined}>
        <b className="chart-at">{hover !== null ? dateWord(s[at].d) : "At the end"}</b>{" "}
        <span><span className="rules-key pot" aria-hidden="true" /> rule <b>{g.rule[at].toFixed(0)}</b></span>{" "}
        <span><span className="rules-key spy" aria-hidden="true" /> same in SPY <b>{g.spy[at].toFixed(0)}</b></span>{" "}
        <span>{g.dd[at] < 0.05 ? "at its peak" : `${g.dd[at].toFixed(1)}% below peak`}</span>
      </p>
      <svg viewBox={`0 0 ${W} ${H + S}`} role="img" {...scrub}
        aria-label={`From 100 at the start: the rule ends at ${last.toFixed(0)}, the same amount in SPY at ${lastSpy.toFixed(0)}. Below: how far the rule was below its peak, deepest ${g.ddMax.toFixed(1)}%.`}>
        {[g.hi, g.lo].map((v, k) => (
          <g key={k}>
            <line x1={M.l} x2={W - M.r} y1={g.ys(v)} y2={g.ys(v)} stroke="var(--rule)" strokeWidth="0.5" strokeDasharray="2 3" />
            <text className="axis num" x={M.l - 6} y={g.ys(v) + 4} textAnchor="end" fill="var(--slate)">{v.toFixed(0)}</text>
          </g>
        ))}
        {g.lo < 100 && g.hi > 100 && <line x1={M.l} x2={W - M.r} y1={g.ys(100)} y2={g.ys(100)} stroke="var(--rule-strong)" strokeWidth="1" />}
        {marks.map((m) => (
          <g key={m.label}>
            <line x1={g.xs(m.i)} x2={g.xs(m.i)} y1={H - M.b} y2={H - M.b + 4} stroke="var(--rule-strong)" />
            <text className="axis num" x={g.xs(m.i)} y={H - 6} textAnchor="middle" fill="var(--slate)">{m.label}</text>
          </g>
        ))}
        <path d={g.path(g.spy)} fill="none" stroke="var(--s-spy)" strokeWidth="2" strokeDasharray="2 4" strokeLinecap="round" />
        <path d={g.path(g.rule)} fill="none" stroke="var(--s-pot)" strokeWidth="2" strokeLinejoin="round" />
        <path d={g.strip} fill="var(--surface-2)" stroke="var(--rule-strong)" strokeWidth="1" />
        <text className="axis num" x={Math.min(Math.max(g.xs(g.deepest), M.l + 44), W - M.r - 44)} y={g.top + g.depth + 16} textAnchor="middle" fill="var(--slate)">
          deepest fall</text>
        {hover !== null && <g aria-hidden="true">
          <line x1={g.xs(hover)} x2={g.xs(hover)} y1={M.t} y2={g.top + g.depth} stroke="var(--stale)" strokeWidth="1" strokeDasharray="3 3" />
          <circle cx={g.xs(hover)} cy={g.ys(g.rule[hover])} r="4" fill="var(--s-pot)" stroke="var(--surface)" strokeWidth="2" />
          <circle cx={g.xs(hover)} cy={g.ys(g.spy[hover])} r="4" fill="var(--s-spy)" stroke="var(--surface)" strokeWidth="2" />
        </g>}
      </svg>
      <figcaption className="muted rules-note">
        From 100 at the start · <span className="rules-key pot" aria-hidden="true" /> the rule · <span className="rules-key spy" aria-hidden="true" /> the same amount in SPY · grey: below its peak
        {s.length > 1 && <> · {dateWord(s[0].d)} to {dateWord(s[n].d)}</>}
      </figcaption>
      {years.length > 1 && (
        <table className="list result-years" aria-label="Year by year">
          <thead><tr><th>Year</th><th className="r">Rule</th><th className="r">Same amount in SPY</th></tr></thead>
          <tbody>{years.map((y) => (
            <tr key={y.year}><td>{y.year}{y.part ? <span className="muted"> (part)</span> : null}</td>
              <td className="r num">{pct(y.rule)}</td><td className="r num">{pct(y.spy)}</td></tr>))}</tbody>
        </table>
      )}
    </figure>
  );
}
