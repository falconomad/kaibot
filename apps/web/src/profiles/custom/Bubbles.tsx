// Step 1's sector bubbles (INTERACTIONS.md, Custom wizard): the eleven S&P 500 sectors as circles sized by their count,
// at fixed places (the prototype's pack(), computed once; no physics ships). A tap puts a sector in or out; all eleven
// is the whole S&P 500. Each bubble is a button with aria-pressed and "Energy, 18 stocks"; its fill springs in
// (transform only), and reduced motion swaps it at once. Hue and icon per sector (COLOURS.md 4, hue-<code>).
import { Icon, SECTOR_ICON } from "./icons";
import { sectorCount, sectorName, stocksWord } from "./universe";

/** x, y, d in the prototype's 358 x 292 box; l the short label. */
export const BUBBLES: { k: string; x: number; y: number; d: number; l: string }[] = [
  { k: "XLK", x: 0, y: 83.9, d: 110.7, l: "Technology" }, { k: "XLC", x: 108.3, y: 140.4, d: 58, l: "Comms" },
  { k: "XLY", x: 164.2, y: 9.2, d: 88, l: "Discretionary" }, { k: "XLP", x: 28.9, y: 197, d: 73, l: "Staples" },
  { k: "XLV", x: 63.8, y: 0, d: 97.6, l: "Health care" }, { k: "XLF", x: 248.1, y: 35.5, d: 110, l: "Financials" },
  { k: "XLI", x: 235.9, y: 148.1, d: 115, l: "Industrials" }, { k: "XLE", x: 132.2, y: 84.1, d: 58.2, l: "Energy" },
  { k: "XLU", x: 163.9, y: 160.9, d: 69.6, l: "Utilities" }, { k: "XLRE", x: 104.7, y: 201.4, d: 68.4, l: "Real estate" },
  { k: "XLB", x: 191.1, y: 98.7, d: 63.5, l: "Materials" },
];
const W = 358, H = 292;
const pct = (n: number, of: number) => `${((n / of) * 100).toFixed(3)}%`;

export function SectorBubbles({ picked, exclude, onTap, disabled }: { picked: string[]; exclude: string[]; onTap: (code: string) => void; disabled?: boolean }) {
  return (
    <div role="group" aria-label="Sectors" className="cp-bubbles">
      {BUBBLES.map((b) => {
        const on = picked.includes(b.k), n = sectorCount(b.k, exclude);
        return (
          <button key={b.k} type="button" className={`cp-bub hue-${b.k}${on ? " on" : ""}${b.d > 84 ? " big" : ""}`} aria-pressed={on} disabled={disabled}
            aria-label={`${sectorName(b.k)}, ${stocksWord(n)}`} onClick={() => onTap(b.k)}
            style={{ left: pct(b.x, W), top: pct(b.y, H), width: pct(b.d, W) }}>
            <span className="cp-bub-fill" aria-hidden="true" />
            <span className="cp-bub-t" aria-hidden="true"><Icon d={SECTOR_ICON[b.k]} size={18} /><span>{b.l}</span><b className="num">{n}</b></span>
          </button>
        );
      })}
    </div>
  );
}
