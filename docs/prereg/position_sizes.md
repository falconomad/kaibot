# Pre-registration: position_sizes (sizes and stock lists of a Custom rule)

- **Rule:** `position_sizes`
- **What it is:** optional settings of a Custom profile's rule, not a rule of its own
- **Status:** pre-registered
- **Date:** 2026-12-23
- **Author:** Backend-quant
- **Issue:** #1909 (Custom's rule settings); the owner's decision of 23 Dec 2026, "single builder"
- **design_saw_holdout:** true. The rules it is added to have results after 2025-01-01 that were seen.
- **Primary hypothesis:** false

## Hypothesis

None of the programme's: the owner's own choices, on paper. We expect no gain after costs from any of them.

## Who is on the other side of the trade

The same sellers and buyers as without the settings. That is no reason to expect an edge.

## Published evidence

DeMiguel, Garlappi and Uppal (2009), "Optimal Versus Naive Diversification": equal parts are hard to beat after costs. No
source is used to choose a number here.

## Frozen settings

- **Size of each buy** (`size_by`). A full place is what a stock is meant to take before any limit:
  - `swings` (the default): the registered size, `atr_risk_pct` of the pot over the stock's normal day's range;
  - `same`: one equal part. The part is what may be invested (the smallest of the most in stocks overall, 100% less the
    cash kept aside, and 97%, which leaves the 3% reserve) divided by the most stocks the book may hold;
  - `score`: 1.5 parts for the best stock down to 0.5 for the last, in even steps by place in the ranking. The places are
    counted among the stocks the book is about to hold (kept and to be bought), so the parts average one. One stock
    alone gets one part. Frozen: 1.5 and 0.5.

  With `same` and `score` the setting `atr_risk_pct` is not used. A stock whose normal range is not known is not bought.
- **Bring sizes back in line** (`resize_off_pct`, 1 to 100%). Unset, the default: as each rule does it now, so
  `trend_momentum` and `own_rule` in even weeks, when a holding is more than 10% off its size, and `mom_12_1_band` never.
  Set: at every decision, every holding more than this share off its size goes back to it, sales first. As in the
  registered rule, an addition to a stock already held is also made while the market is weak. With "Hold half"
  (`market_weak.md`) the share is at most 10%, else half would not be reached.
- **Not too big for the stock** (`max_traded_pct`, 0.1 to 10%). One buy, an addition included, is at most this share of the
  stock's average daily traded value of 20 sessions, read at the close of the decision. Unknown: no buy. What is cut stays
  in cash. A sale is never cut. Every stock trades at least $50m a day, so a buy below $50,000 is never cut.
- **Limits come after the size:** most in one stock, in one sector, in stocks overall, the cash, the overnight gap test and
  the number of stocks each cut it further, never raise it (`risk/portfolio.py`). The risk gate is unchanged.
- **Stocks** (`universe`: `list` or `picked`). The rule ranks and buys only these stocks, and of them only what the
  S&P 500 of that day and every screen allow (at least $5 and $50m a day). 5 to 50 stocks after the never-hold ones. Their
  sectors are the index's. The bands count within the list: the top 20% of 10 stocks is 2 stocks.
- **The list is part of the saved version.** Its stocks are copied when the profile is saved. A later change or deletion of
  the list changes no run; the next save takes the list as it is then, from the next session. A held stock that is no
  longer in it is sold at the next decision, as one that leaves the index.

## Neighbours (at most five)

None: every setting is the owner's, so there is no frozen centre to vary.

## Fill model

The engine's decision core with SimBroker, cost model v2, 15:50 fills where minute prices exist, as every Custom replay.
The paper run, side runs and the replay build the same portfolio builder (`engine/daily.sized`).

## Pass marks

None. The settings are part of a Custom configuration: its runs log in family `custom`, variant `config_replay`, one trial
per tested version, and can never pass Gate B or C. Never real money.

**A list picked by hand is exploratory only.** The owner knows how its stocks did, so past prices flatter it. The result
says so (`exploratory`, `hand_picked`), next to the label every Custom run has.

## Not built

`spare_in_spy` (part of the unused cash in SPY). Every live path assumes that a holding is a ranked stock: its sale when it
is not in the ranking, the owner's exits, the count of stocks, the entry checks, and an index limit that is 0 in every
live book. It needs its own piece of work, with tests of each, before it may trade.
