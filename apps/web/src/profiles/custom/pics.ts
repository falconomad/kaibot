// The Custom wizard's pictures as geometry and sentences, for both apps (Pictures.tsx, Bubbles.tsx, the phone app's).
import type { Settings } from "./contract";
import { ICON } from "./iconpaths";

const pctOf = (v: unknown) => (typeof v === "number" ? v : null);

/** Step 2: how many of `n` ranked stocks may be bought and are still kept. */
export function rankView(eff: Settings, n: number) {
  const enter = pctOf(eff.enter_top_pct) ?? 20, exit = Math.max(enter, pctOf(eff.exit_top_pct) ?? 20);
  return { enter, exit, say: `About ${Math.round((n * enter) / 100)} of ${n} stocks are good enough to buy. One is kept while it is among the best ${Math.round((n * exit) / 100)}.` };
}

// A made-up fall of 34% over 41 days (the prototype's FALL).
const FALL = [0, 2, 1, 3, 1, 0, 2, 4, 3, 6, 5, 8, 7, 10, 12, 10, 13, 16, 14, 17, 20, 18, 21, 24, 22, 25, 28, 26, 29, 32, 30, 33, 34, 32, 33, 31, 33, 30, 31, 29, 30];
export const FALL_BOX = { w: 326, h: 120 } as const;
const { w: FW } = FALL_BOX;
export const fallY = (p: number) => 16 + p * 1.72;
export const FALL_PATH = "M" + FALL.map((p, i) => `${((i / (FALL.length - 1)) * FW).toFixed(1)} ${fallY(p).toFixed(1)}`).join(" L");
const POT = 10_000;
const usd = (n: number) => `$${Math.round(n).toLocaleString("en-US")}`;

/** Step 3: the run end over the made-up fall: where it is hit (0-1 of the width), and what that means. */
export function fallView(end: number | null) {
  const ix = end == null ? -1 : FALL.findIndex((p) => p >= end), hit = ix >= 0;
  return { hit, at: hit ? ix / (FALL.length - 1) : 1, warn: end == null,
    say: end == null ? "No run end: in this made-up fall nothing sells everything, and the pot is down 34% at the bottom."
      : hit ? `In this made-up fall of a ${usd(POT)} pot, everything is sold at about ${usd(POT * (1 - end / 100))} and the run ends.`
      : `This made-up fall stops at 34%, so a line at ${end}% is never touched.` };
}

/** Step 3's trend: its average, its rise and the turn down (326 x 70). */
export const TREND = { avg: "M4 56 C80 50 170 34 322 36", up: "M4 48 L40 36 L76 40 L112 20 L150 14 L186 26 L214 37", down: "M214 37 L240 46 L270 42 L322 62", dot: { x: 214, y: 37, r: 8 } } as const;

/** Step 4: the pot at most: one stock, one sector, in stocks, cash aside (with the 3% reserve), in percent. */
export function potBarView(eff: Settings) {
  const cash = eff.min_cash_pct == null ? 0 : (pctOf(eff.min_cash_pct) ?? 1) + 3, asked = pctOf(eff.max_exposure_pct) ?? 60;
  const inv = Math.min(asked, 100 - cash);
  const one = eff.max_name_pct == null ? inv : Math.min(pctOf(eff.max_name_pct) ?? 15, inv);
  const sect = eff.max_sector_pct == null ? inv : Math.min(pctOf(eff.max_sector_pct) ?? 40, inv);
  return { rows: [{ name: "One stock", pct: one, c: "one", key: "max_name_pct" }, { name: "One sector", pct: sect, c: "sect", key: "max_sector_pct" },
    { name: "In stocks", pct: inv, c: "inv", key: "max_exposure_pct" }, { name: "Cash aside", pct: cash, c: "cash", key: "min_cash_pct" }] as const,
    say: asked > inv ? `Cash aside and the 3% reserve leave ${inv}% for stocks.` : null };
}

export const NET_PIC: [key: string, icon: string][] = [["net_failsafe_stops", ICON.stopsq], ["net_watchdog", ICON.auto], ["net_deadman", ICON.db], ["net_auto_halts", ICON.pause]];
export const SAMPLE_STOCKS = ["NVDA", "COST", "LLY", "JPM"];
/** Emergency stops: neither Custom rule was tested with stop orders, so nothing is placed for them. */
export const IDLE_NET = "net_failsafe_stops";
export function netsView(eff: Settings) {
  const gap = NET_PIC.some(([k]) => k !== IDLE_NET && eff[k] === false);
  return { gap, off: (k: string) => eff[k] === false || k === IDLE_NET, say: [gap ? "A gap is open under your stocks." : "Three nets are at work under your stocks.", " Emergency stops wait for a rule with stop orders."] as const };
}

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
