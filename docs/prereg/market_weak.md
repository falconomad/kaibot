# Pre-registration: market_weak (what a Custom rule does in a weak market)

- **Rule:** `market_weak`
- **What it is:** five optional settings of a Custom profile's rule, not a rule of its own
- **Status:** pre-registered
- **Date:** 2026-12-23
- **Author:** Backend-quant
- **Issue:** #1909 (Custom's rule settings); the owner's decision of 23 Dec 2026, "single builder"
- **design_saw_holdout:** true. The rules it is added to have results after 2025-01-01 that were seen.
- **Primary hypothesis:** false

## Hypothesis

None of the programme's: the owner's own choice, on paper. We expect smaller falls in a long bear market, paid for with
missed rebounds, and no higher return after costs.

## Who is on the other side of the trade

Buyers of the whole book on the day the market looks worst. That is no reason to expect an edge.

## Published evidence

Faber (2007), "A Quantitative Approach to Tactical Asset Allocation": leaving stocks below a long average lowered falls,
not mainly returns. The registered market filter (`trend_momentum.md`, section 2) comes from the same idea.

## Frozen settings

- **A weak close:** SPY not above its average of `market_avg_days` sessions (100, 150 or 200), when the market filter is
  on; or SPY `market_fall_pct` (3 to 50%) or more below its highest close of 252 sessions, when that is set. Either is
  enough. A missing value is weak.
- **The market is weak** when each of the last `market_wait_days` closes (1 to 20) was weak. One close that is not ends it.
- **While it is weak** no new stock is bought and no unfinished buy goes on, as with the market filter today, and:
  - `stop_buying` (the default): nothing else;
  - `hold_half`: at each decision every holding is sized at half its normal risk (`atr_risk_pct`). A holding that the
    limit for one stock had cut can stay above half. With this action the rule resizes at every decision;
  - `sell_all`: every holding is sold at the next close, checked every evening like the stop loss (`price_exits.md`).
- **Come back slowly** (`market_come_back`): at a decision within 5 sessions after the last weak day, new stocks fill at
  most a third of the free places; within 10, half of those left; later all. With `hold_half` the holdings are sized at
  two thirds, five sixths, then full.
- **Defaults** (200 days, no fall, 1 day, stop buying, not slowly) are exactly the market filter as registered.

## Neighbours (at most five)

None: every setting is the owner's, so there is no frozen centre to vary.

## Fill model

The engine's decision core with SimBroker, cost model v2, 15:50 fills where minute prices exist, as every Custom replay.

## Pass marks

None. The settings are part of a Custom configuration: its runs log in family `custom`, variant `config_replay`, one trial
per tested version, and can never pass Gate B or C. Never real money.
