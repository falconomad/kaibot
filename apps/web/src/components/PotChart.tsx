import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import type { Curve } from "../lib/model";
import { day, money } from "../lib/fmt";
import { NAME } from "../brand/brand";
import { type ChartView, type OrderDay, VIEWS, belowText, changePct, ordersText, pctText } from "../lib/chartwords";
import { SPY_PRICE_ONLY, lastSpyExDividend, spyDividendNote } from "../lib/spydividend";
import { missingNote, missingSessions } from "../lib/sessions";
import { spyGapText } from "../lib/marks";
import { useDrawOnView } from "../lib/motion";
import { pointAt, scrubHandlers, useChartWidth } from "./useChartWidth";
import "./potchart.css";

// Pot vs SPY scaled to the same start. One y-axis (both are dollars). Brand system v1 (#265): the pot's line is the
// brand blue and ends in the live point; the benchmark is neutral grey, told apart by its dots and its label.
// S7-4 (#1644): the full chart draws in its box's own pixels (useChartWidth), so its 13 px labels are 13 px on a phone too;
// under 600 px it is 200 high and its end values are in the legend above it (no room on the right). The compact Home chart
// keeps its 760-unit box stretched to the card, with HTML labels on phones.
const W0 = 760, H0 = 240, M0 = { t: 12, r: 92, b: 24, l: 64 };

// Brand system v1 (section 4), owner 4 Dec 2026: the line draws itself left to right the first time a pot chart appears
// after the app starts (D7-11, #1670, Product 17 Dec 2026: once per app start; a reload is a new start; later mounts,
// on Results or a rule's test, are drawn at once) once it is partly in view (lib/motion.ts drawVisible), in --d-draw (2500 ms, ease-out), with a clip that grows by a
// transform (no repaint of the line). A poll or a live price never replays it: the clip stays mounted, so only the
// paths' `d` morphs. With reduced motion there is no clip at all. The live point pops and pulses once on a new value.

/** Optional chapter boundaries (M5 S48): a dashed rule at the first session on or after each `session`. */
export interface ChartMarker { session: string; label: string }

/** `compact` (v4 Home): no table button on phones and the SVG's own axis text is hidden there (the chart stretches);
 *  an HTML scale (top and bottom value, first and last day) stands in. The legend shows at every width.
 *  `base`: where each line's change is measured from (the run's start for All, the range's first point otherwise). */
