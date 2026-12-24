# Pre-registration: sell_parts_limits (selling a part, waiting to buy back, and limits on new buys)

- **Rule:** `sell_parts_limits`
- **What it is:** seven optional settings of a Custom profile's rule, not a rule of its own
- **Status:** pre-registered
- **Date:** 2026-12-23
- **Author:** Backend-quant
- **Issue:** #1909 (Custom's rule settings); the owner's decision of 23 Dec 2026, "single builder"
- **design_saw_holdout:** true. The rules it is added to have results after 2025-01-01 that were seen.
- **Primary hypothesis:** false

## Hypothesis

None of the programme's: the owner's own choices, on paper. We expect no gain after costs. Half a sale halves both what a
stop saves and what it costs in a rebound; every pause of buying holds more cash.

## Who is on the other side of the trade

As in `price_exits.md` for the sales. A pause of buying trades with nobody.

## Published evidence

Kaminski and Lo (2014) for stops (`price_exits.md`). No source is used to choose a level: the levels are the owner's.

## Frozen settings

Every default is exactly the run without the setting. "Session" is a trading day.

**How much a stop sells** (`stop_sell_part`: `all`, the default, or `half`). The stops are the stop loss, the stop by its
own swings, no loss after a gain and the trailing stop.

- The first time any of them is hit, half of the shares held is sold near the next close: what is left is half, rounded
  down to whole shares. When nothing would be left, all is sold.
- **The rest keeps the same stops, started anew from the close of the day the half was sold.** That close takes the place
  of the price paid for the stop loss and the stop by its own swings; the highest close (trailing stop, no loss after a
  gain) is counted from that day; no loss after a gain still sells at or below the price paid. So a further fall of the
  stop's own size is needed, never merely another day below the old level.
- **The second time a stop is hit, all of the rest is sold.** A holding is therefore sold by stops at most twice.

**How much take profit sells** (`profit_sell_part`: `all`, the default, `half` or `third`).

- The first time, that part of the shares held is sold (what is left is rounded down to whole shares). The rest runs on:
  take profit never fires again for this holding. Stops, the ranking, the trend, the longest time and a weak market still
  sell the rest, whole.
- A stop and take profit each sell their own part once, so one holding can be sold in part by both.

**Both parts**

- **The rest is left as it is:** no resize adds to it or trims it, and no unfinished buy of it goes on, until it is sold out.
  It keeps its place among the most stocks held. Bought again later, it is a new holding.
- The state is written by the sale itself: a part counts as sold once any of its shares was sold. An order that found no
  price sold nothing, so the stock is judged anew that evening. An order filled in part is not sent again.
- On a day the rule sells the whole holding, for any reason, that sale is the only one.
- A split changes neither the levels nor the count; dividends are not counted, as in `price_exits.md`.

**Wait before buying back** (`rebuy_wait_days`, 1 to 250 sessions). After the session in which the last share of a stock was
sold, whatever sold it, the rule does not buy it for this many sessions: sold on Monday with 1, it may be bought on
Wednesday. Its place in the buying range stays empty; the next stock in the range may take the free slot. A part sale starts no wait.

**A week's or a month's loss** (`week_loss_pct`, 1 to 40; `month_loss_pct`, 1 to 60). The pot's value at a close, against its
value at the last close before the calendar week (Monday) or month began; the starting amount when the run began in it.
Once any close of the week or month is this far or further below it, no share is bought until the next week or month, also
when the pot recovers. Judged on closes only: nothing is stopped within a day (the daily loss limit does that).

**Losing sales in a row** (`losing_sales_max`, 2 to 20). A sale counts once, when the last share of a holding is sold, with
the result of the whole holding: all its sales, part sales and trims included, fees included, dividends not. Below zero is
a losing sale; any other ends the row. Sales of one session count the winners first. When the row reaches the number, no
share is bought in the next 5 sessions, and the count starts again from zero.

**What a pause does.** It never sells and never stops a sale. It stops every order that would add shares: new stocks, additions to
a holding and unfinished buys. The latest decision's buys stay due and go out after the pause by the rules for unfinished
buys (`trend_momentum.md`, Amendments 11 to 13), unless a newer decision replaced them.

**Orders at a time** (`orders_max`, 1 to 120). The most orders of one session's plan. Every sale and every trim goes out, also
past the number; they count first. Buys and additions follow in the rule's order until the number is reached. The rest of
that decision is dropped: the next decision ranks anew. 120, the default, is no limit of its own: the engine's safety net
of 120 orders in one send pass (`pass_cap`) stays as it is and is separate.

**Side runs** follow the same functions, each with its own state. A side run that was under way before these settings
existed counts its week, month and sales from the first day played after the release.

**Not carried over:** an engine started on another machine with an empty journal (`docs/ops/ledger.md`, "Taking over") has the
holdings and the closes, but not which parts were sold nor the past sales: part sales, the wait and the row start anew.
A restart on the same journal loses nothing.

## Neighbours (at most five)

None: every setting is the owner's, so there is no frozen centre to vary.

## Fill model

The engine's decision core with SimBroker, cost model v2, 15:50 fills where minute prices exist, as every Custom replay
(`addenda/custom_profile_runs.md` section 2). The paper run, side runs and the replay call the same functions
(`engine/daily.price_exits`, `engine/owner_limits.py`).

## Pass marks

None. The settings are part of a Custom configuration: its runs log in family `custom`, variant `config_replay`, one trial
per tested version, and can never pass Gate B or C. Never real money.

## Note (24 Dec 2026, before any run)

The wait before buying back goes by the ticker the stock was sold under. When the company changes its ticker during the
wait, the new ticker is not held back.

Clarification: a buy that goes out after a pause must still fit the book's limits at the last close; the paper run, side
runs and the replay use the same check (`engine/daily.carry_room`).
