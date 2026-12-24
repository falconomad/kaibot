# Pre-registration: trend_momentum_ensemble

- **Rule:** `trend_momentum_ensemble`
- **Status:** pre-registered
- **Date:** 2026-12-24
- **Author:** backend-quant
- **Issue:** none (engine audit of December 2026, stage C, candidate 7 of the quantitative assessment, section 8)
- **design_saw_holdout:** true (the three lookbacks come from `trend_momentum` and its neighbours, whose results to
  November 2026 the authors know; the final check on the hold-out is a consistency check)
- **Primary hypothesis:** false
- **Role:** sleeve
- **Kind:** selection
- **Family:** `cross_sectional_momentum` (one more rule in the family: its Bonferroni factor grows by one for every
  later verdict)
- **Candidate pool:** every index member of the day that passes the price and volume filter ($5, $50M 20-day dollar
  volume, point-in-time membership), before the rule's own trend and rank conditions
- **Control:** the exposure-matched random control drawn from the candidate pool, 2,000 runs, seed 90125, each portfolio
  played with the rule's amounts and with amounts that fit its own stocks (decision 33); the lower percentile counts

**Hindsight, stated plainly.** This is not a fresh idea tested on fresh data. All three lookbacks, 60, 90 and 125
sessions, have already been run one by one on this same research window: 4.50%, 8.01% and 6.89% a year (engine, cost
model v2, closing print). The frozen 90 was the best of the three. The parent's other neighbours are known too: 7.85%
(`exit30`), 7.49% (`nofilter`), 7.20% (`risk15`). An average of three known scores will most likely earn something
between their known results. A good return here is therefore **no evidence of skill**. The one thing not known is how
much the result moves when the lookbacks move, and that is the question.

## Hypothesis

Averaging the ranks of three lookbacks removes part of the luck of having picked one. When every lookback is shifted by
the same proportion, the ensemble's yearly return moves less than `trend_momentum`'s does. Expected: a spread of returns
over the neighbours at least a third smaller than the parent's 3.5 points, a return between 5% and 8% a year, and an
active return against SPY at the rule's own exposure of -3 to +1 points a year. A negative active return is likely,
because the parent's is about -1.8.

## Who is on the other side of the trade

As for `trend_momentum`: investors who under-react to slowly arriving news and sell winners too early, and funds that
must sell what has risen. The ensemble adds no new counterparty. It only measures the same trend with less noise.

## Published evidence

- The effect: Jegadeesh and Titman (1993, 2001) and Asness, Moskowitz and Pedersen (2013) find it for formation periods
  from 3 to 12 months. No length is singled out by theory. Cited from memory, not re-read.
- Averaging lookbacks is common practice in trend following for this reason (Hurst, Ooi and Pedersen, *A Century of
  Evidence on Trend-Following Investing*, average three horizons). Cited from memory, not re-read.
- Against it: published anomalies lose about half their return after publication, more in large stocks. The parent
  failed gate v3 here.
- The rule does **not** claim the evidence-based tier: all six marks of the sleeve test are judged.

## Frozen settings

For a decision after the close of session T, for stock s and window n, let y be the natural logs of the last n
split-adjusted closes, x = 0 .. n - 1, b the least-squares slope of y on x and R2 its R-squared:

    score_n(s) = (exp(250 x b) - 1) x R2
    rank_n(s)  = the percentile rank of score_n(s) among the ranked stocks, 0 to 1, the highest score at 1,
                 ties given their average rank
    score(s)   = (rank_60(s) + rank_90(s) + rank_125(s)) / 3

| # | Setting | Value |
|---|---|---|
| 1 | Ranked stocks | the parent's universe of the day (price, volume, point-in-time membership) with **all three** scores. A stock with 90 but not 125 closes is ranked by the parent and not here |
| 2 | Lookbacks | 60, 90 and 125 sessions, equal weight. The parent and its two lookback neighbours; not tuned, but seen |
| 3 | Order | by `score`, best first; ties keep the universe file's order |
| 4 | All else | `trend_momentum` as frozen in docs/prereg/trend_momentum.md: weekly decision (Wednesday), buys from the top 20% while SPY is above its 200-day average, not buyable and sold below the 100-day average or after a 15% day in 90 returns, sold out of the top 20%, resized every second week outside the 10% buffer, equity x 0.1% / ATR(20), 15% a name, 30 names, 40% a sector, 3% cash reserve, no fixed stop, held through earnings |
| 5 | Account and window | one $100,000 account, level Balanced, 100% exposure cap, `engine.daily.run_daily` with `SimBroker`, data from 2016-01-04, research window 2017-05-01 to 2024-12-31. The hold-out is not read |
| 6 | Data | the daily store, point-in-time S&P 500. Known flaws: sector labels are today's; about a fifth of the 15:50 fills may have no minute price and use the closing print; signals leave dividends out |
| 7 | Benchmark | SPY total return at the rule's own exposure, session by session |

