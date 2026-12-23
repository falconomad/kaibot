// The builder's pictures: what a setting does, drawn from the setting itself over a made-up price. Each says in words what it
// shows (its label or the sentence beside it), and that the prices are made up.
import type { ReactNode } from "react";
import type { Settings } from "../custom/contract";

const n = (v: unknown) => (typeof v === "number" ? v : null);
const path = (xs: number[], x: (i: number) => number, y: (v: number) => number) => "M" + xs.map((v, i) => `${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(" L");
const usd = (v: number) => `$${Math.round(v * 100) / 100}`;

interface Line { v: number; text: string; tone: "loss" | "gain" | "warn"; above?: boolean }
function Price({ prices, sold, lines, trail, label }: { prices: number[]; sold: number; lines: Line[]; trail?: number[]; label: string }) {
  const W = 640, H = 220, all = [...prices, ...lines.map((l) => l.v), ...(trail ?? []), 100], lo = Math.min(...all) - 4, hi = Math.max(...all) + 4;
  const y = (v: number) => 12 + ((hi - v) * (H - 30)) / (hi - lo), x = (i: number) => 8 + (i * (W - 16)) / (prices.length - 1);
  return (
    <svg className="bld-pic" role="img" aria-label={label} viewBox={`0 0 ${W} ${H}`} width="100%">
      <path className="paid" d={`M0 ${y(100).toFixed(1)} H${W}`} /><text className="quiet" x={W - 8} y={y(100)} dy="1.2em" textAnchor="end">bought at $100</text>
      {lines.map((l) => <g key={l.text} className={l.tone}><path className="dash" d={`M0 ${y(l.v).toFixed(1)} H${W}`} /><text x={l.tone === "loss" ? W * 0.45 : 8} y={y(l.v)} dy={l.above || y(l.v) > H - 40 ? "-.45em" : "1.2em"} textAnchor={l.tone === "loss" ? "middle" : undefined}>{l.text}</text></g>)}
      {trail && <g className="warn"><path className="step" d={path(trail, x, y)} /></g>}
      <path className="line" d={path(sold >= 0 ? prices.slice(0, sold + 1) : prices, x, y)} />
      {sold >= 0 && <path className="after" d={path(prices, x, y)} />}
      {sold >= 0 && <circle className="dot" cx={x(sold)} cy={y(prices[sold])} r="7" />}
    </svg>
  );
}

const RISE_FALL = [100, 102, 101, 104, 107, 106, 110, 114, 112, 117, 121, 119, 124, 128, 125, 121, 116, 112, 108, 103, 97, 92, 88, 84];
/** Where the owner's stops sell in a made-up rise and fall. A stop looks at each closing price, as the engine does. */
export function stopStory(eff: Settings): { say: string; sold: number; stop: number | null; trail: number[] | null } {
  const swing = 2; // a normal day's move of the made-up stock, in %
  const stop = n(eff.stop_loss_pct) !== null ? 100 - n(eff.stop_loss_pct)! : n(eff.stop_swings) !== null ? 100 - n(eff.stop_swings)! * swing : null;
  const tr = n(eff.trailing_stop_pct), be = n(eff.break_even_pct);
  let top = 100, sold = -1, why = "";
  const trail: number[] = [];
  RISE_FALL.forEach((p, i) => {
    top = Math.max(top, p);
    if (tr !== null) trail.push(top * (1 - tr / 100));
    if (sold >= 0 || i === 0) return;
    const hit = stop !== null && p <= stop ? "The stop loss" : tr !== null && p <= top * (1 - tr / 100) ? "The trailing stop" : be !== null && top >= 100 + be && p <= 100 ? "No loss after a gain" : "";
    if (hit) { sold = i; why = hit; }
  });
  return { sold, stop, trail: tr === null ? null : trail, say: sold >= 0 ? `Bought at $100. ${why} sells it at about ${usd(RISE_FALL[sold])}.` : stop === null && tr === null && be === null ? "Nothing sells it on the way down but the rule's ranking." : "In this made-up fall no stop is touched." };
}
export function StopPic({ eff }: { eff: Settings }) {
  const s = stopStory(eff);
  return <><Price prices={RISE_FALL} sold={s.sold} trail={s.trail ?? undefined} label={`Made-up prices. ${s.say}`} lines={s.stop === null ? [] : [{ v: s.stop, text: `stop loss ${usd(s.stop)}`, tone: "loss" }]} />
    <div className="bld-key">{s.trail && <span><i className="warn" />trailing stop</span>}<p role="status">{s.say}</p></div></>;
}

const RISE = [100, 99, 102, 104, 103, 107, 110, 108, 113, 116, 114, 119, 122, 121, 125, 127, 124, 128, 131, 129, 133];
export function ProfitPic({ eff }: { eff: Settings }) {
  const g = n(eff.take_profit_pct), part = eff.profit_sell_part === "half" ? "Half of it" : eff.profit_sell_part === "third" ? "A third of it" : "It";
  // the made-up rise reaches the owner's own figure: it is stretched, so the line is always on the picture
  const k = g === null ? 1 : g / 25, prices = RISE.map((p) => 100 + (p - 100) * k), sold = g === null ? -1 : prices.findIndex((p) => p >= 100 + g - 1e-9);
  const say = g === null ? "No take profit: a stock runs on until the rule no longer likes it." : `Bought at $100. ${part} is sold at about ${usd(100 + g)}${part === "It" ? "." : ", the rest runs on."}`;
  return <><Price prices={prices} sold={sold} label={`Made-up prices. ${say}`} lines={g === null ? [] : [{ v: 100 + g, text: `take profit ${usd(100 + g)}`, tone: "gain", above: true }]} />
    <div className="bld-key"><p role="status">{say}</p></div></>;
}

const SPY = [60, 64, 62, 68, 72, 70, 76, 80, 78, 84, 82, 74, 66, 60, 64, 56, 52, 58, 62, 68, 72, 78, 82, 88, 92, 90, 96], AVG = [56, 58, 60, 62, 64, 66, 68, 70, 72, 73, 74, 74, 74, 73, 72, 71, 70, 69, 68, 68, 68, 69, 70, 71, 73, 75, 77];
export function MarketPic({ on, does }: { on: boolean; does: string }) {
  const W = 640, H = 150, y = (v: number) => 6 + ((100 - v) * (H - 38)) / 52, x = (i: number) => 4 + (i * (W - 8)) / (SPY.length - 1);
  return (
    <>
      <svg className="bld-pic" role="img" aria-label="Made-up line: the market falls below its average for a while" viewBox={`0 0 ${W} ${H}`} width="100%">
        {on && <g className="warn"><path className="bar" d={`M${x(11).toFixed(1)} ${H - 22} H${x(19).toFixed(1)}`} /><text x={(x(11) + x(19)) / 2} y={H - 3} textAnchor="middle">weak</text></g>}
        <path className="avg" d={path(AVG, x, y)} /><path className="line mk" d={path(SPY, x, y)} />
      </svg>
      <div className="bld-key"><span><i className="mk" />S&amp;P 500 fund</span><span><i className="avg" />its average</span><p role="status">{does}</p></div>
    </>
  );
}

/** Every stock from best to worst: where it buys, where it still keeps. */
export function Band({ eff, of }: { eff: Settings; of: number }) {
  const enter = n(eff.enter_top_pct) ?? 20, exit = Math.max(enter, n(eff.exit_top_pct) ?? 20);
  return (
    <>
      <div className="cp-band" aria-hidden="true"><i className="keep" style={{ transform: `scaleX(${exit / 100})` }} /><i className="buy" style={{ transform: `scaleX(${enter / 100})` }} /></div>
      <div className="cp-legend" aria-hidden="true"><span><i className="buy" /> buys from here</span><span><i className="keep" /> still keeps here</span></div>
      <p className="muted bld-cap" role="status">About {Math.round((of * enter) / 100)} of {of} are good enough to buy.</p>
    </>
  );
}

export interface BarRow { name: string; value: string; share: number; tone: string }
export const Bars = ({ rows, foot }: { rows: BarRow[]; foot?: ReactNode }) => (
  <><dl className="bld-bars">{rows.map((r) => <div key={r.name}><dt>{r.name}</dt><dd className="bar" aria-hidden="true"><i className={r.tone} style={{ transform: `scaleX(${Math.min(1, Math.max(0, r.share / 100))})` }} /></dd><dd className="num">{r.value}</dd></div>)}</dl>{foot}</>
);
/** The pot at most: in stocks, one sector, one stock, cash. Cash aside carries the 3% reserve for costs. */
export function potRows(eff: Settings): BarRow[] {
  const cash = n(eff.min_cash_pct) === null ? 3 : n(eff.min_cash_pct)! + 3, inv = Math.min(n(eff.max_exposure_pct) ?? 60, 100 - cash);
  const cap = (v: unknown) => Math.min(n(v) ?? inv, inv), w = (v: number) => `${Math.round(v * 10) / 10}%`;
  return [{ name: "In stocks", value: w(inv), share: inv, tone: "a" }, { name: "One sector", value: w(cap(eff.max_sector_pct)), share: cap(eff.max_sector_pct), tone: "b" },
    { name: "One stock", value: w(cap(eff.max_name_pct)), share: cap(eff.max_name_pct), tone: "c" }, { name: "Cash aside", value: w(cash), share: cash, tone: "d" }];
}

const wave = (a: number, b: number, s: number) => Array.from({ length: 48 }, (_, i) => 30 + i * a + 8 * Math.sin(i * 0.55 + s) + b * Math.sin(i * 1.7 + s) - 16 * Math.exp(-(((i - 27) / 4) ** 2)));
export function CurvePic() {
  const W = 640, H = 170, y = (v: number) => H - 10 - ((v - 20) * (H - 20)) / 110, x = (i: number) => 4 + (i * (W - 8)) / 47;
  return (
    <>
      <svg className="bld-pic" role="img" aria-label="Made-up example of a test: the rule beside the S&P 500 fund" viewBox={`0 0 ${W} ${H}`} width="100%"><path className="avg solid" d={path(wave(1.35, 2.5, 2), x, y)} /><path className="line" d={path(wave(1.75, 2, 0), x, y)} /></svg>
      <div className="bld-key"><span><i className="sea" />your rule</span><span><i className="avg" />S&amp;P 500 fund</span></div>
    </>
  );
}
