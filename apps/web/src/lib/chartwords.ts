// The pot chart's ranges, views and sentences, with no drawing: the web's components/PotChart.tsx and the phone app's
// chart say the same words from here.

/** The chart's ranges: [key, sessions kept (0: all), label]. */
export const RANGES = [["1W", 5, "1W"], ["1M", 21, "1M"], ["3M", 63, "3M"], ["ALL", 0, "All"]] as const;
export type RangeKey = (typeof RANGES)[number][0];
/** Stakeholder, 19 Nov 2026: with 3 sessions every range drew the same line. Only ranges that show less than All. */
export const rangesFor = (points: number): RangeKey[] => RANGES.filter(([, keep]) => keep === 0 || points > keep + 1).map(([k]) => k);

/** The change from `from` to `to` in percent, precise enough that a tiny move is not "0.0%" (−2.74 on 95,000: −0.003%). */
export function changePct(to: number, from: number): string {
  if (!from) return "";
  const p = ((to - from) / from) * 100, a = Math.abs(p);
  if (a < 0.0005) return "0.0%";
  const dp = a < 0.01 ? 3 : a < 1 ? 2 : 1;
  return `${p > 0 ? "+" : "−"}${a.toFixed(dp)}%`;
}

/** The line under the legend, at every width: how much of the pot is in stocks and how much is cash, because the SPY
 *  line beside it is the whole amount in SPY (third audit, W-4: at 13% invested the gap to SPY read as stock picking,
 *  and on a phone nothing said otherwise; before, this line was dropped after four sessions).
 *  "13% invested, 87% cash · the SPY line is fully invested"; in the first four sessions the days come first and say
 *  why the line barely moves ("3 days so far · 16% invested, 84% cash"). `atClose`: the share is the last booked
 *  close's while the pot on screen is today's, and the line says so. Null without a session; the days alone without a
 *  share. `over`: the run ended, so its days are not "so far". */
export function chartCaption(sessions: number, investedShare: number | null, atClose = false, sameLine = false, over = false): string | null {
  if (sessions < 1) return null;
  const days = sessions < 5 ? `${sessions} day${sessions === 1 ? "" : "s"}${over ? "" : " so far"}` : null;
  if (investedShare === null || !Number.isFinite(investedShare) || investedShare < 0) return days;
  const p = Math.min(100, Math.round(investedShare * 100));
  const split = `${p}% invested, ${100 - p}% cash${atClose ? " at the last close" : ""}`;
  // #1331: when the dotted line is the same amount in SPY it is not fully invested, and the line does not say it is
  return days ? `${days} · ${split}` : p < 100 && !sameLine ? `${split} · the SPY line is fully invested` : split;
}

/** #1331 (charts_v1 section 2): the chart's views. One y-axis in each; a second measure is a second view, never a second axis. */
export type ChartView = "usd" | "pct" | "peak";
export const VIEWS: [ChartView, string][] = [["usd", "$"], ["pct", "%"], ["peak", "Below peak"]];
/** A session on which kaibo sent its weekly orders (filled orders, one per order). */
export interface OrderDay { session: string; sold: number; bought: number }
export const ordersText = (o: OrderDay) => [o.sold ? `${o.sold} sold` : "", o.bought ? `${o.bought} bought` : ""].filter(Boolean).join(" · ") || "no orders";
export const pctText = (v: number) => `${v > 0.05 ? "+" : v < -0.05 ? "−" : ""}${Math.abs(v).toFixed(1)}%`;
export const belowText = (v: number) => (v < 0.05 ? "At its peak" : `${Number(v.toFixed(1))}% below peak`);