A stock's data at session T is used for orders of T + 1 only.

## Neighbours (at most five)

The parent's five, one for one. The two lookback neighbours shift all three windows by the parent's own proportions
(60/90 and 125/90), rounded to whole sessions:

- `short`: windows 40, 60 and 83 (the parent's `reg60`)
- `long`: windows 83, 125 and 174 (the parent's `reg125`)
- `exit30`: sold when out of the top 30%
- `nofilter`: no SPY 200-day filter for buys
- `risk15`: 0.15% ATR risk instead of 0.1%

## Fill model

Cost model v2. Decide after the close of T, near-close DAY market orders at 15:50 ET of T + 1, filled at the 15:50 price
(`execution="at_1550"`, docs/prereg/trend_momentum.md Amendment 31; the closing print where a stock has no 15:50 minute,
counted). The rule also at 2x costs. Stress fill, reported only: the opening print of T + 1 at v2's opening venue (twice
the midday half-spread). Where the store has no 15:50 minutes the script stops, unless told `--fill close`: then every
run, the parent's included, fills at the closing print and the result is provisional, not a verdict. Nothing here may be
changed after a provisional run. A provisional run counts its trials, and the later run at 15:50 counts them again.

## Pass marks

**Primary metric.** The spread of an account's yearly return (CAGR, net, 1x costs, the whole research window) over its
own neighbours: the highest minus the lowest among the rule and its five neighbours. It is compared with the same spread
of `trend_momentum` and its own five neighbours, run in the same script on the same data, costs, fill and code.

**Rejected when** the ensemble's spread is more than two thirds of the parent's (not at least a third smaller), or S1
fails (annualised active return not above zero).

If neither happens, the gate v3 sleeve test of `config/gate_v3.yaml` as committed with this file still decides whether
the rule passes: all of S1 to S6, with S3's lower control and S4 deflated by the family's configurations. Meeting the
primary metric alone means "steadier than the parent", never "better".

Printed beside it and not judged: the spread over the lookbacks alone (rule, `short`, `long` against 90, 60, 125); a 90%
interval of the ratio of the two spreads from paired stationary-bootstrap resamples of the 12 accounts' daily returns
(the gate's block, runs and seed); `evaluation/diagnostics.py` for every run; a table by calendar year.

**Trials.** Eleven (n_trials 1 each): the rule and its five neighbours (6), and the parent's five neighbours at the
15:50 fill, logged under `trend_momentum` (5), because a change of fill model counts (Amendment 31 there, item 5). The
parent's base version at that fill is already counted: 0. Cost and stress runs: 0.

**What 7.7 years can show.** Very little about return. With 1,931 sessions an information ratio has a standard error of
0.36, and the parent's active return one of about 3.4 points a year, so an edge under about 4.3 points a year cannot
clear even an uncorrected one-sided 10%. S1 is a point estimate that a rule with no skill meets about half the time. The
spread is weak too: the gap between two neighbours has an error of about 1.5 to 3 points a year, as large as the 1.2
points this mark asks for, so the mark can be met or missed by luck. Averaging also makes the ensemble's lookback
neighbours more alike by construction. The interval is printed so that nobody reads a narrow spread as proof.

## Amendment 1 (24 Dec 2026, backend-quant, before any run on real prices): after the independent check

An independent validator read the file and the code on made-up data. No run of this rule on real prices exists. The rule, its neighbours and every mark stay.

1. **Nothing is shown early.** The script prints no return or drawdown before the trial rows are in the registry.
2. **S4's spread.** Runs that count 0 configurations (costs, fills, reference) no longer log an active-return Sharpe, so
   the spread S4 measures comes from counted configurations only. Near copies of one run would have made that spread
   smaller and S4 easier.
3. **How easily luck meets the primary metric.** In a toy simulation without any true difference in spread, the mark was
   met by luck about 20% of the time, and 41% to 55% when the ensemble's runs are merely less noisy, which averaging
   three scores makes likely. "Not rejected" is therefore weak evidence, and the report on the result must say so.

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
