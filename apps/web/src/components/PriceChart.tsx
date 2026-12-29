// #1331 (charts_v1 section 4): one stock's price in its sheet. One axis (dollars); the price in --ink 2 px (blue is the
// pot), the 100-day average the rule sells below in --control 1 px solid (dotted belongs to the benchmark), the first
// buy as a point with its label. Nothing filled between the lines. Draws once, not with reduced motion
// (lib/motion). A table stands behind it. Data: kb_price_history (#1354, 0076).
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useState } from "react";
import { api } from "../lib/api";
import { day, px } from "../lib/fmt";
import { STALE } from "../lib/poll";
import { parsePrices, type PricePoint } from "../lib/pricehistory";
import { pointAt, scrubHandlers, useChartWidth } from "./useChartWidth";
import "./bars.css";

// S7-3 / S7-4 (#1643, #1644): drawn in the box's own pixels, so the labels are 13 px on a phone (they were 6 px); under
// 600 px the last price and the average move to a line above the chart, and a finger on the chart shows its day there.
const W0 = 760, M0 = { t: 14, r: 150, b: 22, l: 56 };
const dm = (s: string) => new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }).format(new Date(s + "T00:00:00Z"));

/** The first buy's day and the holding's average cost. R19-APP-2: a stock can be bought on more than one day, so the average is no price
 *  of that day: the words say "First bought" and "average", and the point is that day's close (the next one, where that day has none). */
interface PriceMark { session: string; price: number }
export function PriceChartBlock({ symbol, mark }: { symbol: string; mark?: PriceMark | null }) {
  const q = useQuery({ queryKey: ["price-history", symbol], queryFn: () => api.priceHistory(symbol, 90), staleTime: STALE.daily, retry: false });
  const room = (says?: ReactNode) => <PriceRoom price={mark?.price ?? 100}>{says}</PriceRoom>;
  if (q.isPending) return room();
  if (q.isError) return room(<>Price history not loaded. <button type="button" className="linkish" onClick={() => q.refetch()}>Try again</button></>);
  const pts = parsePrices(q.data);
  if (q.data === null) return room("Price history: not available yet.");
  if (pts.length < 2) return room("Price history: not enough closes yet.");
  return <PriceChart pts={pts} mark={mark ?? null} />;
}

const frame = (bw: number) => { const W = Math.max(280, bw), narrow = W < 600; return { W, narrow, H: narrow ? 180 : 160 }; };

/** The chart's own room, part for part, before its closes are here and when there are none: whatever the answer is, nothing
 *  under it moves (owner, 26 Dec 2026). `price`: about what the stock costs, so that the grey line is as long as the real one. */
function PriceRoom({ price, children }: { price: number; children?: ReactNode }) {
  const [boxRef, bw] = useChartWidth<HTMLDivElement>(W0), { narrow, H } = frame(bw), says = children !== undefined;
  const bar = (x: string) => <span className={says ? undefined : "sk sk-t"} style={{ flex: "none", visibility: says ? "hidden" : undefined }}>{x}</span>;
  return (
    <div className="pricechart" ref={boxRef} {...(says ? {} : { role: "status", "aria-label": "Loading the price history" })}>
      <span className="linkish" aria-hidden="true" style={{ visibility: "hidden" }} />
      <p className="legend chart-legend price-readout num" data-two={narrow || undefined} aria-hidden="true">{narrow ? <>{bar(`${px(price)} at the close on 24 Dec`)}{bar(`100-day avg ${px(price)}`)}</> : <span>&nbsp;</span>}</p>
      {says ? <p className="muted price-note" style={{ height: H }}>{children}</p> : <span className="sk price-sk" style={{ height: H }} aria-hidden="true" />}
    </div>
  );
}

