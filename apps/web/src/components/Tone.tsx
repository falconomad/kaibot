// Colour v6 (#1947): the small pieces Portfolio, the trade page, Activity and Results share (styles in tones.css).
import type { ReactNode } from "react";
import { StockBadge } from "./StockBadge";
import "./tones.css";

export type Tone = "blue" | "cyan" | "violet" | "green" | "red" | "amber" | "spy" | "grey";
export const TONE_ICON = {
  warn: "M12 4 L21 20 H3 Z M12 10 V14.5 M12 17.2 H12.01", stocks: "M12 4 L20 8.5 L12 13 L4 8.5 Z M4 12.5 L12 17 L20 12.5 M4 16.5 L12 21 L20 16.5",
  buy: "M12 4 V16 M7 11.5 L12 16.5 L17 11.5 M5 20.5 H19", gauge: "M4.5 18 A9 9 0 1 1 19.5 18 M12 14 L16 9.5", shield: "M12 3 L20 6 V12 C20 16.5 16.5 20 12 21 C7.5 20 4 16.5 4 12 V6 Z",
  rule: "M4 7 H14 M18 7 H20 M4 17 H8 M12 17 H20 M16 5 A2 2 0 1 0 16 9 A2 2 0 1 0 16 5 M10 15 A2 2 0 1 0 10 19 A2 2 0 1 0 10 15", eye: "M2.5 12 C6 6 18 6 21.5 12 C18 18 6 18 2.5 12 Z M12 9 A3 3 0 1 0 12 15 A3 3 0 1 0 12 9",
  doc: "M6 3 H14 L19 8 V21 H6 Z M14 3 V8 H19 M9.5 13 H15 M9.5 17 H15", news: "M4 5 H17 V19 H6 A2 2 0 0 1 4 17 Z M17 9 H20 V17 A2 2 0 0 1 18 19 M7.5 9 H13.5 M7.5 13 H13.5", clock: "M12 3 A9 9 0 1 0 12 21 A9 9 0 1 0 12 3 M12 7 V12 L15.5 14",
  profile: "M12 3 V6 M5 9 H19 V19 H5 Z M9 13 V14.5 M15 13 V14.5 M2.5 13 V15 M21.5 13 V15", download: "M12 4 V15 M7 10.5 L12 15.5 L17 10.5 M4 20 H20",
} as const;

export function TChip({ d, tone }: { d: string; tone?: Tone }) {
  return <span className={tone ? `tchip t-${tone}` : "tchip"} aria-hidden="true"><svg width="15" height="15" viewBox="0 0 24 24"><path d={d} /></svg></span>;
}

/** One fact of a filled card: its icon, its name, its value. */
export function Fact({ icon, tone, k, children, title }: { icon: keyof typeof TONE_ICON; tone?: Tone; k: string; children: ReactNode; title?: string }) {
  return <div className="fact"><TChip d={TONE_ICON[icon]} tone={tone} /><span className="fact-k">{k}</span><span className="fact-v num" title={title}>{children}</span></div>;
}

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

export const resultTone = (v: number | null | undefined): Tone => (!v ? "blue" : v > 0 ? "green" : "red");
