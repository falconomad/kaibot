# Pre-registration: price_exits (stop loss and take profit)

- **Rule:** `price_exits`
- **What it is:** two optional settings of a Custom profile's rule (`stop_loss_pct`, `take_profit_pct`), not a rule of
  its own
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

<!-- The market's "sell everything" (docs/prereg/addenda/market_weak.md) uses the same evening check and sale. -->

## Amendment 1 (23 Dec 2026, before any run): more exits

The owner, 23 Dec 2026, 12:18 and 12:41 Berlin. Migration 0116. Each is off by default and, unless said otherwise, is
judged and sold exactly as the two above. "Since the buy" is since the session of the first buy of the shares held.

- **Stop by its own swings** (`stop_swings`, 0.5 to 20): a close at or below `paid x (1 - n x s)`, where `s` is ATR(20) over
  the price at the close before the first buy. It is fixed while the stock is held.
- **No loss after a gain** (`break_even_pct`, 1 to 200%): once a close since the buy was this far above the price paid, a
  close at or below the price paid sells it.
- **Trailing stop** (`trailing_stop_pct`, 1 to 50%): a close this far below the highest close since the buy, that session's
  own included, on one share basis.
- **Longest time held** (`max_hold_days`, 2 to 750 sessions): sold at the close of that session, counted from the first buy.
- **Shortest time held** (`min_hold_days`, 2 to 250 sessions): until then its place in the ranking does not sell it. Every
  other exit does, and so does leaving the index or the owner's choice of stocks.
- **The trend exit's average** (`trend_exit_days`): 50, 100 (as registered) or 200 sessions, for `trend_momentum` and
  `own_rule`; `mom_12_1_band` has no trend exit.
- **When several hold,** the reason recorded is the first of: stop loss, own swings, no loss after a gain, trailing stop, take
  profit, longest time. The sale is the same.
- **Neighbours, fill model and pass marks:** unchanged.

## Amendment 2 (24 Dec 2026, before any run): three cases made exact

Found by the review of the pull request. No level or default changes.

- **A session whose sending window was missed** (the engine was down from 15:50 to 15:57 New York) does not cancel a sale
  decided for it, whole or part: it goes out in the next window, also when a later close is back above the level.
- **A stock held longer than the live view's usual 600 days:** the evening reads prices from before its first buy, so
  that the longest time held, the trailing stop, no loss after a gain and the stop by its own swings give what the replay gives.
- **Shortest time held** also keeps a stock that is in the index but has no score today (a signal such as "dip in a rising
  trend" gives none while there is no dip).

## Amendment 3 (24 Dec 2026, before any run): splits booked late and stock mergers

Found by the audit of 24 Dec 2026. No level or default changes. The part sales of `sell_parts_limits.md` follow it too.

- **One rule for splits: the price paid and the closes are brought into the shares of that evening's price.** Which splits
  that price is after is read from the prices themselves. The step of the split's own session (its first close from the
  ex-date on, against the close before) is compared with a full split's, in logarithms: over two thirds of it is plainly a
  split, under one third plainly none. Failing that, a session within 10 days whose step is the split's to a tenth counts.
  - **Booked, and the price made the step:** the price paid is right and everything is judged on it. The highest close
    and the close a stop sold half at are divided by the ratio where the price list lacks the split. The list's ratio may be
    5% and its date 10 days off.
  - **Booked, and the price plainly did not make it** (it is still in the old shares, or the stock's own move that day hid
    the step): nothing that compares prices is judged for 10 days. After that no price is in the old shares any more, and
    it is judged on the price the ledger has.
  - **Listed, not booked yet, and the price made the step:** the price paid is divided by the ratio, only for the shares
    bought before that session. The evening's record names the stock (`splits_differ`). The stop stays on however long it lasts.
  - **Listed, not booked, and the price plainly did not make it:** there was no split; it is judged on the old shares.
  - **Listed, not booked, and a step in between** (a 2 for 1 split and a rise, or no split and a fall of 21 to 37%, look the
    same): nothing that compares prices is judged until the ledger books it.
  - **Small splits, below 1.2 for 1** (stock dividends), cannot be told from the price. The record that names one is
    trusted, the ledger's or the list's: both come from Alpaca's own record. A wrong one moves the level by less than a
    fifth, and the stop stays on.
- **Not judged is said.** Every evening a warning names the stock. The second evening in a row that the prices could not judge a
  holding's own exits (a split as above, daily prices that failed the check, no close that day, or no prices for the stock at all) is an alarm to the
  owner, `stop_not_judged`, once for as long as it lasts. The longest time held, a weak market, the rule's own sales, halts
  and fail-safes are not held back by a split.
- **An exit judged before a split was booked** that was already in that evening's price is not sent. It is judged again the
  next evening.
- **After a stock merger** the closes and the normal swing are the new stock's from the day of the merger on. The old stock's
  highest close since the buy still counts, divided by the merger's ratio; so does, after a stop sold half, the close it
  was sold at. Known limit: an engine that took over an empty journal knows no merger date, so it still counts the new
  stock's closes from the first buy. Nor is a split of the old stock that was still not booked at the merger taken out of
  that highest close: it is then too high by the ratio, and the trailing stop sells too early.
  The price paid, the longest and shortest time held and the waits go on from the first buy. Only the paper run can
  hold a stock through a merger: in a replay and in a side run the old stock's holding ends with its last price.
- **Known limits.** A split that neither the ledger nor the price list knows looks like a fall. If the ledger books it before
  the send, that sale is not sent; the record of corporate actions the send has loaded starts with the send's own day, so it
  cannot say more. Shares sold between the ex-date and the booking leave the ledger's price paid too low once it is booked.
  A split the ledger books that never happened is believed after the 10 days, and can then sell wrongly.
- **A new ticker** changes nothing while the evening's prices have the new name. A stock they do not have (a new ticker not
  taken over yet, a merger into a company outside the list) cannot be judged by any of these exits, nor by the longest time
  held: it is "not judged" as above (warning, then the alarm; a rule whose only such setting is the longest time held gets none)
  and the rule's next decision sells it.
- **A spin-off** (unchanged): part of the price paid moves to the new shares once they are booked, so the stop loss goes by what
  is left. The highest close is on one share basis for splits only: the parent's fall on that day counts, as a dividend's
  does, and can reach the trailing stop.

## Amendment 4 (24 Dec 2026, before any run): a part sale the broker never took

Found by the audit of 24 Dec 2026. No level or default changes. The part sales of `sell_parts_limits.md` follow it.

- **A part sale that was planned but never taken by the broker** (refused or rate limited at every try, or the engine
  stopped before its first order) goes out in the next session, as a missed window does under Amendment 2: once, of the
  shares held then, and again the session after while it is refused. A whole sale of the stock wins, and of two parts the
  larger. It is judged anew that evening instead when the broker took any order of it, filled or not (an order without a
  clear answer counts as taken), or when a split of the stock was booked since.