export function PotChart({ data: raw, start, markers = [], compact = false, base, caption = null, quiet = false, benchmark = "spy",
  peaks, endLine = null, orderDays, views = false, benchLabel, band, controls }: { /** more controls for the row under the chart (Home's ranges) */ controls?: ReactNode; data: Curve[]; start: number; markers?: ChartMarker[];
  /** #1291: the dotted line is something else than SPY (the same rule replayed): its legend, short and table names */
  benchLabel?: { legend: string; short: string; table: string };
  /** #1291: a shaded area drawn in the $ view only (the tolerance around the replay): the values it spans, and its
   *  path from the chart's scales (built by the caller, lib/tracking.ts, so this first-load component stays small) */
  band?: { vals: number[]; path: (x: (i: number) => number, y: (v: number) => number) => string };
  compact?: boolean; base?: { pot: number; spy: number; same?: number }; caption?: string | null;
  /** #1331: how far each point is under the run's running peak, in per cent (from the run's start, not the range's);
   *  with it the "Below peak" view is offered */ peaks?: number[];
  /** #1331: the rule's end line (retire_drawdown_pct), drawn in the Below peak view; null: not known, not drawn */ endLine?: number | null;
  /** #1331 section 2.2: the sessions with orders, marked under the plot (null: on their way). Their line and room stand there with and without them, so nothing moves */ orderDays?: OrderDay[] | null;
  /** #1331 section 2.1: show the view switch ($ · % · Below peak) */ views?: boolean;
  /** #1331 (charts_v1 choice 1A): which SPY the dotted line is. "same": the same amount in SPY (each point's
   *  `spyMatched`, SPY at the pot's own invested share), when every point carries it; SPY fully invested (`spy`) then
   *  stays a figure in the legend and the table, not a third line. */ benchmark?: "spy" | "same";
  /** Live prices move the last point every 10 s: it follows without the pop, which that often would be a loop. */ quiet?: boolean }) {
  const same = benchmark === "same" && raw.length > 0 && raw.every((d) => d.spyMatched !== undefined);
  // the dotted line's values in `spy` (the same amount in SPY when `same`), SPY fully invested kept in `full`
  const data = useMemo(() => (same ? raw.map((d) => ({ ...d, spy: d.spyMatched!, full: d.spy })) : raw.map((d) => ({ ...d, full: d.spy }))), [raw, same]);
  const uid = useId().replace(/\W/g, ""); // the page before may still be in the document
  const [hover, setHover] = useState<number | null>(null);
  // S7-3 (#1643): a finger shows its point in the legend line above the chart (a floating box would sit under it)
  const [touch, setTouch] = useState(false);
  const [boxRef, bw] = useChartWidth<HTMLDivElement>(W0);
  const W = compact ? W0 : Math.max(280, bw);
  const narrow = !compact && W < 600;
  /** Home on a phone: the value labels in a column of their own at the right, one legend line in per cent */
  const phone = compact && bw < 600;
  const H = narrow ? 200 : H0;
  // owner, 4 Dec 2026: drawn once it is partly in view (15% of it, or 15% of the screen), once per app start (lib/motion.ts useDrawOnView)
  const [viewRef, drawState, drawn] = useDrawOnView<HTMLDivElement>("pot");
  const draw = drawState === "wait" || drawState === "go";
  // A new last value (a poll, a live price): the point pops once. Not on the first render, not when nothing changed.
  const lastPot = data.at(-1)?.pot;
  const prevPot = useRef(lastPot);
  const [pops, setPops] = useState(0);
  useEffect(() => {
    if (!quiet && lastPot !== undefined && prevPot.current !== undefined && lastPot !== prevPot.current) setPops((n) => n + 1);
    prevPot.current = lastPot;
  }, [lastPot]);
  const [table, setTable] = useState(false);
  const [viewPick, setView] = useState<ChartView>("usd");
  const hasPeaks = !!peaks && peaks.length === data.length;
  const view: ChartView = !views || (viewPick === "peak" && !hasPeaks) ? "usd" : viewPick;
  const ref = useRef<SVGSVGElement>(null);
  const days = useMemo(() => new Map(orderDays?.map((o) => [o.session, o])), [orderDays]);
  const marks = !compact && days.size > 0 && data.some((d) => days.has(d.session));
  const M = { ...M0, b: !compact && orderDays !== undefined ? 36 : M0.b, r: phone ? 18 : narrow ? 56 : same || compact ? 132 : M0.r, l: phone ? 6 : narrow ? 8 : M0.l };
  // what each view plots: `a` is the pot (or how far below its peak), `b` the dotted benchmark (none below peak)
  const pts = useMemo(() => {
    const b0 = { pot: base?.pot ?? start, spy: same ? base?.same ?? base?.pot ?? start : base?.spy ?? start };
    return data.map((d, i) => view === "pct" ? { a: (d.pot / b0.pot - 1) * 100, b: (d.spy / b0.spy - 1) * 100 }
      : view === "peak" ? { a: -(peaks?.[i] ?? 0), b: null as number | null } : { a: d.pot, b: d.spy as number | null });
  }, [data, view, base, start, peaks, same]);
  const g = useMemo(() => {
    let lo: number, hi: number;
    if (view === "usd") {
      const vals = data.flatMap((d) => [d.pot, d.spy]).concat(start, ...(band?.vals ?? []));
      lo = Math.min(...vals); hi = Math.max(...vals);
      const pad = (hi - lo) * 0.08 || start * 0.01; lo -= pad; hi += pad;
    } else if (view === "pct") {
      const vals = pts.flatMap((p) => [p.a, p.b ?? 0]).concat(0);
      lo = Math.min(...vals); hi = Math.max(...vals);
      const pad = (hi - lo) * 0.08 || 0.5; lo -= pad; hi += pad;
    } else {
      // axis honesty (section 2.1): 0 at the top, down to the end line plus 10% of it, so the distance stays in proportion
      const deepest = Math.max(0, ...pts.map((p) => -p.a));
      lo = -(endLine && endLine > 0 ? Math.max(endLine, deepest) * 1.1 : Math.max(deepest * 1.25, 1)); hi = 0;
    }
    const x = (i: number) => M.l + (data.length > 1 ? (i / (data.length - 1)) * (W - M.l - M.r) : 0);
    const y = (v: number) => M.t + (1 - (v - lo) / (hi - lo)) * (H - M.t - M.b);
    const step = niceStep((hi - lo) / 4);
    const ticks: number[] = [];
    for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + 1e-9; v += step) ticks.push(Math.abs(v) < 1e-9 ? 0 : v);
    const line = (k: "a" | "b") => pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p[k] ?? 0).toFixed(1)}`).join("");
    const pot = line("a");
    const area = !pts.length ? "" : view === "peak" ? `${pot}L${x(pts.length - 1).toFixed(1)},${y(0).toFixed(1)}L${x(0).toFixed(1)},${y(0).toFixed(1)}Z`
      : `${pot}L${x(pts.length - 1).toFixed(1)},${H - M.b}L${x(0).toFixed(1)},${H - M.b}Z`;
    // the fill fades out within 32 units below the line's highest point: a flat line is a line, never a block
    const top = pts.length ? Math.min(...pts.map((p) => y(p.a))) : M.t;
    const bandPath = view === "usd" && band ? band.path(x, y) : "";
    return { x, y, ticks, pot, spy: view === "peak" ? "" : line("b"), area, step, fillTop: top, lo, hi, bandPath };
  }, [data, start, pts, view, endLine, M.b, M.r, M.l, band, W, H]);
  /** the second label of the phone's scale: the strong line (the start), or the lowest tick when that is too near the top */
  const far = g.ticks.filter((t) => (g.y(t) - g.y(g.ticks.at(-1)!)) / H > 0.15), low = far.find((t) => t === (view === "usd" ? start : 0)) ?? far[0];
  const tk = (v: number) => (view === "usd" ? tick(v, g.step) : view === "pct" ? pctText(v) : `${Number((-v).toFixed(1))}%`);
  /** the axis line drawn strong: the start amount ($), 0% (%), the peak (Below peak) */
  const zero = view === "usd" ? start : 0;

  // Fewer than two points draw no line: say what will appear instead of an empty frame.
  if (data.length < 2) return <div className="chart-empty"><b>No history yet</b><span className="muted">The line starts at the first close and runs next to the S&amp;P 500 from the same start.</span></div>;
  const last = data[data.length - 1];
  const from0 = base ?? { pot: start, spy: start };
  // `base.spy` is SPY fully invested's base; the same amount in SPY starts from the pot's base when measured from the start
  const from = same ? { pot: from0.pot, spy: base?.same ?? from0.pot, full: from0.spy } : { ...from0, full: from0.spy };
  const h = hover !== null ? data[hover] : null;
  const hoverMark = hover === null ? undefined : markers.find((m) => data.findIndex((d) => d.session >= m.session) === hover)?.label; // Home: the dashed line's word, on touch
  const bench = benchLabel ?? (same ? { legend: "Same amount in SPY", short: "Same in SPY", table: "Same amount in SPY (price only)" }
    : { legend: "SPY, same start", short: "SPY", table: "SPY price, same start" });
  const exDiv = benchLabel ? null : lastSpyExDividend(data.slice(1).map((d) => d.session));
  const gap = missingNote(missingSessions(data.filter((d) => !d.live).map((d) => d.session)), day);
  // W6-6 (#1580): sessions in view whose SPY return is missing are drawn flat; say so
  const spyGap = benchLabel ? null : spyGapText(data.filter((d) => d.spyMissing).length);

  // S7-17 (#1652): on Home the table button sits beside the view switch under the chart; in the legend row it wrapped to
  // a row of its own once the legend grew (the same amount in SPY arriving), and moved the chart down 27 px
  const viewsSeg = views ? (<div className="seg chart-views" role="radiogroup" aria-label="Chart view" onKeyDown={(e) => {
          const on = VIEWS.filter(([k]) => k !== "peak" || hasPeaks);
          const d = e.key === "ArrowRight" || e.key === "ArrowDown" ? 1 : e.key === "ArrowLeft" || e.key === "ArrowUp" ? -1 : 0;
          if (!d) return;
          e.preventDefault();
          const next = on[(on.findIndex(([k]) => k === view) + d + on.length) % on.length][0];
          setView(next); setHover(null);
          (e.currentTarget.querySelector(`[data-v="${next}"]`) as HTMLElement | null)?.focus();
        }}>
          {VIEWS.filter(([k]) => k !== "peak" || hasPeaks).map(([k, label]) => (
            <button key={k} type="button" role="radio" data-v={k} aria-checked={view === k} tabIndex={view === k ? 0 : -1}
              onClick={() => { setView(k); setHover(null); }}>{label}</button>))}
        </div>) : null;
  const tableBtn = <button className="chart-table-btn" style={{ minHeight: 44, fontSize: "var(--t-sm)", padding: "0 var(--sp-3)" }} onClick={() => setTable(!table)}>{table ? "Show chart" : "Show table"}</button>;
  const scrub = scrubHandlers((i, t) => { setHover(i); setTouch(t); },
    (e) => pointAt(e.clientX, ref.current!.getBoundingClientRect(), W, M.l, M.r, data.length));
  const roomy = same && !narrow; // the box beside the pointer has room for SPY fully invested
  const reading = h !== null && (touch || phone); // a finger is on the line, or a window has no room for the box
  // keep the two end labels from colliding
  const lastP = pts[pts.length - 1];
  let ly1 = g.y(lastP.a), ly2 = g.y(lastP.b ?? lastP.a);
  if (Math.abs(ly1 - ly2) < 14) { const mid = (ly1 + ly2) / 2; const s = ly1 < ly2 ? -1 : 1; ly1 = mid + s * 7; ly2 = mid - s * 7; }

  return (
    <div ref={boxRef} className={compact ? "potchart compact" : narrow ? "potchart narrow" : "potchart"} data-draw={drawState}>
      {/* owner, 23 Dec 2026: the legend always holds the end values, so its lines and the chart under it never move. A mouse
          reads the day in the box beside the pointer, a finger in `.chart-read`, which lies over the legend's own place */}
      <div className={reading ? "legend chart-legend reading" : "legend chart-legend"}>
        {view === "peak" ? (
          <span><i className="sw down" aria-hidden="true" />{NAME} <b className="num">{belowText(-lastP.a)}</b>
            {endLine ? <span className="muted"> · ends the rule at {Number(endLine.toFixed(1))}%</span> : null}</span>
        ) : phone ? <><span><i className="sw pot" aria-hidden="true" />{NAME} <b className="num">{changePct(last.pot, from.pot)}</b></span>
          <span title={benchLabel ? undefined : SPY_PRICE_ONLY}><i className="sw spy" aria-hidden="true" />{bw < (same ? 345 : 310) ? bench.short : bench.legend} <b className="num">{changePct(last.spy, from.spy)}</b>{!benchLabel && <span className="sr-only">, price only</span>}</span></>
          : <span title="after costs"><i className="sw pot" aria-hidden="true" />{NAME} <b className="num">{whole(last.pot)}</b> <span className="num">{changePct(last.pot, from.pot)}</span></span>}
        {view !== "peak" && !phone && <span title={benchLabel ? undefined : SPY_PRICE_ONLY}><i className="sw spy" aria-hidden="true" />{bench.legend}{last.spyClose ? " (last close)" : ""} <b className="num">{whole(last.spy)}</b> <span className="num">{changePct(last.spy, from.spy)}</span>{!benchLabel && <span className="sr-only">, price only</span>}</span>}
        {same && view !== "peak" && !phone && <span className="muted spy-full" title={SPY_PRICE_ONLY}>SPY fully invested <b className="num">{whole(last.full)}</b> <span className="num">{changePct(last.full, from.full)}</span></span>}
        {orderDays !== undefined && <span><span className="chart-ordermark" aria-hidden="true">▲</span> Orders</span>}
        {reading && h && hover !== null && <div className="chart-read">
          <b className="chart-at num" data-readout>{day(h.session)}{hoverMark && <span className="chart-changed"> · {hoverMark}</span>}</b>
          <span><i className={view === "peak" ? "sw down" : "sw pot"} aria-hidden="true" />{NAME} <b className="num">{view === "peak" ? belowText(-pts[hover].a) : whole(h.pot)}</b></span>
          {view !== "peak" && <span><i className="sw spy" aria-hidden="true" />{bench.short} <b className="num">{whole(h.spy)}</b></span>}
          {marks && days.has(h.session) && <span><span className="chart-ordermark" aria-hidden="true">▲</span> Orders · {ordersText(days.get(h.session)!)}</span>}
        </div>}
        {!compact && !narrow && <><span className="spacer" />{tableBtn}</>}
      </div>
      {/* S7-17 (#1652): "" holds the caption's line until the book has answered, so the chart does not move down then */}
      {caption !== null && caption !== undefined && <p className="chart-caption">{caption || "\u00a0"}</p>}
      {/* W4-12 (#1226): the SPY line is price only; its ex-dividend day in view gets a footnote (lib/spydividend.ts).
          S7-15 (#1652): on Home it is one tap away behind an "i" (45 words above the line for a quarter); the invested and
          cash line above stays in view (W-4) */}
      {exDiv && (compact ? (
        <details className="chart-notes" data-note="spy-dividend"><summary><span className="chart-i" aria-hidden="true">i</span> SPY paid a dividend in this view</summary>
          <p className="chart-caption">{spyDividendNote(exDiv, day)}</p></details>
      ) : <p className="chart-caption" data-note="spy-dividend">{spyDividendNote(exDiv, day)}</p>)}
      {/* W4-14 (#1267): a trading day in view with no close is said, not drawn through silently (lib/sessions.ts) */}
      {gap && <p className="chart-caption" data-note="missing-session">{gap}</p>}
      {spyGap && <p className="chart-caption" data-note="spy-missing">{spyGap}.</p>}
      {table ? (
        <div style={{ maxHeight: 260, overflow: "auto" }}>
          <table className="list" tabIndex={0} aria-label="Pot and SPY by session"><thead><tr><th>Session</th><th className="r">Pot</th><th className="r">{bench.table}</th>{same && <th className="r">SPY fully invested</th>}
            {hasPeaks && <th className="r">Below peak</th>}{days.size > 0 && <th>Orders</th>}</tr></thead>
            <tbody>{data.map((d, i) => <tr key={d.session}><td>{day(d.session)}</td><td className="r num">{money(d.pot)}</td><td className="r num">{money(d.spy)}</td>{same && <td className="r num">{money(d.full)}</td>}
              {hasPeaks && <td className="r num">{`${Number(peaks![i].toFixed(1))}%`}</td>}
              {days.size > 0 && <td>{days.has(d.session) ? ordersText(days.get(d.session)!) : ""}</td>}</tr>)}</tbody>
          </table>
        </div>
      ) : (
        <div className="chart" ref={viewRef}>
          <svg ref={ref} viewBox={`0 0 ${W} ${H}`} preserveAspectRatio={compact ? "none" : undefined} role="img" aria-label={`${view === "peak" ? `Pot ${belowText(-lastP.a)}${endLine ? `; the rule ends at ${Number(endLine.toFixed(1))}% below peak` : ""}`
              : view === "pct" ? `Pot ${pctText(lastP.a)} versus ${bench.short} ${pctText(lastP.b ?? 0)}` : `Pot ${money(last.pot)} versus ${bench.short} ${money(last.spy)}`} at the end${marks ? `; ${data.filter((d) => days.has(d.session)).length} order days marked` : ""}${markers.length ? `; ${markers.length} settings change${markers.length === 1 ? "" : "s"} marked` : ""}`}
            {...scrub}>
            {g.ticks.map((t) => (
              <g key={t}>
                <line x1={M.l} x2={W - M.r} y1={g.y(t)} y2={g.y(t)} stroke={t === zero ? "var(--rule-strong)" : "var(--rule)"} strokeWidth={t === zero ? 1 : 0.5}
                  strokeDasharray={t === zero ? undefined : "2 3"} />
                <text x={narrow ? W - M.r + 8 : M.l - 8} y={g.y(t) + 4} textAnchor={narrow ? "start" : "end"} fill="var(--slate)" className="num axis">{tk(t)}</text>
              </g>
            ))}
            {markers.map((mk) => {
              const i = data.findIndex((d) => d.session >= mk.session);
              if (i <= 0) return null;
              return (
                <g key={mk.session + mk.label} className="fade-late">
                  <line x1={g.x(i)} x2={g.x(i)} y1={M.t} y2={H - M.b} stroke="var(--ai)" strokeWidth="1" strokeDasharray="4 4" />
                  {!compact && <text className="ct" x={g.x(i) + 4} y={M.t + 10} fill="var(--ai)">{mk.label}</text>}
                </g>
              );
            })}
            <text className="axis" x={M.l} y={H - 6} fill="var(--slate)">{day(data[0].session)}</text>
            <text className="axis" x={W - M.r} y={H - 6} fill="var(--slate)" textAnchor="end">{last.live ? "now" : day(last.session)}</text>
            {/* section 2.2: each Monday labelled (every second one past eight weeks), never on top of the first or last date */}
            {!compact && mondays(data).filter((m, k, all) => all.length <= 8 || k % 2 === 0).map(({ i, label }) => {
              const xx = g.x(i);
              if (xx - M.l < 90 || W - M.r - xx < 90) return null;
              return <text key={label} className="axis" x={xx} y={H - 6} fill="var(--slate)" textAnchor="middle">{label}</text>;
            })}
            {marks && data.map((d, i) => days.has(d.session) ? (
              <path key={`o${d.session}`} className="chart-ordertick" d={`M${g.x(i).toFixed(1)},${H - M.b + 4} l4,7 h-8 z`} fill="var(--slate)">
                <title>{`Orders ${day(d.session)} · ${ordersText(days.get(d.session)!)}`}</title></path>) : null)}
            <defs>
              <linearGradient id={`kb-potfill${uid}`} gradientUnits="userSpaceOnUse" x1="0" y1={g.fillTop.toFixed(1)} x2="0" y2={(H - M.b).toFixed(1)}>
                <stop offset="0" stopColor="var(--s-pot)" stopOpacity="0.34" /><stop offset="1" stopColor="var(--s-pot)" stopOpacity="0.02" />
              </linearGradient>
            </defs>
            {/* "wait": the clip is closed (nothing drawn, the box at its full size); "go": it opens left to right; then it is removed */}
            {draw && <clipPath id="kb-potdraw"><rect className={drawState === "go" ? "chart-draw" : "chart-wait"} x={0} y={0} width={W} height={H}
              onAnimationEnd={drawn} /></clipPath>}
            <g clipPath={draw ? "url(#kb-potdraw)" : undefined}>
              {view === "peak" ? (<>
                <path className="morph" d={g.area} fill="var(--s-down)" fillOpacity="0.24" />
                <path className="morph" d={g.pot} fill="none" stroke="var(--s-down)" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
              </>) : (<>
              {g.bandPath && <path d={g.bandPath} fill="var(--s-spy)" fillOpacity="0.12" stroke="none" data-band />}
              <path className="morph" d={g.area} fill={`url(#kb-potfill${uid})`} />
              <path className="morph" d={g.spy} fill="none" stroke="var(--s-spy)" strokeWidth="1.5" strokeDasharray="0.1 5" strokeLinecap="round" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
              <path className="morph" d={g.pot} fill="none" stroke="var(--s-pot)" strokeWidth="2.5" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
              </>)}
            </g>
            {view === "peak" && endLine ? (
              <g className="fade-late" data-endline>
                <line x1={M.l} x2={W - M.r} y1={g.y(-endLine)} y2={g.y(-endLine)} stroke="var(--loss-line)" strokeWidth="1" />
                <text className="axis" x={W - M.r} y={g.y(-endLine) - 6} fill="var(--slate)" textAnchor="end">{NAME} ends the rule at {Number(endLine.toFixed(1))}%</text>
              </g>) : null}
            {view !== "peak" && (<>
            {/* the live point: the same point as in the logo, with one faint ring */}
            <circle className="fade-late" cx={g.x(data.length - 1)} cy={g.y(lastP.a)} r="9" fill="none" stroke="var(--live)" strokeOpacity="0.35" strokeWidth="1.5" />
            <circle key={`p${pops}`} className={pops ? "fade-late point-pop" : "fade-late"} cx={g.x(data.length - 1)} cy={g.y(lastP.a)} r="5" fill="var(--live)" />
            {pops > 0 && <circle key={`r${pops}`} className="point-pulse" cx={g.x(data.length - 1)} cy={g.y(lastP.a)} r="5" fill="none" stroke="var(--live)" strokeWidth="1.5" />}
            </>)}
            {!narrow && <text className="fade-late axis" x={W - M.r + 10} y={ly1 + 4} fontWeight="600" fill="var(--ink)">{view === "peak" ? belowText(-lastP.a)
              : view === "pct" ? `Pot ${pctText(lastP.a)}` : `Pot ${whole(last.pot)}${last.live ? " now" : ""}`}</text>}
            {!narrow && view !== "peak" && <text className="fade-late axis" x={W - M.r + 10} y={ly2 + 4} fill="var(--slate)">{bench.short} {view === "pct" ? pctText(lastP.b ?? 0) : whole(last.spy)}</text>}
            {h && hover !== null && (
              <g>
                <line x1={g.x(hover)} x2={g.x(hover)} y1={M.t} y2={H - M.b} stroke="var(--stale)" strokeWidth="1" strokeDasharray="3 3" />
                <circle cx={g.x(hover)} cy={g.y(pts[hover].a)} r="4" fill={view === "peak" ? "var(--s-down)" : "var(--s-pot)"} stroke="var(--surface)" strokeWidth="2" />
                {pts[hover].b !== null && <circle cx={g.x(hover)} cy={g.y(pts[hover].b!)} r="4" fill="var(--s-spy)" stroke="var(--surface)" strokeWidth="2" />}
              </g>
            )}
          </svg>
          {compact && g.ticks.length > 0 && (
            <div className="chart-scale" aria-hidden="true">
              <span className="num" style={{ top: `${(g.y(g.ticks.at(-1)!) / H) * 100}%` }}>{tk(g.ticks.at(-1)!)}</span>
              {low !== undefined && <span className="num" style={{ top: `${(g.y(low) / H) * 100}%` }}>{tk(low)}</span>}
            </div>
          )}
          {/* Phones stretch the compact chart to fit (preserveAspectRatio none), which would draw a circle as an oval:
              there the live point is a dot laid over the chart at the line's end, in percent of the chart's box. */}
          {compact && <span key={`d${pops}`} className={`chart-point${pops ? " point-pop" : ""}`} aria-hidden="true"
            style={{ left: `${(g.x(data.length - 1) / W) * 100}%`, top: `${(g.y(lastP.a) / H) * 100}%`, ...(view === "peak" ? { display: "none" } : {}) }} />}
          {h && hover !== null && !reading && (
            <div className="tip" style={{ left: `${(g.x(hover) / W) * 100}%`, top: 0, transform: `translateX(${hover > data.length / 2 ? "-105%" : "5%"})` }}>
              <div className="muted">{day(h.session)}</div>
              {view === "peak" ? <div className="num">{belowText(-pts[hover].a)}</div> : view === "pct" ? (<>
                <div className="num">Pot {pctText(pts[hover].a)}</div>
                <div className="num muted">{bench.short} {pctText(pts[hover].b ?? 0)}</div>
                {roomy && <div className="num muted">SPY fully invested {changePct(h.full, from.full)}</div>}
              </>) : (<>
              <div className="num">Pot {money(h.pot)} {changePct(h.pot, from.pot)}</div>
              <div className="num muted">{bench.short} {money(h.spy)} {changePct(h.spy, from.spy)}</div>
              {roomy && <div className="num muted">SPY fully invested {money(h.full)} {changePct(h.full, from.full)}</div>}
              </>)}
              {days.has(h.session) && <div className="muted">Orders · {ordersText(days.get(h.session)!)}</div>}
            </div>
          )}
        </div>
      )}
      {/* outside the plot's box: the live point's place is a share of that box, so it must hold the plot alone */}
      {compact && !table && <div className="chart-days" aria-hidden="true"><span>{day(data[0].session)}</span><span>{last.live ? "now" : day(last.session)}</span></div>}
      {compact ? <div className="chart-foot">{viewsSeg}{controls}{tableBtn}</div> : narrow ? <div className="chart-foot">{viewsSeg}{tableBtn}</div> : viewsSeg}
    </div>
  );
}

