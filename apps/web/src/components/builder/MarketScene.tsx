// #1943, step 5: what the market filter does, on a drawn sample market (marked "Sample": it is not the S&P 500's history and
// carries no figure). The slider walks along it; the sentence says what the rule does there.
import { useState, type CSSProperties } from "react";
import { MARKET, marketSay } from "../../lib/builderPics";
import { MARKET_KEY } from "../../lib/ruleWords";
import type { MarketFilter } from "../../lib/rules";

const { n: N, w: W, h: H, days: DAYS, below } = MARKET;

export function MarketScene({ filter }: { filter: MarketFilter }) {
  const [at, setAt] = useState(12);
  const i = Math.round((at / 100) * (N - 1)), out = filter === "index_trend";
  const { low, head, say } = marketSay(i, filter);
  return (
    <div className="rb-scene">
      <p className="rules-note" role="status"><b className={low ? "rb-low" : undefined}>{head}</b> {say}</p>
      <div className="rb-scenebox" style={{ "--at": i / (N - 1) } as CSSProperties} aria-hidden="true">
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" fill="none">
          <rect className={`rb-bad${out ? " on" : ""}`} x={MARKET.bad.x} y="0" width={MARKET.bad.w} height={H} />
          <polyline className="rb-avg" points={MARKET.avg} /><polyline className="rb-px" points={MARKET.price} />
        </svg>
        <span className="rb-now"><i /></span>
      </div>
      <div className="rb-buys" aria-hidden="true">{DAYS.map((d) => <i key={d} className={out && below(d) ? "no" : undefined} />)}</div>
      <input type="range" min={0} max={100} value={at} aria-label="Move through the sample market" aria-valuetext={`${head} ${say}`} onChange={(e) => setAt(Number(e.target.value))} />
      <p className="rb-key"><span><i className="px" />S&amp;P 500</span><span><i className="av" />200-day average</span><span className="tag">Sample</span></p>
      <p className="muted rules-note">{MARKET_KEY}</p>
    </div>
  );
}
