// The Custom wizard's pictures as geometry and sentences, for both apps (Pictures.tsx, Bubbles.tsx, the phone app's).

/** x, y, d in the prototype's 358 x 292 box; l the short label. */
export const BUBBLES: { k: string; x: number; y: number; d: number; l: string }[] = [
  { k: "XLK", x: 0, y: 83.9, d: 110.7, l: "Technology" }, { k: "XLC", x: 108.3, y: 140.4, d: 58, l: "Comms" },
  { k: "XLY", x: 164.2, y: 9.2, d: 88, l: "Discretionary" }, { k: "XLP", x: 28.9, y: 197, d: 73, l: "Staples" },
  { k: "XLV", x: 63.8, y: 0, d: 97.6, l: "Health care" }, { k: "XLF", x: 248.1, y: 35.5, d: 110, l: "Financials" },
  { k: "XLI", x: 235.9, y: 148.1, d: 115, l: "Industrials" }, { k: "XLE", x: 132.2, y: 84.1, d: 58.2, l: "Energy" },
  { k: "XLU", x: 163.9, y: 160.9, d: 69.6, l: "Utilities" }, { k: "XLRE", x: 104.7, y: 201.4, d: 68.4, l: "Real estate" },
  { k: "XLB", x: 191.1, y: 98.7, d: 63.5, l: "Materials" },
];
export const BUBBLE_BOX = { w: 358, h: 292 } as const;