export function PriceChart({ pts, mark }: { pts: PricePoint[]; mark: PriceMark | null }) {
  const [table, setTable] = useState(false);
  const [hover, setHover] = useState<number | null>(null);
  const [boxRef, bw] = useChartWidth<HTMLDivElement>(W0);
  const { W, narrow, H } = frame(bw), M = { ...M0, r: narrow ? 12 : M0.r };
  // a buy before the first close shown has no place on the chart; its day is in the fact row above
  const mi = mark && mark.session >= pts[0].session ? pts.findIndex((p) => p.session >= mark.session) : -1;
  const vals = pts.flatMap((p) => (p.avg !== null ? [p.close, p.avg] : [p.close]));
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = (hi - lo) * 0.08 || hi * 0.01; lo -= pad; hi += pad;
  const x = (i: number) => M.l + (i / (pts.length - 1)) * (W - M.l - M.r);
  const y = (v: number) => M.t + (1 - (v - lo) / (hi - lo)) * (H - M.t - M.b);
  const first = mi >= 0 && mark ? `First bought ${dm(mark.session)} · average ${px(mark.price)}` : "";
  const line = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.close).toFixed(1)}`).join("");
  const avgPts = pts.map((p, i) => (p.avg === null ? null : `${x(i).toFixed(1)},${y(p.avg).toFixed(1)}`));
  const avg = avgPts.reduce((a, p, i) => (p === null ? a : `${a}${a && avgPts[i - 1] !== null && i > 0 ? "L" : "M"}${p}`), "");
  const last = pts[pts.length - 1], lastAvg = [...pts].reverse().find((p) => p.avg !== null)?.avg ?? null;
  let yl = y(last.close), ya = lastAvg !== null ? y(lastAvg) : 0;
  if (lastAvg !== null && Math.abs(yl - ya) < 14) { const mid = (yl + ya) / 2, s = yl < ya ? -1 : 1; yl = mid + s * 7; ya = mid - s * 7; }
  const h = hover !== null ? pts[hover] : null;
  const scrub = scrubHandlers((i) => setHover(i), (e) => pointAt(e.clientX, (e.currentTarget as Element).getBoundingClientRect(), W, M.l, M.r, pts.length));
  // the line above the chart: the day under the finger (or the mouse), else the last close; on a phone the end labels too
  const rest = narrow ? last : null, read = (p: PricePoint, at: boolean) => <>{at && <b className="chart-at">{dm(p.session)}</b>}<span><b>{px(p.close)}</b>{at ? "" : ` at the close on ${dm(last.session)}`}</span>
    {p.avg !== null ? <span>100-day avg {px(p.avg)}</span> : at ? null : <span>&nbsp;</span>}</>;
  return (
    <div className="pricechart" ref={boxRef}>
      <button type="button" className="linkish" onClick={() => setTable(!table)}>{table ? "Show chart" : "Show table"}</button>
      {/* the last close keeps its lines under a finger; the day lies over them (shorter words would let the chart jump up) */}
      {!table && <p className={`legend chart-legend price-readout num${h ? " reading" : ""}`} data-two={narrow || undefined} data-readout={h ? "" : undefined}>
        {rest ? read(rest, false) : <span>&nbsp;</span>}{h && <span className="chart-read">{read(h, true)}</span>}
      </p>}
      {table ? (
        <div style={{ maxHeight: 220, overflow: "auto" }}>
          <table className="list" tabIndex={0} aria-label="Price by session"><thead><tr><th>Date</th><th className="r">Close</th><th className="r">100-day average</th></tr></thead>
            <tbody>{[...pts].reverse().map((p) => <tr key={p.session}><td>{day(p.session)}</td><td className="r num">{px(p.close)}</td><td className="r num">{px(p.avg)}</td></tr>)}</tbody></table>
        </div>
      ) : (
        <svg viewBox={`0 0 ${W} ${H}`} role="img" {...scrub} aria-label={`Price ${px(last.close)} at the last close${lastAvg !== null ? `, 100-day average ${px(lastAvg)}` : ""}${first && `; f${first.slice(1).replace(" ·", ",")}`}`}>
          {[lo + pad, hi - pad].map((v) => <text key={v} x={M.l - 8} y={y(v) + 4} textAnchor="end" fill="var(--slate)" className="num axis">{px(v)}</text>)}
          {avg && <path d={avg} fill="none" stroke="var(--control)" strokeWidth="1" />}
          <path d={line} fill="none" stroke="var(--ink)" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
          {!narrow && <text x={W - M.r + 8} y={yl + 4} fontWeight="600" fill="var(--ink)" className="num axis">{px(last.close)} on {dm(last.session)}</text>}
          {!narrow && lastAvg !== null && <text x={W - M.r + 8} y={ya + 4} fill="var(--slate)" className="num axis">100-day avg {px(lastAvg)}</text>}
          {first && (
            <g data-mark="bought">
              <circle cx={x(mi)} cy={y(pts[mi].close)} r="4" fill="var(--ink)" stroke="var(--surface)" strokeWidth="2" />
              <text className="axis" x={Math.max(4, Math.min(x(mi) + 8, W - M.r - first.length * 7))} y={Math.max(y(pts[mi].close) - 8, 12)} fill="var(--ink)">{first}</text>
            </g>
          )}
          <text className="axis" x={M.l} y={H - 4} fill="var(--slate)">{dm(pts[0].session)}</text>
          <text className="axis" x={W - M.r} y={H - 4} fill="var(--slate)" textAnchor="end">{dm(last.session)}</text>
          {h && hover !== null && <g aria-hidden="true">
            <line x1={x(hover)} x2={x(hover)} y1={M.t} y2={H - M.b} stroke="var(--stale)" strokeWidth="1" strokeDasharray="3 3" />
            <circle cx={x(hover)} cy={y(h.close)} r="4" fill="var(--ink)" stroke="var(--surface)" strokeWidth="2" />
          </g>}
        </svg>
      )}
    </div>
  );
}
