// Colour v6 (#1947): the small pieces Portfolio, the trade page, Activity and Results share (styles in tones.css).
import { StockBadge } from "./StockBadge";
import "./tones.css";

export { TONE_ICON } from "../lib/toneicons";

/** A stock's tile with its order's side on the corner, or an amber "!" for an alert about it (the row itself is plain). The row's words
 *  say it too; the mark is decoration. */
export function SideTile({ symbol, side, size }: { symbol: string; side: "buy" | "sell" | "alert" | null; size: number }) {
  if (!side) return <StockBadge symbol={symbol} size={size} />;
  return (
    <span className="sidetile"><StockBadge symbol={symbol} size={size} />
      <span className={`sidemark t-${side === "buy" ? "blue" : side === "alert" ? "amber" : "violet"}`} aria-hidden="true"><svg width="12" height="12" viewBox="0 0 24 24">
        <path d={side === "alert" ? "M12 5 V13 M12 18.5 H12.01" : side === "buy" ? "M12 5 V18 M6.5 12.5 L12 18 L17.5 12.5" : "M12 19 V6 M6.5 11.5 L12 6 L17.5 11.5"} /></svg></span></span>
  );
}
