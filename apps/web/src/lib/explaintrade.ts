// Plain language for one trade's and one setup's page: the risk gate's checks, what limited the size, and the "why" of a
// setup (explainSignal: what the rule saw and, if nothing was bought, the reason). Apart from explain.ts, which the first
// screen loads. Pure: no React, unit-tested in explain.test.ts.
import type { TapeItem } from "./api";
import { words } from "./explain";
import { ruleName } from "./rulenames";

/** The risk gate's checks (risk/gate.py), as questions answered "yes" when they pass. */
export const CHECK_TEXT: Record<string, string> = {
  kill_switch: "Kill switch is off", reconciled: "Positions match the broker", market_open: "Market is open",
  entry_window: "Inside the hours for new trades", event_blackout: "Not near a Fed or CPI release",
  data_ok: "Price data is fresh and complete", pump_risk: "No pump-like price move", symbol_halted: "Stock is not halted",
  duplicate_symbol: "No position in this stock already", entries_today: "New trades today under the limit",
  run_drawdown_pct: "Run loss under the limit (%)", quote_age_s: "Quote fresh enough (seconds)", no_short: "Buying, not shorting",
  stop_side: "Stop is below the buy price", daily_loss_pct: "Today's loss under the daily stop (%)",
  max_positions: "Open positions under the limit", qty_positive: "At least one share", position_pct: "Position within the size cap (% of pot)",
  open_risk_pct: "Open risk within the budget (% of pot)",
};
export const checkText = (code: string) => CHECK_TEXT[code] ?? words(code);

/** What limited the size of a trade (gate `binding`). */
export const BINDING_TEXT: Record<string, string> = {
  risk_per_trade: "the loss limit per trade", position_cap: "the largest-position cap", open_risk_headroom: "the risk budget for open trades",
  buying_power: "the cash available", invalid_stop: "an invalid stop",
};
export const bindingText = (code: string | null | undefined) => (code ? BINDING_TEXT[code] ?? words(code) : "—");

type Signal = Extract<TapeItem, { kind: "signal" }>;

const SAW: Record<string, string> = {
  "no-news dip": "fell sharply with no news",
  "5-min higher low": "stopped falling in the last 5 minutes",
  "sector-adjusted": "fell more than its sector",
  stock_in_play: "traded unusually heavily in the first 5 minutes",
  "5m_range_up": "closed its first 5 minutes higher",
  close_above_or_high: "broke above its first-5-minute high",
};

const GATE: Record<string, string> = {
  risk_per_trade: "the loss limit per trade left room for 0 shares",
  position_cap: "one share costs more than the most one stock may take of the pot",
  open_risk_headroom: "the open trades already use the risk allowed for the day",
  buying_power: "there was not enough cash left",
  invalid_stop: "the stop price was not below the buy price",
};

/** A rule veto or a Report "setup not taken" reason, in plain words. */
export function vetoText(v: string): string {
  if (v === "company news in 24 h") return "the company had news in the last 24 hours, and this rule only buys drops without news";
  if (v === "extra rules unavailable") return "a safety check could not run, so it stayed out to be safe";
  if (v.startsWith("pump")) return "the price move looked like a possible pump, so it stayed out";
  if (v.startsWith("VIX above your limit")) return `market fear (VIX) was above your limit${v.slice("VIX above your limit".length)}`;
  if (v.startsWith("price below your minimum")) return `the price was below your minimum${v.slice("price below your minimum".length)}`;
  if (v.startsWith("spread above your limit")) return `the gap between buy and sell price was above your limit${v.slice("spread above your limit".length)}`;
  return v;
}

export interface Explained { saw: string; outcome: string; detail: string }

export function explainSignal(it: Signal, opts: { taken: boolean; roomWhy?: string | null }): Explained {
  const rule = ruleName(it.strategy);
  const seen = it.reasons.map((r) => SAW[r] ?? r.replace(/_/g, " "));
  const saw = seen.length ? `${rule}: the stock ${seen.join(", ")}.` : `${rule}.`;
  let outcome: string;
  if (it.mode === "shadow") outcome = "Test only: this rule is being measured, never traded. Nothing was bought.";
  else if (opts.taken) outcome = `Bought ${it.qty ?? 0} shares.`;
  else if (it.veto) outcome = `Not bought: ${vetoText(it.veto)}.`;
  else if (opts.roomWhy) outcome = `Not bought: the agent room said no (${opts.roomWhy}).`;
  else if (it.approved === false) outcome = `Not bought: a risk check failed${it.binding && GATE[it.binding] ? ` (${GATE[it.binding]})` : ""}.`;
  else if ((it.qty ?? 0) === 0 && it.approved) outcome = `Not bought: ${GATE[it.binding ?? ""] ?? "the size came out at 0 shares"}.`;
  else outcome = "Not bought.";
  const detail = [it.reasons.join(" · "), it.veto && `veto: ${it.veto}`, it.binding && `size limit: ${it.binding}`]
    .filter(Boolean).join(" — ");
  return { saw, outcome, detail };
}