/** The Mondays in the line after its first point, with their labels ("7 Dec"): the week ticks of section 2.2. */
export function mondays(data: { session: string }[]): { i: number; label: string }[] {
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const out: { i: number; label: string }[] = [];
  let lastWeek = "";
  data.forEach((d, i) => {
    const t = new Date(d.session + "T00:00:00Z");
    if (Number.isNaN(t.getTime())) return;
    const mon = new Date(t.getTime() - ((t.getUTCDay() + 6) % 7) * 86_400_000);
    const key = mon.toISOString().slice(0, 10);
    if (key !== lastWeek && i > 0) out.push({ i, label: `${mon.getUTCDate()} ${MON[mon.getUTCMonth()]}` });
    lastWeek = key;
  });
  return out;
}

function niceStep(raw: number) {
  const p = 10 ** Math.floor(Math.log10(raw)); const f = raw / p;
  return (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * p;
}
/** Axis labels that never repeat: thousands only when the step is a whole thousand (audit #13); a million and up in
 *  millions, with as many decimals as the step needs ("$1.0M", not "$1000k"; "$1.25M" on a 50k step). */
export function tick(v: number, step: number) {
  if (Math.abs(v) >= 1e6 && step >= 1000) return `$${(v / 1e6).toFixed(step >= 1e6 ? 0 : step >= 1e5 ? 1 : step >= 1e4 ? 2 : 3)}M`;
  return step >= 1000 ? `$${(v / 1000).toFixed(0)}k` : whole(v);
}
/** The end labels use the same figure as the hero, to the dollar. */
function whole(v: number) { return `$${Math.round(v).toLocaleString("en-US")}`; }
