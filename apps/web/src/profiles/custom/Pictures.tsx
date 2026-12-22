// The pictures above the wizard's controls (INTERACTIONS.md, Custom wizard steps 2-5). Each is decorative
// (aria-hidden) and has a sentence with role="status" that says the same in words; everything moves by transform or
// opacity only and stops under reduced motion (custom.css). Made-up figures carry the "Sample" mark.
import { StockBadge } from "../../components/StockBadge";
import type { Settings } from "./contract";
import { Icon, ICON } from "./icons";
import { FALL_BOX, FALL_PATH, NET_PIC, SAMPLE_STOCKS, TREND, fallView, fallY, netsView, potBarView, rankView } from "./pics";

const Sample = () => <span className="cp-smp">Sample</span>;

/** Step 2: every stock, best to worst; the buy zone and the keep zone. */
export function RankBand({ eff, n }: { eff: Settings; n: number }) {
  const { enter, exit, say } = rankView(eff, n);
  return (
    <div className="cp-pic">
      <b>Every stock, best to worst</b>
      <div className="cp-band" aria-hidden="true">
        <i className="keep" style={{ transform: `scaleX(${exit / 100})` }} />
        <i className="buy" style={{ transform: `scaleX(${enter / 100})` }} />
      </div>
      <div className="cp-legend" aria-hidden="true"><span><i className="buy" /> buys from here</span><span><i className="keep" /> still keeps here</span></div>
      <p className="cp-say" role="status">{say}</p>
    </div>
  );
}

/** Step 2: how many stocks at most, as 50 dots. */
export function NameDots({ names }: { names: number }) {
  return (
    <div className="cp-dots" aria-hidden="true">
      {Array.from({ length: 50 }, (_, i) => <i key={i} className={i < names ? `on h${i % 5}` : undefined} />)}
    </div>
  );
}

/** Step 3: the run end over a made-up fall; off = no line. */
export function FallPic({ end }: { end: number | null }) {
  const { hit, at, say } = fallView(end), { w: FW, h: FH } = FALL_BOX;
  return (
    <div className="cp-pic">
      <div className="cp-pic-h"><b>The run end, in a made-up fall</b><Sample /></div>
      <div className="cp-fall" aria-hidden="true">
        <svg viewBox={`0 0 ${FW} ${FH}`} width="100%" preserveAspectRatio="none"><path className="base" d={`M0 16 H${FW}`} /><path className="line" d={FALL_PATH} /></svg>
        <i className="cp-veil" style={{ transform: `translateX(${at * 100}%)`, opacity: hit ? 0.82 : 0 }} />
        <span className="cp-endline" style={{ transform: `translateY(${end == null ? 0 : Math.min(fallY(end), FH - 4)}px)`, opacity: end == null ? 0 : 1 }}>
          <b>run end −{end ?? 0}%</b>
        </span>
      </div>
      <p className={`cp-say${end == null ? " warn" : ""}`} role="status">{say}</p>
    </div>
  );
}

/** Step 3: trend breaks, sold where the trend turns down; off = it rides the fall. */
export function TrendPic({ on }: { on: boolean }) {
  return (
    <div className="cp-trend" aria-hidden="true">
      <svg viewBox="0 0 326 70" width="100%">
        <path className="avg" d={TREND.avg} />
        <path className="up" d={TREND.up} />
        <path className="down" d={TREND.down} style={{ opacity: on ? 0 : 1 }} />
        <circle className="dot" cx={TREND.dot.x} cy={TREND.dot.y} r={TREND.dot.r} style={{ opacity: on ? 1 : 0 }} />
      </svg>
    </div>
  );
}

/** Step 4: the pot as a bar: in stocks, one sector, one stock, cash aside (with the 3% reserve). */
export function PotBar({ eff, last }: { eff: Settings; last: string | null }) {
  const { rows, say } = potBarView(eff);
  const x = (c: string) => `scaleX(${rows.find((r) => r.c === c)!.pct / 100})`;
  return (
    <div className="cp-potbar">
      <div className="cp-pic-h"><b>Your pot, at most</b></div>
      <div className="cp-bar4" aria-hidden="true">
        {["inv", "sect", "one", "cash"].map((c) => <i key={c} className={c} style={{ transform: x(c) }} />)}
      </div>
      <dl className="cp-bar4-l">
        {rows.map((r) => <div key={r.key} className={last === r.key ? "last" : undefined}><dt><i className={r.c} aria-hidden="true" /> {r.name}</dt><dd className="num">{r.pct}%</dd></div>)}
      </dl>
      {say && <p className="cp-say" role="status">{say}</p>}
    </div>
  );
}

/** Step 5: the nets under four stocks; an off one falls away. Emergency stops are drawn as an outline: neither Custom
 *  rule was tested with stop orders, so nothing is placed for them (engine/failsafe.wants_stop). */
export function NetsPic({ eff }: { eff: Settings }) {
  const { gap, off, say } = netsView(eff);
  return (
    <div className="cp-netspic">
      <div className="cp-netspic-box" aria-hidden="true">
        <span className="cp-netspic-st">{SAMPLE_STOCKS.map((s) => <StockBadge key={s} symbol={s} size={44} />)}</span>
        {NET_PIC.map(([k, ic]) => (
          <span key={k} className={`cp-bignet${off(k) ? " off" : ""}`}>
            <svg className="ghost" viewBox="0 0 24 24"><path d={ICON.safety} /></svg>
            <span className="sh"><svg viewBox="0 0 24 24"><path d={ICON.safety} /></svg><Icon d={ic} size={22} /></span>
          </span>
        ))}
      </div>
      <p className={`cp-say${gap ? " warn" : ""}`} role="status"><b>{say[0]}</b>{say[1]}</p>
    </div>
  );
}
