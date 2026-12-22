// #1943 (M38, INTERACTIONS.md): a group's company tiles, stacked: the app's own StockBadge logos, each tile covering the
// one before by 4 px, so a tile without a logo still shows its whole ticker; the rest as "+N". `open` fans them all out in
// rows. Decoration only (aria-hidden): the card's name carries the count and the tickers for screen readers.
import { StockBadge } from "./StockBadge";
import "./tilestack.css";

/** `full`: the most tiles drawn when all fit; past that, `show` tiles and "+N". */
export function TileStack({ symbols, full = 5, show = 4, open = false, className = "" }: { symbols: string[]; full?: number; show?: number; open?: boolean; className?: string }) {
  const drawn = open || symbols.length <= full ? symbols : symbols.slice(0, show);
  const more = symbols.length - drawn.length;
  return (
    <span className={`tstack${open ? " open" : ""}${className ? ` ${className}` : ""}`} aria-hidden="true">
      {drawn.map((s, i) => (
        <span key={s} className="tstack-i" style={open ? { animationDelay: `${Math.min(i * 18, 160)}ms` } : undefined}><StockBadge symbol={s} size={36} whole /></span>
      ))}
      {more > 0 && <b className="num">+{more}</b>}
    </span>
  );
}
