// C7-2 (#1611): "Start from" examples for the rule builder. Each is only the five fields of decision 25 and a name:
// no figure about the past or the future is attached to any of them (C.md: "Our templates must carry no performance
// figure"), and starting from one makes an ordinary draft, every field marked "suggested". Testing it still uses one
// of the month's tests, like any rule. "Like the rule that trades today" is the closest the rule card can write
// Trend momentum (docs/prereg/trend_momentum.md; lib/rulesview.ts currentRuleRows), and says what it leaves out.
import { DEFAULT_FIELDS, normalise, sentence, type RuleFields } from "./rules";
import type { DraftKey } from "./ruleDraft";

export interface Template {
  id: string;
  title: string;
  /** one line on the idea, in words; never a number about returns */
  idea: string;
  fields: RuleFields;
  /** what the copy leaves out, said on its card */
  note?: string;
}

const t = (id: string, title: string, idea: string, f: Partial<RuleFields>, note?: string): Template =>
  ({ id, title, idea, fields: normalise({ ...DEFAULT_FIELDS, ...f }), ...(note ? { note } : {}) });

/** The live rule, as the rule card can write it: the S&P 500, the steady 90-day rise, 30 stocks kept while in the
 *  top fifth (about rank 100 of 500), weekly after Tuesday's close, out of new buys below the 200-day average. */
export const LIVE_TEMPLATE = t("live", "Like the rule that trades today", "Trend momentum, written on the rule card.",
  { signals: ["trend_90"], enterN: 30, stayM: 100, cadence: "weekly", weekday: 2, filter: "index_trend" },
  "Close to Trend momentum, not the same: its other two reasons to sell (a close below its 100-day average, a move of more than 15% in one day) are not on the rule card.");

export const TEMPLATES: Template[] = [
  LIVE_TEMPLATE,
  t("leaders_monthly", "12-month leaders, monthly", "The biggest risers of the past year, looked at once a month.",
    { signals: ["mom_12_1"], enterN: 20, stayM: 40, cadence: "monthly" }),
  t("calm_filter", "Calm leaders with the market filter", "Steady risers that also swing the least; no new buys in a falling market.",
    { signals: ["trend_90", "calm"], enterN: 20, stayM: 40, cadence: "weekly", weekday: 2, filter: "index_trend" }),
  t("near_highs", "Near their highs", "Stocks close to their 52-week high that also sit well above their 100-day average.",
    { signals: ["near_high", "above_avg_100"], enterN: 15, stayM: 30, cadence: "weekly", weekday: 2, filter: "index_trend" }),
  t("six_month", "6-month trend, weekly", "The biggest risers of the past six months, looked at every week.",
    { signals: ["mom_6_1"], enterN: 20, stayM: 40, cadence: "weekly", weekday: 2 }),
];

export const templateOf = (id: unknown): Template | null => TEMPLATES.find((x) => x.id === id) ?? null;

/** The fields an example fills, each marked "suggested" until the owner changes it. "Why should this work?" is left
 *  for her own words: it is the idea of her written test plan. */
export const TEMPLATE_KEYS: DraftKey[] = ["name", "universe", "signals", "holds", "cadence", "filter"];

/** The example's card, in words: its sentence (the same as the freeze sheet's). */
export const templateLine = (x: Template) => sentence(x.fields);
