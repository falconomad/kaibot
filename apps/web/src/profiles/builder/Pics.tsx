// The builder's pictures: what a setting does, drawn from the setting itself over a made-up price. Each says in words what it
// shows (its label or the sentence beside it), and that the prices are made up.
import type { ReactNode } from "react";
import type { Settings } from "../custom/contract";
import { CURVE, MARKET, PRICE_BOX, band, linePath, priceScale, profitStory, stopStory, type BarRow, type PriceStory } from "./pictures";

const { w: W, h: H } = PRICE_BOX;
function Price({ story }: { story: PriceStory }) {
  const { prices, sold, lines, trail } = story, { x, y } = priceScale(story);
  return (
    <svg className="bld-pic" role="img" aria-label={`Made-up prices. ${story.say}`} viewBox={`0 0 ${W} ${H}`} width="100%">
      <path className="paid" d={`M0 ${y(100).toFixed(1)} H${W}`} /><text className="quiet" x={W - 8} y={y(100)} dy="1.2em" textAnchor="end">bought at $100</text>
      {lines.map((l) => <g key={l.text} className={l.tone}><path className="dash" d={`M0 ${y(l.v).toFixed(1)} H${W}`} /><text x={l.tone === "loss" ? W * 0.45 : 8} y={y(l.v)} dy={l.above || y(l.v) > H - 40 ? "-.45em" : "1.2em"} textAnchor={l.tone === "loss" ? "middle" : undefined}>{l.text}</text></g>)}
      {trail && <g className="warn"><path className="step" d={linePath(trail, x, y)} /></g>}
      <path className="line" d={linePath(sold >= 0 ? prices.slice(0, sold + 1) : prices, x, y)} />
      {sold >= 0 && <path className="after" d={linePath(prices, x, y)} />}
      {sold >= 0 && <circle className="dot" cx={x(sold)} cy={y(prices[sold])} r="7" />}
    </svg>
  );
}

export function StopPic({ eff }: { eff: Settings }) {
  const s = stopStory(eff);
  return <><Price story={s} />
    <div className="bld-key">{s.trail && <span><i className="warn" />trailing stop</span>}<p role="status">{s.say}</p></div></>;
}

export function ProfitPic({ eff }: { eff: Settings }) {
  const s = profitStory(eff);
  return <><Price story={s} /><div className="bld-key"><p role="status">{s.say}</p></div></>;
}

export function MarketPic({ on, does }: { on: boolean; does: string }) {
  const { w, h, weak } = MARKET;
  return (
    <>
      <svg className="bld-pic" role="img" aria-label="Made-up line: the market falls below its average for a while" viewBox={`0 0 ${w} ${h}`} width="100%">
        {on && <g className="warn"><path className="bar" d={`M${weak.from.toFixed(1)} ${weak.y} H${weak.to.toFixed(1)}`} /><text x={(weak.from + weak.to) / 2} y={h - 3} textAnchor="middle">weak</text></g>}
        <path className="avg" d={MARKET.avg} /><path className="line mk" d={MARKET.spy} />
      </svg>
      <div className="bld-key"><span><i className="mk" />S&amp;P 500 fund</span><span><i className="avg" />its average</span><p role="status">{does}</p></div>
    </>
  );
}

/** Every stock from best to worst: where it buys, where it still keeps. */
export function Band({ eff, of }: { eff: Settings; of: number }) {
  const v = band(eff, of);
  return (
    <>
      <div className="cp-band" aria-hidden="true"><i className="keep" style={{ transform: `scaleX(${v.exit})` }} /><i className="buy" style={{ transform: `scaleX(${v.enter})` }} /></div>
      <div className="cp-legend" aria-hidden="true"><span><i className="buy" /> buys from here</span><span><i className="keep" /> still keeps here</span></div>
      <p className="muted bld-cap" role="status">{v.say}</p>
    </>
  );
}

export const Bars = ({ rows, foot }: { rows: BarRow[]; foot?: ReactNode }) => (
  <><dl className="bld-bars">{rows.map((r) => <div key={r.name}><dt>{r.name}</dt><dd className="bar" aria-hidden="true"><i className={r.tone} style={{ transform: `scaleX(${Math.min(1, Math.max(0, r.share / 100))})` }} /></dd><dd className="num">{r.value}</dd></div>)}</dl>{foot}</>
);
export function CurvePic() {
  return (
    <>
      <svg className="bld-pic" role="img" aria-label="Made-up example of a test: the rule beside the S&P 500 fund" viewBox={`0 0 ${CURVE.w} ${CURVE.h}`} width="100%"><path className="avg solid" d={CURVE.spy} /><path className="line" d={CURVE.rule} /></svg>
      <div className="bld-key"><span><i className="sea" />your rule</span><span><i className="avg" />S&amp;P 500 fund</span></div>
    </>
  );
}
