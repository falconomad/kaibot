# Pre-registration: trend_momentum_riskshare

- **Rule:** `trend_momentum_riskshare`
- **Status:** pre-registered
- **Date:** 2026-12-24
- **Author:** backend-quant
- **Issue:** engine audit December 2026, A1 section 8, candidate 3
- **Role:** sleeve
- **Kind:** selection
- **Family:** `cross_sectional_momentum` (one more rule in the family: its Bonferroni factor grows by one for every later verdict)
- **Candidate pool:** as `trend_momentum`: every index member of the day that passes its price and volume filter ($5, $50M 20-day dollar volume, point-in-time membership), before the trend and rank conditions
- **Tier:** full (decision 16)
- **Control:** the exposure-matched random control of gate v3 from the candidate pool, seed 2603. Not run with the first run (see "Pass marks"), so S3 is unknown there
- **design_saw_holdout:** true. The parent's design knew its result to November 2026; the settings below are round numbers
  that owe nothing to any run
- **Primary hypothesis:** false

Committed before any code of this rule and before any run. Changed only by appending dated "## Amendment n" sections.

## Hypothesis

`trend_momentum` gives every stock the same risk on its own and ignores that its stocks move together. A covariance
matrix of the holdings forecasts the book's volatility better than the sum of the single risks, and cutting the few
stocks that carry more than twice an equal share of the book's risk keeps the book closer to that forecast. Freed money
stays in cash. The rule can only hold less than its parent, never more, and picks no other stock.

Expected: the forecast error at least 10% smaller than the ATR sum's; turnover about as the parent's; return and
drawdown nearly the parent's, because few stocks will be above the line in a week, and in many weeks none. **No claim is
made that the rule earns more than SPY or than its parent.**

## Who is on the other side of the trade

As for `trend_momentum` (docs/prereg/trend_momentum.md section 1). The cut changes how much is held, not from whom.

## Published evidence

Quoted from memory, not re-read for this file:
- Ledoit and Wolf (2004), "Honey, I shrunk the sample covariance matrix": shrinking towards constant correlation gives
  better risk forecasts for stock portfolios than the sample matrix.
- Maillard, Roncalli and Teiletche (2010): risk contributions, w(i) (S w)(i) / w'Sw, add up to one and are the natural
  measure of who carries the book's risk.
- Against it: with 30 stocks and 120 days the sample matrix is already well conditioned, so shrinkage will matter
  little; and DeMiguel, Garlappi and Uppal (2009): plain equal weights are hard to beat.

## Frozen settings

Notation: a decision is made after the close of session k for orders in session i = k + 1. E is this account's equity
marked at the close of k, p(s) the price of stock s at that close in the shares of session i.

| # | Setting | Value |
|---|---|---|
| 1 | Signal, universe, filters, entry, exit, decision days, sizing before the cut | `trend_momentum` as frozen in docs/prereg/trend_momentum.md with its amendments to 24 Dec 2026, code `strategies/momentum.TrendMomentum()` and `engine/daily.momentum_builder`, Balanced, 100% exposure cap. **Unchanged** |
| 2 | The parent's book U | as docs/prereg/trend_momentum_volcap.md rows 2 and 3: the whole shares the parent's builder gives on this account's equity, carried from one decision to the next as the parent would hold them |
| 3 | Returns | the last 120 close-to-close returns up to the close of k of the N stocks with U(s) of 1 or more, on split-adjusted closes without dividends. A missing return is the mean of the other stocks of the book that session; the share of filled cells is reported |
| 4 | Covariance S | Ledoit-Wolf (2004) shrinkage towards **constant correlation**. X = the 120 x N returns less their column means; sample matrix C = X'X / 120; target F: the same variances, every correlation equal to the average sample correlation; S = d F + (1 - d) C, d = min(1, max(0, (pi - rho) / gamma / 120)) with the paper's estimators pi, rho and gamma. No setting is fitted. N = 1: S = C |
| 5 | Risk share | w(s) = U(s) p(s) / E; share(s) = w(s) (S w)(s) / (w'S w) |
| 6 | The cut | every stock with share(s) above 2 / N has its weight multiplied by the square root of (2 / N) / share(s), all at once; the shares are computed again; repeated until none is above 2 / N by more than one part in 1,000, at most 200 times. N stays the number of stocks in U. With N of 2 or less nothing is cut. Nothing is ever raised |
| 7 | Target | for every s: min(U(s), max(1, floor(cut weight / w(s) x U(s)))) shares. Sales the parent makes are made in full. With fewer than 120 past sessions nothing is cut (counted) |
| 8 | How often | at every decision of the parent (weekly), exactly, without a buffer of its own. Between decisions nothing changes |
| 9 | Order of the orders | the parent's: sales, then reductions, then increases and purchases, best first |
| 10 | Orders, account, window | near-close DAY market orders at 15:50 ET of session i; one continuous $100,000 account through `engine.daily.run_daily` with `SimBroker`; data from 2016-01-04; judged 2017-05-01 to 2024-12-31; point-in-time store. The hold-out is not read |

## Neighbours (at most five)

One setting each:

- `share150`: cut above 1.5 / N instead of 2 / N
- `share300`: cut above 3 / N
- `window250`: 250 past returns instead of 120

## Data and its known flaws

As docs/prereg/trend_momentum_volcap.md: the daily store, point-in-time members, dead companies included; no sector
label for a former member; a missing close carried at most 5 sessions; no dividends in the returns of row 3.

## Fill model

As docs/prereg/trend_momentum_volcap.md: judged at 1x **cost model v2** with each order filled at the **15:50 price**
(`cost_model: v2`, `fill: at_1550`), the same at 2x; a stock and session without a 15:50 minute at the closing print; on
a machine without any minute history everything at the closing print, labelled, and "not rejected" is then provisional.
The parent always runs with the same fills, costs and data.

## Benchmark and primary metric

- Benchmark of returns: SPY total return at the account's own exposure, session by session (gate v3's active return).
- Primary metric: the **forecast error**, on this rule's own account. For every decision with at least one holding after
  it and 20 sessions after the fill session i, all inside the research window:
  - realised: the sample standard deviation of the account's daily net returns in sessions i + 1 .. i + 20, times the
    square root of 252;
  - forecast A (this rule): the square root of 252 x w'S w, with the weights w after the cut;
  - forecast B (the ATR sum): the sum over the same holdings of w(s) x ATR(20)(s) / p(s) / 1.4, times the square root of
    252. The 1.4 turns an average range into a standard deviation, as A1 section 6 does. Adding up means "all
    correlations 1". A decision with a holding that has no ATR(20) is left out of both, counted;
  - error = the mean over decisions of |forecast - realised|; improvement = 1 - error(A) / error(B).
