// #1943, step 5: what the market filter does, on a drawn sample market (marked "Sample": it is not the S&P 500's history and
// carries no figure). The slider walks along it; the sentence says what the rule does there.
import { useState, type CSSProperties } from "react";
import type { MarketFilter } from "../../lib/rules";
import { NAME } from "../../brand/brand";

const N = 66, W = 326, H = 110;
const price = Array.from({ length: N }, (_, i) => 92 - 46 * Math.sin((i / (N - 1)) * 3) * (i < 26 ? 1 : 0.9)
  + (i >= 26 && i < 48 ? 52 * Math.sin((Math.PI * (i - 26)) / 22) : 0) - (i / N) * 26 + 6 * Math.sin(i * 1.9) + 3 * Math.sin(i * 0.7));
const avg = price.map((_, i) => { const w = price.slice(Math.max(0, i - 17), i + 1); return w.reduce((a, b) => a + b, 0) / w.length + 9 - i * 0.05; });
const lo = Math.min(...price, ...avg), hi = Math.max(...price, ...avg);
const y = (v: number) => 10 + ((v - lo) / (hi - lo)) * (H - 20); // the drawing's y grows downward: a larger number is a lower price
const x = (i: number) => (i / (N - 1)) * W;
// one spell below the average, where the drawn price crosses it; elsewhere the price stays a little above, so the picture has
// one story
const from = price.findIndex((v, i) => i >= 26 && v > avg[i]);
const to = price.findIndex((v, i) => i > from && v < avg[i]) - 1;
const below = (i: number) => i >= from && i <= to;
const P = price.map((v, i) => (below(i) ? y(v) : Math.min(y(v), y(avg[i]) - 2)));
const line = (ys: number[]) => ys.map((v, i) => `${x(i).toFixed(1)},${v.toFixed(1)}`).join(" ");
const DAYS = Array.from({ length: 16 }, (_, k) => Math.round((k / 15) * (N - 1)));

export function MarketScene({ filter }: { filter: MarketFilter }) {
  const [at, setAt] = useState(12);
  const i = Math.round((at / 100) * (N - 1)), low = below(i), out = filter === "index_trend";
  const say = !low ? `${NAME} buys as usual.` : out ? `${NAME} buys nothing new and keeps what it holds.` : `No filter: ${NAME} keeps buying here.`;
  const head = low ? "Below its 200-day average." : "Above its 200-day average.";
  return (
    <div className="rb-scene">
      <p className="rules-note" role="status"><b className={low ? "rb-low" : undefined}>{head}</b> {say}</p>
      <div className="rb-scenebox" style={{ "--at": i / (N - 1) } as CSSProperties} aria-hidden="true">
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" fill="none">
          <rect className={`rb-bad${out ? " on" : ""}`} x={x(from)} y="0" width={x(to) - x(from)} height={H} />
          <polyline className="rb-avg" points={line(avg.map(y))} /><polyline className="rb-px" points={line(P)} />
        </svg>
        <span className="rb-now"><i /></span>
      </div>
      <div className="rb-buys" aria-hidden="true">{DAYS.map((d) => <i key={d} className={out && below(d) ? "no" : undefined} />)}</div>
      <input type="range" min={0} max={100} value={at} aria-label="Move through the sample market" aria-valuetext={`${head} ${say}`} onChange={(e) => setAt(Number(e.target.value))} />
      <p className="rb-key"><span><i className="px" />S&amp;P 500</span><span><i className="av" />200-day average</span><span className="tag">Sample</span></p>
      <p className="muted rules-note">Each dot is a decision day. Filled: it may buy. Hollow: no new buys.</p>
    </div>
  );
}
