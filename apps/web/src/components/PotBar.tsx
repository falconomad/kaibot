// Colour v6 (COLOURS.md 5, "Pot bar", #1947): the pot as one 52 px bar, each stock in its sector's hue with a dark
// ticker, cash grey; a legend chip per sector with its share. A tap on a segment or a chip shows only that sector (the
// list below follows); the others fall back to their tint with the tone's text. The words stay: every segment and chip
// names its stock or sector and its share. Loaded with Portfolio (hues.css is not in the first load).
import { sectorName } from "../lib/sectors";
import { HueIcon, type IconName } from "./HueIcon";
import "./hues.css";
import "./potbar.css";

export interface PotBarStock { symbol: string; value: number; sector: string | null }

const ICONS: Record<string, IconName> = { XLK: "chip", XLC: "antenna", XLY: "bag", XLP: "cart", XLV: "heart", XLF: "bank", XLI: "factory", XLE: "flame", XLU: "plug", XLRE: "building", XLB: "cube" };
const pct = (v: number, pot: number) => (pot > 0 ? (v / pot) * 100 : 0);
/** A sector this app has a hue and an icon for; anything else (no code, an unknown one) is "Other", in grey. */
const known = (s: string | null) => (s && Object.prototype.hasOwnProperty.call(ICONS, s) ? s : "other");

export function PotBar({ stocks, cash, pot, only, onOnly }: { stocks: PotBarStock[]; cash: number | null; pot: number;
  only: string | null; onOnly: (sector: string | null) => void }) {
  if (!(pot > 0) || !stocks.length) return null;
  const bySector = new Map<string, number>();
  for (const s of stocks) bySector.set(known(s.sector), (bySector.get(known(s.sector)) ?? 0) + s.value);
  const legend = [...bySector.entries()].sort((a, b) => b[1] - a[1]);
  const pick = (k: string) => onOnly(only === k ? null : k);
  const dim = (k: string) => (only !== null && only !== k ? " dim" : "");
  return (
    <div className="potbar">
      <div className="potbar-bar">
        {stocks.map((s) => { const k = known(s.sector), p = pct(s.value, pot); return (
          <button key={s.symbol} type="button" className={`potbar-seg hue-${k}${dim(k)}`} style={{ flexGrow: p }}
            aria-label={`${s.symbol}, ${p.toFixed(0)}% of the pot, show ${k === "other" ? "the other stocks" : sectorName(k)}`}
            aria-pressed={only === k} onClick={() => pick(k)}>{p >= 6 ? s.symbol : ""}</button>); })}
        {cash !== null && cash > 0 && <button type="button" className={`potbar-seg potbar-cash${dim("cash")}`} style={{ flexGrow: pct(cash, pot) }}
          aria-label={`Cash, ${pct(cash, pot).toFixed(0)}% of the pot, show cash`} aria-pressed={only === "cash"} onClick={() => pick("cash")}>
          {pct(cash, pot) >= 8 ? "Cash" : ""}</button>}
      </div>
      <div className="potbar-legend" role="group" aria-label="Show one sector">
        {legend.map(([k, v]) => <button key={k} type="button" className={`potbar-chip hue-${k}`} aria-pressed={only === k} onClick={() => pick(k)}>
          <HueIcon name={ICONS[k] ?? "layers"} />{k === "other" ? "Other" : sectorName(k)} <span className="num">{pct(v, pot).toFixed(0)}%</span></button>)}
        {cash !== null && cash > 0 && <button type="button" className="potbar-chip potbar-cash" aria-pressed={only === "cash"} onClick={() => pick("cash")}>
          <HueIcon name="bank" />Cash <span className="num">{pct(cash, pot).toFixed(0)}%</span></button>}
      </div>
    </div>
  );
}

/** Whether a row shows under the filter (null: every row). */
export const inFilter = (only: string | null, sector: string | null) => only === null || known(sector) === only;
