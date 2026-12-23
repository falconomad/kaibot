# Pre-registration: own_rule

- **Rule:** `own_rule`
- **Status:** pre-registered
- **Date:** 2026-12-23
- **Author:** Backend-quant
- **Issue:** #1909 (Custom's rule settings); the owner's decision of 23 Dec 2026, "single builder"
- **design_saw_holdout:** true. The six signals are the rule builder's menu (decision 25), and two of them come from rules
  whose results after 2025-01-01 have been seen.
- **Primary hypothesis:** false

## Hypothesis

None of the programme's. `own_rule` is the owner's own choice of one or two signals inside a Custom profile, on paper.
Which signals, and every other setting, are the owner's and may change with each saved version. We expect no edge over
SPY with dividends after costs until a test says otherwise.

## Who is on the other side of the trade

As for the momentum rules this menu comes from: holders who take profits early or rebalance away from recent winners
(`trend_momentum.md`, `mom_12_1_band.md`). For "calm" stocks: buyers who pay up for stocks with large swings. A choice of
two signals is not a new reason.

## Published evidence

The signals' evidence is in `docs/research/engine_v3/` and in the pre-registrations of `trend_momentum` and
`mom_12_1_band`. Both of those rules failed the ten-year test (decision 15, section 11). No combination offered here has
passed one.

## Frozen settings

- **Stocks:** Custom's: the point-in-time S&P 500 with the engine's filters, chosen sectors, less a never-hold list.
- **Signals:** one or two different keys of `trend_90`, `mom_12_1`, `mom_6_1`, `near_high`, `above_avg_100`, `calm`, each
  as `strategies/user_rule.py` defines it. The score is the percentile rank of the signal, or the mean of the two ranks.
  A stock needs a value for each.
- **Entry, exit, names, size, schedule, market filter, limits:** Custom's settings, in Custom's ranges
  (`addenda/custom_profile_runs.md` section 1). Weekly is the Wednesday fill, monthly the month's first session; held
  stocks are resized in even weeks only, as in `trend_momentum`.
- **Trend exit** on: a stock below its 100-day average, or with a one-day move above 15% in the last 90 sessions, is
  neither bought nor kept. Off: that check is not made.
- **Without signals** (a refused or unreadable profile) the rule decides nothing: no buy and no sale.

## Neighbours (at most five)

None: every setting is the owner's, so there is no frozen centre to vary. The rule has therefore had no plateau check and
does not meet mark 6.

## Fill model

The engine's decision core with SimBroker, cost model v2, 15:50 fills where minute prices exist, as every Custom replay
(`addenda/custom_profile_runs.md` section 2).

## Pass marks

This rule has none and can never pass Gate B or C, whatever its result. Its runs log in family `custom`, variant
`config_replay`, one trial per tested version. An owner who wants a verdict on one fixed choice freezes it as a rule card
(decision 25), which has the full gate and the three-a-month budget. Never real money.
