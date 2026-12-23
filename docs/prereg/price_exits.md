# Pre-registration: price_exits (stop loss and take profit)

- **Rule:** `price_exits`, two optional settings of a Custom profile's rule (`stop_loss_pct`, `take_profit_pct`), not a
  rule of its own
- **Status:** pre-registered
- **Date:** 2026-12-23
- **Author:** Backend-quant
- **Issue:** #1909 (Custom's rule settings); the owner's decision of 23 Dec 2026, "single builder"
- **design_saw_holdout:** true. The rules it is added to have results after 2025-01-01 that were seen.
- **Primary hypothesis:** false

## Hypothesis

None of the programme's. The owner chooses whether to use them and at which level, on paper. We expect no gain after
costs: a momentum rule already sells what leaves its band, and a sale after a fall gives up a rebound.

## Who is on the other side of the trade

Buyers of a stock that has just fallen or risen, at the closing print. That is no reason to expect an edge.

## Published evidence

Kaminski and Lo (2014), "When do stop-loss rules stop losses?": under a random walk a stop lowers the expected return; it
can help only where returns trend. No source is used to choose a level: the level is the owner's.

## Frozen settings

- **Measured on** the official close of each session, decision day or not, against the average price paid for the shares
  held, fees included, on that session's share basis (after splits). Dividends are not counted.
- **Stop loss:** a close at or below `paid x (1 - stop_loss_pct / 100)`; 1 to 50%. **Take profit:** a close at or above
  `paid x (1 + take_profit_pct / 100)`; 2 to 500%. Null, the default, is off. A close exactly at the level counts.
- **Sale:** the whole holding, near the next session's close, as every sale of the daily rules. The loss can therefore be
  larger than the level: the stock can fall further before that close.
- **On a decision day** the sale wins over a target list that would keep the stock. The stock may be bought again at a
  later decision if the rule still ranks it.
- **No sale** for a stock without a close that day, without a price paid, or whose prices failed the evening's check.
  It is judged again the next evening.
- **Nothing rests at the broker** for these settings, and no model output sets them.

## Neighbours (at most five)

None: the levels are the owner's, so there is no frozen centre to vary.

## Fill model

The engine's decision core with SimBroker, cost model v2, 15:50 fills where minute prices exist, as every Custom replay
(`addenda/custom_profile_runs.md` section 2). The paper run, side runs and the replay call the same function
(`engine/daily.price_exits`).

## Pass marks

None. The settings are part of a Custom configuration: its runs log in family `custom`, variant `config_replay`, one trial
per tested version, and can never pass Gate B or C. Never real money.
