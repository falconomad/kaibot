// What each rule does, in a phrase ("holds the strongest steady uptrends for weeks"). Apart from lib/explain.ts so the
// first load (Home) does not carry it: only the pages that say it import it (#1370, size budget).
export const RULE_WHAT: Record<string, string> = {
  dip_reversal: "buys a sharp stock-specific fall with no company news, after a 5-minute higher low",
  spy_late_momentum: "buys SPY in the last 30 minutes when the day is already strong",
  orb_stocks_in_play: "a break above the first 5-minute high on heavy volume",
  news_continuation: "follows a stock that moves on fresh news",
  trend_momentum: "holds the strongest steady uptrends for weeks",
  mom_12_1_band: "holds last year's winners for months",
  spy_trend_filter: "holds SPY while it is above its 10-month average, otherwise cash",
  spy_noise_band: "buys SPY when it leaves the normal ups and downs of its day",
  spy_noise_band_carry: "the same, holding to the next open",
};