- Interval, printed and not judged: the **stationary bootstrap** (`mtm.stationary_indices`) over decisions in time
  order, both errors resampled with the same rows, mean block **8 decisions** (twice the overlap of the 20-session
  windows), **2,000 draws, seed 16**, 90% two-sided.
- Turnover: dollars traded a year, both sides, over mean equity.

## Pass marks

**Rejected when any one holds** (A1 section 8, row 3; judged at 1x):

1. the improvement over the ATR sum is below 10%;
2. turnover is more than 20% above the parent's in the same run.

And one mark added here, stricter than A1: **"no effect"** when fewer than 5% of the decisions cut any stock. The rule
is then its parent under another name and is not kept, whatever mark 1 says.

Otherwise "not rejected", which means only: worth more work. It is not a pass and starts nothing.

**Mark 1 is easy, and the report must say so.** The ATR sum assumes that all stocks move as one, so it is too high by
construction, and it is judged only because A1 fixed it. Printed beside it, not judged: the same error for (a) the
60-day volatility of the book's own past (volcap's row 4 with 60 days), (b) the sample matrix without shrinkage, and
(c) the average signed error of every forecast. If S does not beat (a), the covariance matrix has added nothing over a
one-line calculation, and the report must say that.

Mark 1 also tests the forecast, not the benefit of the cut. The paired changes of expected shortfall, maximum drawdown
and active return against the parent are printed with the interval of the volcap file (stationary bootstrap, mean block
20 sessions, 2,000 draws, seed 16), not judged. So are the marks of config/gate_v3.yaml as a sleeve; the random control
(S3) is not in the first run, so its verdict can be at best "incomplete". To trade, the rule would have to pass gate v3
in full, with a control, like any other.

**Trials.** Four configurations count (n_trials 1): the rule and its three neighbours. The parent, the 2x costs and the
reference table (docs/prereg/trend_momentum_volcap.md) count 0. No setting is chosen from the neighbours.

## Power

About 395 weekly decisions, but their 20-session windows overlap: about 95 separate ones. A standard deviation from 20
days is itself off by about 16% (1 / the square root of 2 x 19), so even a perfect forecast has an error of about 2
points at 15% volatility. A difference of 10% between two *good* forecasts is therefore at the edge of what this window
can show; the difference to the ATR sum is likely far larger than that. The return effect of a few small cuts a year
cannot be shown at all: any yearly difference below about 1 point is noise.

## Seen before (hindsight)

Known to the author: the parent's research-window results as listed in the volcap file, and A1 section 6, which
showed on **synthetic** stocks that 30 equal-risk names carry about 3 independent bets and that book volatility doubles
from correlation 0.3 to 0.8. Not known: any risk share, covariance or forecast error of the real book.

## Amendment 1 (24 Dec 2026, backend-quant, before any run on real prices): after the independent check

An independent validator read the file and the code on made-up data. No run of this rule on real prices exists. The rule and its neighbours stay. One mark is added; none is loosened.

1. **A third rejection mark.** On made-up stocks even a constant forecast of 15% beat the ATR sum by 34% to 85%, so mark
   1 can hardly fail. The rule is therefore also rejected when the mean error of the shrunk matrix is not below that of
   the book's own past 60 days (forecast (a) above, until now only printed).
2. **"No effect", counted strictly.** The 5% is the share of **all** weekly decisions (also those without holdings) at
   which at least one stock was bought or held in fewer whole shares than the parent's book asks for. A cut that rounds
   to no share is no effect.
3. **S4's spread.** Runs that count 0 configurations (costs, fills, reference) no longer log an active-return Sharpe, so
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
