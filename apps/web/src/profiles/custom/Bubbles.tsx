// Step 1's sector bubbles (INTERACTIONS.md, Custom wizard): the eleven S&P 500 sectors as circles sized by their count,
// at fixed places (the prototype's pack(), computed once; no physics ships). A tap puts a sector in or out; all eleven
// is the whole S&P 500. Each bubble is a button with aria-pressed and "Energy, 18 stocks"; its fill springs in
// (transform only), and reduced motion swaps it at once. Hue and icon per sector (COLOURS.md 4, hue-<code>).
import { Icon, SECTOR_ICON } from "./icons";
import { BUBBLES, BUBBLE_BOX } from "./pics";
import { sectorCount, sectorName, stocksWord } from "./universe";

const { w: W, h: H } = BUBBLE_BOX;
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
