# The two momentum rules on record: a description

**DESCRIPTION ONLY, NEVER SELECTION: nothing here is a test, a verdict or a reason to change a rule.** Window 2017-05-01 to 2024-12-31, 90 monthly decisions, code 079fd321. Standard errors in brackets; a gap of less than two of them is noise, and with this many cells some larger gaps are too.

## How fast the signals fade

Mean rank correlation of the score with the return after it, by number of sessions, before costs.

| Rule | 5 | 10 | 21 | 42 | 63 |
|---|---|---|---|---|---|
| `trend_momentum` | 0.030 (0.022) | 0.010 (0.022) | 0.005 (0.017) | 0.009 (0.020) | 0.014 (0.019) |
| ... top fifth over all, % | 0.06 | 0.14 | 0.03 | 0.10 | 0.14 |
| `mom_12_1_band` | 0.004 (0.030) | -0.001 (0.027) | 0.011 (0.018) | 0.023 (0.023) | 0.020 (0.027) |
| ... top fifth over all, % | -0.19 | -0.07 | -0.04 | 0.10 | 0.13 |

## How alike they are

Rank correlation between the two scores: mean 0.62, from 0.24 to 0.90. They share 51% of their top fifth.

| Year | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|---|---|---|
| Correlation | 0.66 | 0.63 | 0.63 | 0.63 | 0.55 | 0.62 | 0.59 | 0.63 |

## In which markets

Labels are read at the decision's close, and for a session at the close before it. High volatility: SPY's 63-session volatility above 14.1% a year, the median of this window (a line drawn with hindsight). Wide: at least half the stocks are above their 200-session average. Active return: the account's return above the same amount of SPY, % a year.

| Market | Months | `trend_momentum` rank correlation, 21 sessions | `mom_12_1_band` rank correlation, 21 sessions | Sessions | `trend_momentum` active return | `mom_12_1_band` active return |
|---|---|---|---|---|---|---|
| volatility: high | 44 | 0.010 (0.030) | -0.012 (0.031) | 965 | 2.0 (5.1) | 3.2 (5.9) |
| volatility: low | 46 | 0.001 (0.032) | 0.034 (0.034) | 966 | -6.0 (4.7) | 0.5 (5.3) |
| trend: above | 73 | 0.023 (0.024) | 0.022 (0.025) | 1547 | -2.3 (3.9) | 1.3 (4.3) |
| trend: below | 17 | -0.072 (0.050) | -0.034 (0.058) | 384 | -0.7 (7.1) | 4.0 (10.0) |
| breadth: wide | 68 | 0.019 (0.025) | 0.016 (0.026) | 1453 | -3.9 (4.0) | 0.5 (4.5) |
| breadth: narrow | 22 | -0.037 (0.045) | -0.005 (0.048) | 478 | 3.6 (7.0) | 5.8 (8.3) |

## The accounts by year

Return, and in brackets the sum of the daily returns above the same amount of SPY, in %.

| Rule | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|---|---|---|
| `trend_momentum` | 14.8 (+1.7) | -6.6 (-5.6) | 6.4 (-9.8) | 13.8 (+8.1) | 25.5 (+1.8) | -5.2 (+14.2) | 4.2 (-15.0) | 10.8 (-11.0) |
| `mom_12_1_band` | 16.2 (+3.6) | -2.8 (-2.6) | 3.9 (-11.1) | 20.6 (+10.2) | 7.1 (-9.0) | -5.2 (+10.8) | 10.8 (-6.5) | 44.4 (+18.6) |
