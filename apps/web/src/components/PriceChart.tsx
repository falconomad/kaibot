// #1331 (charts_v1 section 4): one stock's price in its sheet. One axis (dollars); the price in --ink 2 px (blue is the
// pot), the 100-day average the rule sells below in --control 1 px solid (dotted belongs to the benchmark), the buy (or
// the sale) as a point with its label. Nothing filled between the lines. Draws once, not with reduced motion
// (lib/motion). A table stands behind it. Data: kb_price_history (#1354), not in the database yet: the sheet says so.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../lib/api";
import { day, px } from "../lib/fmt";
import { STALE } from "../lib/poll";
import { parsePrices, type PricePoint } from "../lib/pricehistory";
import "./bars.css";

const W = 760, H = 160, M = { t: 14, r: 150, b: 22, l: 56 };
const dm = (s: string) => new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone: "UTC" }).format(new Date(s + "T00:00:00Z"));

export function PriceChartBlock({ symbol, mark }: { symbol: string; mark?: { session: string; label: "Bought" | "Sold"; price: number } | null }) {
  const q = useQuery({ queryKey: ["price-history", symbol], queryFn: () => api.priceHistory(symbol, 90), staleTime: STALE.daily, retry: false });
  if (q.isPending) return <span className="sk price-sk" style={{ height: 160 }} role="status" aria-label="Loading the price history" />;
  if (q.isError) return <p className="muted price-note">Price history not loaded. <button type="button" className="linkish" onClick={() => q.refetch()}>Try again</button></p>;
  const pts = parsePrices(q.data);
  if (q.data === null) return <p className="muted price-note">Price history: not available yet.</p>;
  if (pts.length < 2) return <p className="muted price-note">Price history: not enough closes yet.</p>;
  return <PriceChart pts={pts} mark={mark ?? null} />;
}

export function PriceChart({ pts, mark }: { pts: PricePoint[]; mark: { session: string; label: "Bought" | "Sold"; price: number } | null }) {
  const [table, setTable] = useState(false);
  const vals = pts.flatMap((p) => (p.avg !== null ? [p.close, p.avg] : [p.close])).concat(mark ? [mark.price] : []);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = (hi - lo) * 0.08 || hi * 0.01; lo -= pad; hi += pad;
  const x = (i: number) => M.l + (i / (pts.length - 1)) * (W - M.l - M.r);
  const y = (v: number) => M.t + (1 - (v - lo) / (hi - lo)) * (H - M.t - M.b);
  const line = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.close).toFixed(1)}`).join("");
  const avgPts = pts.map((p, i) => (p.avg === null ? null : `${x(i).toFixed(1)},${y(p.avg).toFixed(1)}`));
  const avg = avgPts.reduce((a, p, i) => (p === null ? a : `${a}${a && avgPts[i - 1] !== null && i > 0 ? "L" : "M"}${p}`), "");
  const last = pts[pts.length - 1], lastAvg = [...pts].reverse().find((p) => p.avg !== null)?.avg ?? null;
  const mi = mark ? pts.findIndex((p) => p.session >= mark.session) : -1;
  let yl = y(last.close), ya = lastAvg !== null ? y(lastAvg) : 0;
  if (lastAvg !== null && Math.abs(yl - ya) < 14) { const mid = (yl + ya) / 2, s = yl < ya ? -1 : 1; yl = mid + s * 7; ya = mid - s * 7; }
  return (
    <div className="pricechart">
      <button type="button" className="linkish" onClick={() => setTable(!table)}>{table ? "Show chart" : "Show table"}</button>
      {table ? (
        <div style={{ maxHeight: 220, overflow: "auto" }}>
          <table className="list" tabIndex={0} aria-label="Price by session"><thead><tr><th>Date</th><th className="r">Close</th><th className="r">100-day average</th></tr></thead>
            <tbody>{[...pts].reverse().map((p) => <tr key={p.session}><td>{day(p.session)}</td><td className="r num">{px(p.close)}</td><td className="r num">{px(p.avg)}</td></tr>)}</tbody></table>
        </div>
      ) : (
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`Price ${px(last.close)} at the last close${lastAvg !== null ? `, 100-day average ${px(lastAvg)}` : ""}${mi >= 0 && mark ? `; ${mark.label.toLowerCase()} ${dm(pts[mi].session)} at ${px(mark.price)}` : ""}`}>
          {[lo + pad, hi - pad].map((v) => <text key={v} x={M.l - 8} y={y(v) + 4} textAnchor="end" fontSize="12" fill="var(--slate)" className="num">{px(v)}</text>)}
          {avg && <path d={avg} fill="none" stroke="var(--control)" strokeWidth="1" />}
          <path d={line} fill="none" stroke="var(--ink)" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
          <text x={W - M.r + 8} y={yl + 4} fontSize="12" fontWeight="600" fill="var(--ink)" className="num">{px(last.close)} now</text>
          {lastAvg !== null && <text x={W - M.r + 8} y={ya + 4} fontSize="12" fill="var(--slate)" className="num">100-day avg {px(lastAvg)}</text>}
          {mi >= 0 && mark && (
            <g data-mark={mark.label}>
              <circle cx={x(mi)} cy={y(mark.price)} r="4" fill="var(--ink)" stroke="var(--surface)" strokeWidth="2" />
              <text x={Math.min(x(mi) + 8, W - M.r - 4)} y={Math.max(y(mark.price) - 8, 12)} fontSize="12" fill="var(--ink)" textAnchor={x(mi) > W - M.r - 160 ? "end" : "start"}>{mark.label} {dm(pts[mi].session)} · {px(mark.price)}</text>
            </g>
          )}
          <text x={M.l} y={H - 4} fontSize="12" fill="var(--slate)">{dm(pts[0].session)}</text>
          <text x={W - M.r} y={H - 4} fontSize="12" fill="var(--slate)" textAnchor="end">{dm(last.session)}</text>
        </svg>
      )}
    </div>
  );
}
