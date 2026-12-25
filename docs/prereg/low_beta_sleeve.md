# Pre-registration: low_beta_sleeve

- **Rule:** `low_beta_sleeve`
- **Status:** pre-registered
- **Date:** 2026-12-24
- **Author:** backend-quant
- **Issue:** the engine audit's research list of 24 Dec 2026, candidate 8 (no GitHub issue yet)
- **design_saw_holdout:** false. No setting below was chosen from any data: the 252 sessions, the lowest fifth, the
  25% sector cap and the 0.3 mark were fixed in the audit before any run of this rule. The audit read results on the
  research window only
- **Primary hypothesis:** false. The run is exploratory: S4 is deflated by every configuration of the family
- **Role:** sleeve
- **Kind:** selection
- **Family:** `low_beta` (new: the thirteenth family of config/gate_v3.yaml, so Holm's count grows for every later rule)
- **Candidate pool:** every liquid member of the point-in-time S&P 500 on the decision day (the universe filter below).
  The signal reads prices alone, so this is all the rule could have bought before its own signal
- **Control** (S3): the exposure-matched random control from the candidate pool, both weightings of decision 33, the
  lower one judged. A family of one rule needs 500 runs; 2,000 are run
- **Tier:** full: S1 to S6 are all judged

## Hypothesis

A sleeve of the stocks that move least with the market is a different kind of holding from `trend_momentum`, so its
active returns (its return less SPY held at its own exposure) move little with those of `trend_momentum`: a daily
correlation of at most 0.3.

Expected, written before any run: the correlation test is open; **S1 is more likely to fail than to hold**. SPY rose
strongly over 2017 to 2024. At equal exposure a book with a beta near 0.6 gives up about 40% of SPY's rise, and only
a large alpha pays that back. Expected active return: between -7 and +1 points a year. "Rejected" is the likely and
legitimate result.

## Who is on the other side of the trade

Investors who may not borrow and want more return buy high-beta stocks instead, and pay too much for them. Funds judged
against an index avoid low-beta stocks, because lagging it in a rising market costs them their clients. They keep doing
it because their rules and their pay do not change.

## Published evidence

Cited from memory, not re-read for this file.

- For: Black, Jensen and Scholes (1972): the line from beta to return is flatter than theory says. Blitz and van Vliet
  (2007): low-volatility stocks earned more per unit of risk. Baker, Bradley and Wurgler (2011): funds judged against an
  index leave the gap open. Frazzini and Pedersen (2014): a long low-beta, short high-beta book earned a premium.
- **Against, and it weighs more here.** The published gain is in risk-adjusted return, mostly not in raw return, and S1
  asks for raw return above the same amount of SPY. Low beta **lagged badly in long bull markets**, the last one most of
  all, and our window is mostly such a market. Novy-Marx and Velikov (2022, "Betting Against Betting Against Beta")
  find that much of the 2014 premium comes from tiny stocks and from how the book was weighted, and that known
  profitability and investment effects explain most of the rest. This universe has no tiny stocks, and a long-only
  book has no short side to earn from.
- Low-beta stocks are also dear or cheap as a group for years on end, and they lean on interest rates (utilities,
  real estate, staples). 7.7 years hold one such cycle.

## Frozen settings

| # | Setting | Value |
|---|---|---|
| 1 | Universe | the point-in-time S&P 500; on the decision close: a bar, raw close >= $5, mean dollar volume of 20 sessions >= $50M (`DailyView.ok`, as `trend_momentum`) |
| 2 | Signal | beta = sum((m - mean m)(r - mean r)) / sum((m - mean m)^2), with r the stock's and m SPY's 252 last daily simple returns, from 253 split-adjusted closes without dividends, the last one the decision close. A missing close is carried for at most 5 sessions (the store's rule); one still missing: the stock is not ranked. No shrinkage |
| 3 | Rank | lowest beta first, among the N stocks of row 1 with a beta; ties keep the universe file's order. A negative beta is a low beta |
| 4 | Decision day | the close before the first session of each month (`momentum.is_monthly_decision`) |
| 5 | Enter and stay | the first ceil(0.20 x N) of the rank. A held stock outside it, or no longer ranked, is sold. Buys follow the rank until the room runs out |
| 6 | Size | equal risk a name: shares = equity x 0.1% / ATR(20), at most 15% of equity a name, at most 30 names, 3% cash reserve, exposure cap 100% (`momentum_builder`, Balanced, as `trend_momentum`) |
| 7 | Resize | at every monthly decision, a holding more than 10% off its size |
| 8 | Sector cap | **25%** of equity (the shared machinery has 40%). A stock without a sector is its own sector |
| 9 | Market filter | none: the rule is to be a second bet, and SPY's 200-day filter is `trend_momentum`'s own bet |
| 10 | Exits and stops | row 5 only. No price stop. A holding is held through earnings |
| 11 | Account | one continuous $100,000 account, judged 2017-05-01 to 2024-12-31, bars from 2016-01-04 |
| 12 | Level | Balanced |

At a normal ATR of 1.2% to 1.8% of the price, row 6 gives names of 5% to 8%, so 12 to 18 names fill the account and
the sleeve holds the lowest part of the fifth, not all of it. That follows from the shared sizing and is not changed.

**Data and its known flaws.** The daily store: raw bars, official closes, SPY total return with dividends; dividends and
spin-offs are credited, delistings closed at their terminal return. Sector labels are today's: a former member counts
as its own sector, so the 25% cap bound less in the past than it would live. Dividends are not in the signal.

## Primary metric

The Pearson correlation of two daily series on the same sessions of the research window: the **active return** of this
rule and that of `trend_momentum` (`gate_v3.active_return`: the net return less SPY total return at the account's own
exposure of the evening before). Both accounts: the same engine, data, costs, fill, level and window.

**Known bias, stated now.** Both rules hold stocks with a beta below 1, so both active returns fall when SPY rises. That
alone raises the correlation. It is part of the question (two books that both lag SPY in a rise are one bet), so the
plain correlation is judged. Beside it, for information only: the correlation after SPY is regressed out of both series,
and the 90% interval of the plain one from the gate's paired bootstrap.

## Rejected when

1. the correlation is **above 0.3**, or
2. **S1 fails** (the active return is not above zero), whatever else holds.

Not rejected is not a pass: a pass also needs S2 to S6 and the final check of decision 16.

## Neighbours (at most five)

Each changes one setting and must have an active return above zero (S6):

- `beta126`: beta over 126 sessions
- `lowest10`: enter and stay in the lowest tenth
- `lowest30`: enter and stay in the lowest three tenths
- `sector40`: the shared 40% sector cap
- `spyfilter`: no new buy while SPY is not above its 200-day average

## Fill model

The decision is made after the close of T. DAY market orders go out at 15:50 ET of T + 1 and fill at that minute's price
(`fill: at_1550`, decision 19), at cost model v2 (`cost_model: v2`), at 1x and at 2x costs; 0x and 3x are reported. A
session without a 15:50 price for a stock fills at the closing print at the continuous venue's cost, and is counted. On
a machine with no minute history at all the run uses the closing print for every order and says `fill: close`: gate v3
then calls the result provisional, never a pass. One simulator: `engine.daily.run_daily` with `SimBroker`.

## Pass marks

The sleeve test of `config/gate_v3.yaml` as committed together with this file, S1 to S6, decision 33 included, and the
two rejection rules above. Nothing here loosens a mark. The benchmark is SPY total return at the rule's own exposure.

**Trials.** Six configurations count (n_trials 1 each): the rule and its five neighbours. Cost runs and the
`trend_momentum` reference count 0. A debugging run on real prices would count 1.

## Power: what 7.7 years can show

- The correlation: 1,931 sessions give a standard error near 0.02 if days were independent, perhaps 0.05 with
  volatility clusters. Above or below 0.3 can be told apart unless the truth lies within about 0.1 of it.
- The active return: the standard error of an information ratio is 0.36. With an assumed tracking error of 7% a year that
  is about 2.5 points a year, so only a true gain near 4 to 5 points a year would show at one chance in ten. S1 is a
  point estimate: a pass of S1 alone is not evidence of skill.

## What was already seen (hindsight)

No run of this rule or of any low-beta portfolio is on record here, and none was made for this file. The author knew
the recorded results of `trend_momentum`, that large growth stocks led the index in most of the window, and the
literature above. That knowledge speaks against the rule, and the rule was not bent to it: no filter, tilt or
risk-adjusted mark was added to help it.

## Amendment 1 (24 Dec 2026, backend-quant, before any run on real prices): after the independent check

An independent validator read the file and the code on made-up data. No run of this rule on real prices exists. The rule, its neighbours and every mark stay.

1. **S4's spread.** Runs that count 0 configurations (costs, fills, reference) no longer log an active-return Sharpe, so
   the spread S4 measures comes from counted configurations only. Near copies of one run would have made that spread
   smaller and S4 easier.

## Amendment 2 (24 Dec 2026, backend-quant, after the first run, before the repeat): one repeat on a corrected store

Written with the first run's result known (`docs/research/engine_audit/2026_12_strategy_tests/`).

1. **Why.** The store's split check had read a late volume correction of 22 December 2026 as a split dispute. Five keys
   (NFLX, AMT, XLU, AKAM@2026-11-05, BRK.B@2026-11-05) were therefore never bought in any year of the first run. The
   fault is in the data check, not in the rule. The corrected check is commit 19fad526; it changes `split_basis_days`
   of these five to 0 and removes the newest sessions from three older disputes, and nothing else in the store.
2. **What is repeated.** The same command, code, window (to 2024-12-31), costs, neighbours and marks, once.
3. **How it counts.** Every run is logged again in the same trial registry.
4. **It cannot rescue the rule.** The rule goes on only if it passes in **both** runs. A rejection or a failed gate in the
   first run stands, whatever the repeat shows. Both results are reported.
