// The pictures above the wizard's controls (INTERACTIONS.md, Custom wizard steps 2-5). Each is decorative
// (aria-hidden) and has a sentence with role="status" that says the same in words; everything moves by transform or
// opacity only and stops under reduced motion (custom.css). Made-up figures carry the "Sample" mark.
import { StockBadge } from "../../components/StockBadge";
import type { Settings } from "./contract";
import { Icon, ICON } from "./icons";

const Sample = () => <span className="cp-smp">Sample</span>;
const pctOf = (v: unknown) => (typeof v === "number" ? v : null);

/** Step 2: every stock, best to worst; the buy zone and the keep zone. */
export function RankBand({ eff, n }: { eff: Settings; n: number }) {
  const enter = pctOf(eff.enter_top_pct) ?? 20, exit = Math.max(enter, pctOf(eff.exit_top_pct) ?? 20);
  const buy = Math.round((n * enter) / 100), keep = Math.round((n * exit) / 100);
  return (
    <div className="cp-pic">
      <b>Every stock, best to worst</b>
      <div className="cp-band" aria-hidden="true">
        <i className="keep" style={{ transform: `scaleX(${exit / 100})` }} />
        <i className="buy" style={{ transform: `scaleX(${enter / 100})` }} />
      </div>
      <div className="cp-legend" aria-hidden="true"><span><i className="buy" /> buys from here</span><span><i className="keep" /> still keeps here</span></div>
      <p className="cp-say" role="status">About {buy} of {n} stocks are good enough to buy. One is kept while it is among the best {keep}.</p>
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

// A made-up fall of 34% over 41 days (the prototype's FALL).
const FALL = [0, 2, 1, 3, 1, 0, 2, 4, 3, 6, 5, 8, 7, 10, 12, 10, 13, 16, 14, 17, 20, 18, 21, 24, 22, 25, 28, 26, 29, 32, 30, 33, 34, 32, 33, 31, 33, 30, 31, 29, 30];
const FW = 326, FH = 120, Y = (p: number) => 16 + p * 1.72;
const FP = "M" + FALL.map((p, i) => `${((i / (FALL.length - 1)) * FW).toFixed(1)} ${Y(p).toFixed(1)}`).join(" L");
const POT = 10_000;
const usd = (n: number) => `$${Math.round(n).toLocaleString("en-US")}`;

/** Step 3: the run end over a made-up fall; off = no line. */
export function FallPic({ end }: { end: number | null }) {
  const ix = end == null ? -1 : FALL.findIndex((p) => p >= end);
  const hit = ix >= 0, x = hit ? (ix / (FALL.length - 1)) * FW : FW;
  const say = end == null ? "No run end: in this made-up fall nothing sells everything, and the pot is down 34% at the bottom."
    : hit ? `In this made-up fall of a ${usd(POT)} pot, everything is sold at about ${usd(POT * (1 - end / 100))} and the run ends.`
    : `This made-up fall stops at 34%, so a line at ${end}% is never touched.`;
  return (
    <div className="cp-pic">
      <div className="cp-pic-h"><b>The run end, in a made-up fall</b><Sample /></div>
      <div className="cp-fall" aria-hidden="true">
        <svg viewBox={`0 0 ${FW} ${FH}`} width="100%" preserveAspectRatio="none"><path className="base" d={`M0 16 H${FW}`} /><path className="line" d={FP} /></svg>
        <i className="cp-veil" style={{ transform: `translateX(${(x / FW) * 100}%)`, opacity: hit ? 0.82 : 0 }} />
        <span className="cp-endline" style={{ transform: `translateY(${end == null ? 0 : Math.min(Y(end), FH - 4)}px)`, opacity: end == null ? 0 : 1 }}>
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
        <path className="avg" d="M4 56 C80 50 170 34 322 36" />
        <path className="up" d="M4 48 L40 36 L76 40 L112 20 L150 14 L186 26 L214 37" />
        <path className="down" d="M214 37 L240 46 L270 42 L322 62" style={{ opacity: on ? 0 : 1 }} />
        <circle className="dot" cx="214" cy="37" r="8" style={{ opacity: on ? 1 : 0 }} />
      </svg>
    </div>
  );
}

/** Step 4: the pot as a bar: in stocks, one sector, one stock, cash aside (with the 3% reserve). */
export function PotBar({ eff, last }: { eff: Settings; last: string | null }) {
  const cash = eff.min_cash_pct == null ? 0 : (pctOf(eff.min_cash_pct) ?? 1) + 3;
  const inv = Math.min(pctOf(eff.max_exposure_pct) ?? 60, 100 - cash);
  const one = eff.max_name_pct == null ? inv : Math.min(pctOf(eff.max_name_pct) ?? 15, inv);
  const sect = eff.max_sector_pct == null ? inv : Math.min(pctOf(eff.max_sector_pct) ?? 40, inv);
  const rows: [string, number, string, string][] = [["One stock", one, "one", "max_name_pct"], ["One sector", sect, "sect", "max_sector_pct"],
    ["In stocks", inv, "inv", "max_exposure_pct"], ["Cash aside", cash, "cash", "min_cash_pct"]];
  return (
    <div className="cp-potbar">
      <div className="cp-pic-h"><b>Your pot, at most</b></div>
      <div className="cp-bar4" aria-hidden="true">
        <i className="inv" style={{ transform: `scaleX(${inv / 100})` }} /><i className="sect" style={{ transform: `scaleX(${sect / 100})` }} />
        <i className="one" style={{ transform: `scaleX(${one / 100})` }} /><i className="cash" style={{ transform: `scaleX(${cash / 100})` }} />
      </div>
      <dl className="cp-bar4-l">
        {rows.map(([l, p, c, k]) => <div key={k} className={last === k ? "last" : undefined}><dt><i className={c} aria-hidden="true" /> {l}</dt><dd className="num">{p}%</dd></div>)}
      </dl>
      {(pctOf(eff.max_exposure_pct) ?? 60) > inv && <p className="cp-say" role="status">Cash aside and the 3% reserve leave {inv}% for stocks.</p>}
    </div>
  );
}

const NET_PIC: [key: string, icon: string][] = [["net_failsafe_stops", ICON.stopsq], ["net_watchdog", ICON.auto], ["net_deadman", ICON.db], ["net_auto_halts", ICON.pause]];
const SAMPLE_STOCKS = ["NVDA", "COST", "LLY", "JPM"];

/** Step 5: the nets under four stocks; an off one falls away. Emergency stops are drawn as an outline: neither Custom
 *  rule was tested with stop orders, so nothing is placed for them (engine/failsafe.wants_stop). */
export function NetsPic({ eff }: { eff: Settings }) {
  const idle = "net_failsafe_stops";
  const gap = NET_PIC.some(([k]) => k !== idle && eff[k] === false);
  return (
    <div className="cp-netspic">
      <div className="cp-netspic-box" aria-hidden="true">
        <span className="cp-netspic-st">{SAMPLE_STOCKS.map((s) => <StockBadge key={s} symbol={s} size={44} />)}</span>
        {NET_PIC.map(([k, ic]) => (
          <span key={k} className={`cp-bignet${eff[k] === false || k === idle ? " off" : ""}`}>
            <svg className="ghost" viewBox="0 0 24 24"><path d={ICON.safety} /></svg>
            <span className="sh"><svg viewBox="0 0 24 24"><path d={ICON.safety} /></svg><Icon d={ic} size={22} /></span>
          </span>
        ))}
      </div>
      <p className={`cp-say${gap ? " warn" : ""}`} role="status"><b>{gap ? "A gap is open under your stocks." : "Three nets are at work under your stocks."}</b> Emergency stops wait for a rule with stop orders.</p>
    </div>
  );
}
