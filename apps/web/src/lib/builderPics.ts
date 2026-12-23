// #1943: what the rule builder's pictures show, without drawing it: the step's icon and hue, some real companies of the
// S&P 500, the places a slipping stock visits, next month's sessions, a sample market. Shared by the web and the native app.
import sectorFile from "../data/sector_lists.json";
import themesJson from "../data/themes.json";
import { NAME } from "../brand/brand";
import type { Themes } from "./config";
import type { IconName } from "./hueIcons";
import { COVERED_UNTIL, addDays, isTradingDay, tradingDayFrom } from "./nyse";
import type { MarketFilter } from "./rules";
import type { SectorFile } from "./sectorlists";

/** The rule's six steps, each with its icon and its hue (components/hues.css; Product, 22 Dec: a picked card takes its
 *  field's colour). */
export const STEP_LOOK: { hue: string; icon: IconName }[] = [
  { hue: "hue-from", icon: "globe" }, { hue: "hue-look", icon: "eye" }, { hue: "hue-hold", icon: "layers" },
  { hue: "hue-when", icon: "cal" }, { hue: "hue-out", icon: "umb" }, { hue: "hue-why", icon: "pen" },
];

/** Step 1: real members only (data/sector_lists.json, dated); which ones are shown is the shipped themes' order, no ranking. */
const FILE = sectorFile as SectorFile;
export const SECTOR_OF = new Map(Object.values(FILE.sectors).flatMap((s) => s.symbols.map((x) => [x, s.label] as const)));
export const WALL = [...new Set(Object.values(themesJson as Themes).flatMap((t) => t.symbols))].filter((s) => SECTOR_OF.has(s)).slice(0, 32);

export const WALL_AS_OF = FILE.as_of;

/** Step 3: how long the slipping mark stays at a place. */
export const SLIP_MS = 700;
/** The three places the mark visits, and what the rule does there. */
export function slipLines(n: number, m: number, count: number): { at: number; say: string }[] {
  const a = Math.max(1, Math.ceil(n * 0.6)), last = Math.min(count, m), b = Math.max(n, Math.round((n + last) / 2));
  const c = Math.min(count, m + Math.max(2, Math.round((count - m) / 4)));
  return [
    { at: a, say: `One stock is at rank ${a}: in the top ${n}, so it is bought.` },
    { at: b, say: `It slips to rank ${b}: still in the top ${m}, so it is kept.` },
    m >= count ? { at: count, say: `It slips to the last place, ${count}: still in the top ${m}, so it is never sold on rank.` }
      : { at: c, say: `It slips to rank ${c}: below ${m}, so it is sold.` },
  ];
}

/** Next month as the rule would see it: its first two sessions and its weekdays; null past the calendar kaibo knows. */
export function nextMonth(today: string): { first: string; then: string; title: string; days: { d: string; open: boolean }[]; lead: number } | null {
  const [y, m] = today.split("-").map(Number);
  const start = `${m === 12 ? y + 1 : y}-${String((m % 12) + 1).padStart(2, "0")}-01`;
  const days: { d: string; open: boolean }[] = [];
  const wd = (d: string) => new Date(`${d}T12:00:00Z`).getUTCDay();
  for (let d = start; d.slice(0, 7) === start.slice(0, 7); d = addDays(d, 1)) if (wd(d) >= 1 && wd(d) <= 5) days.push({ d, open: isTradingDay(d) });
  if (days.at(-1)!.d > COVERED_UNTIL) return null;
  const first = tradingDayFrom(start), then = tradingDayFrom(addDays(first, 1));
  return { first, then, days, lead: wd(days[0].d) - 1, title: new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric", timeZone: "UTC" }).format(new Date(`${start}T12:00:00Z`)) };
}

/** Step 5: a drawn sample market (always marked "Sample": it is not the S&P 500's history and carries no figure). */
const N = 66, W = 326, H = 110;
const price = Array.from({ length: N }, (_, i) => 92 - 46 * Math.sin((i / (N - 1)) * 3) * (i < 26 ? 1 : 0.9)
  + (i >= 26 && i < 48 ? 52 * Math.sin((Math.PI * (i - 26)) / 22) : 0) - (i / N) * 26 + 6 * Math.sin(i * 1.9) + 3 * Math.sin(i * 0.7));
const avg = price.map((_, i) => { const w = price.slice(Math.max(0, i - 17), i + 1); return w.reduce((a, b) => a + b, 0) / w.length + 9 - i * 0.05; });
const lo = Math.min(...price, ...avg), hi = Math.max(...price, ...avg);
const y = (v: number) => 10 + ((v - lo) / (hi - lo)) * (H - 20); // the drawing's y grows downward: a larger number is a lower price
const x = (i: number) => (i / (N - 1)) * W;
// one spell below the average, where the drawn price crosses it; elsewhere the price stays a little above, so the picture has
// one story
const from = price.findIndex((v, i) => i >= 26 && v > avg[i]);
const to = price.findIndex((v, i) => i > from && v < avg[i]) - 1;
const below = (i: number) => i >= from && i <= to;
const P = price.map((v, i) => (below(i) ? y(v) : Math.min(y(v), y(avg[i]) - 2)));
const line = (ys: number[]) => ys.map((v, i) => `${x(i).toFixed(1)},${v.toFixed(1)}`).join(" ");
const DAYS = Array.from({ length: 16 }, (_, k) => Math.round((k / 15) * (N - 1)));

export const MARKET = { n: N, w: W, h: H, price: line(P), avg: line(avg.map(y)), bad: { x: x(from), w: x(to) - x(from) }, days: DAYS, below };
/** What the rule does at point `i` of the sample market, in words. */
export function marketSay(i: number, filter: MarketFilter): { low: boolean; head: string; say: string } {
  const low = below(i);
  return { low, head: low ? "Below its 200-day average." : "Above its 200-day average.",
    say: !low ? `${NAME} buys as usual.` : filter === "index_trend" ? `${NAME} buys nothing new and keeps what it holds.` : `No filter: ${NAME} keeps buying here.` };
}

/** A swipe that moves on: at least 44 px sideways, and more sideways than up or down. */
export const swipeStep = (dx: number, dy: number): -1 | 0 | 1 => (Math.abs(dx) > 44 && Math.abs(dx) > Math.abs(dy) ? (dx < 0 ? 1 : -1) : 0);

/** Where an input spanning min..max sits on the axis from..to, for a 32 px thumb whose centre moves inside the lane. */
export function lane(min: number, max: number, from: number, to: number): { "--l": number; "--w": number } {
  const span = Math.max(1, to - from);
  return { "--l": (min - from) / span, "--w": (max - min) / span };
}

