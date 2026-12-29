All three lookbacks were already run on this window: a good return here is no evidence of skill, and a narrow spread means steadier, not better.

Costs v2, near-close orders filled at: at_1550. Real 15:50 prices: 0.9931 of fills, 0.9911 of dollars; the rest at the closing print.

**Rejected** (pre-registration: spread at most two thirds of the parent's, and S1).

- Spread of CAGR over the neighbours: 1.73 points against 3.93, ratio 0.44: holds. 90% interval of the ratio: 0.36 to 1.67; at or below the mark in 38% of resamples.
- S1 (active return above zero): fails.
- Not judged, lookbacks alone: 1.73 points against 3.02, ratio 0.57.

| Run | Trials | CAGR | Sharpe | Max drawdown | Invested | Turnover | Cost bp a side |
|---|---|---|---|---|---|---|---|
| rule, 1x | 1 | 7.34% | 0.53 | 20.35% | 79.2% | 9.82 | 3.598 |
| rule, 2x | 0 | 5.9% | 0.45 | 25.23% | 79.1% | 9.89 | 7.054 |
| rule, stress | 0 | 7.38% | 0.53 | 20.46% | 82.0% | 10.02 | 6.98 |
| neighbour, short | 1 | 6.34% | 0.49 | 18.57% | 77.8% | 12.17 | 3.656 |
| neighbour, long | 1 | 8.07% | 0.57 | 17.14% | 79.1% | 8.66 | 3.515 |
| neighbour, exit30 | 1 | 7.0% | 0.51 | 18.76% | 79.4% | 8.66 | 3.524 |
| neighbour, nofilter | 1 | 6.91% | 0.47 | 26.03% | 91.1% | 11.35 | 3.569 |
| neighbour, risk15 | 1 | 6.64% | 0.47 | 23.98% | 79.3% | 9.63 | 3.492 |
| parent, 1x | 0 | 7.49% | 0.55 | 23.21% | 78.4% | 10.03 | 3.626 |
| parent, 2x | 0 | 7.3% | 0.54 | 22.63% | 78.5% | 10.05 | 7.064 |
| parent, reg60 | 1 | 4.47% | 0.37 | 19.88% | 76.9% | 12.76 | 3.698 |
| parent, reg125 | 1 | 6.45% | 0.48 | 25.67% | 78.8% | 9.01 | 3.601 |
| parent, exit30 | 1 | 8.4% | 0.6 | 16.63% | 78.8% | 9.07 | 3.542 |
| parent, nofilter | 1 | 7.78% | 0.52 | 24.88% | 90.4% | 11.51 | 3.596 |
| parent, risk15 | 1 | 6.86% | 0.49 | 26.55% | 78.9% | 10.04 | 3.568 |

Diagnostics (information only: no mark reads them; research window only)

| Run | Sortino | Calmar | Worst 2.5% of days, mean loss | Sessions to recover from the deepest fall | Longest time below a high (sessions) | Closed positions | Won | Profit factor | Mean / median holding (sessions) |
|---|---|---|---|---|---|---|---|---|---|
| rule, 1x | 0.73 | 0.36 | 2.96% | 116 | 541 | 764 | 47% | 1.48 | 50.1 / 40 |
| rule, 2x | 0.61 | 0.23 | 2.97% | 145 | 741 | 767 | 46% | 1.38 | 49.9 / 39 |
| rule, stress | 0.72 | 0.36 | 3.08% | 116 | 712 | 779 | 46% | 1.48 | 50.8 / 40 |
| neighbour, short | 0.66 | 0.34 | 2.95% | 104 | 835 | 1011 | 47% | 1.32 | 36.8 / 30 |
| neighbour, long | 0.77 | 0.47 | 3.04% | 53 | 489 | 682 | 46% | 1.59 | 57.5 / 48 |
| neighbour, exit30 | 0.69 | 0.37 | 3.04% | 58 | 654 | 669 | 48% | 1.47 | 58.4 / 48 |
| neighbour, nofilter | 0.64 | 0.27 | 3.30% | 199 | 573 | 928 | 46% | 1.37 | 48.4 / 39 |
| neighbour, risk15 | 0.64 | 0.28 | 3.14% | 144 | 740 | 541 | 45% | 1.40 | 51.1 / 43 |
| parent, 1x | 0.75 | 0.32 | 2.92% | 136 | 732 | 811 | 50% | 1.47 | 48.3 / 40 |
| parent, 2x | 0.73 | 0.32 | 2.93% | 136 | 732 | 813 | 50% | 1.46 | 48.2 / 40 |
| parent, reg60 | 0.50 | 0.22 | 2.84% | not yet | 835 | 1071 | 48% | 1.21 | 35.1 / 29 |
| parent, reg125 | 0.66 | 0.25 | 2.92% | 148 | 744 | 723 | 46% | 1.43 | 54.6 / 47 |
| parent, exit30 | 0.82 | 0.51 | 2.97% | 242 | 517 | 720 | 49% | 1.54 | 54.0 / 44 |
| parent, nofilter | 0.71 | 0.31 | 3.21% | 114 | 654 | 971 | 48% | 1.39 | 47.1 / 41 |
| parent, risk15 | 0.66 | 0.26 | 3.11% | 143 | 740 | 589 | 49% | 1.38 | 47.6 / 39 |

rule, 1x, by calendar year (information only)

| Year | Sessions | Return | SPY | Above SPY at its exposure | Deepest fall | Invested |
|---|---|---|---|---|---|---|
| 2017 | 170 | 15.33% | 13.78% | 2.43% | 6.5% | 92% |
| 2018 | 251 | -4.63% | -4.46% | -4.31% | 13.0% | 83% |
| 2019 | 252 | 4.81% | 31.13% | -10.41% | 9.0% | 80% |
| 2020 | 253 | 9.80% | 18.49% | 3.96% | 18.1% | 71% |
| 2021 | 252 | 28.03% | 28.62% | 3.40% | 10.2% | 90% |
| 2022 | 251 | -8.95% | -18.17% | 10.66% | 11.0% | 40% |
| 2023 | 250 | 4.04% | 26.19% | -13.20% | 14.0% | 88% |
| 2024 | 252 | 12.07% | 24.89% | -8.48% | 11.7% | 93% |

parent, 1x, by calendar year (information only)

| Year | Sessions | Return | SPY | Above SPY at its exposure | Deepest fall | Invested |
|---|---|---|---|---|---|---|
| 2017 | 170 | 13.96% | 13.78% | 1.85% | 5.8% | 91% |
| 2018 | 251 | -7.77% | -4.46% | -5.89% | 16.2% | 82% |
| 2019 | 252 | 2.01% | 31.13% | -12.23% | 10.0% | 80% |
| 2020 | 253 | 17.70% | 18.49% | 10.22% | 15.7% | 71% |
| 2021 | 252 | 25.03% | 28.62% | 2.01% | 9.1% | 88% |
| 2022 | 251 | -3.71% | -18.17% | 14.37% | 9.9% | 38% |
| 2023 | 250 | 5.41% | 26.19% | -12.68% | 14.7% | 89% |
| 2024 | 252 | 8.57% | 24.89% | -10.74% | 9.9% | 92% |

# Gate v3, sleeve test: trend_momentum_ensemble (2017-05-01 to 2024-12-31)

**Verdict: fail, hindsight (Amendment 2 written after the first run)**

Hindsight (decision 18): these amendments came after the first logged run, so they may have been shaped by its results:

- ## Amendment 2 (24 Dec 2026, backend-quant, after the first run, before the repeat): one repeat on a corrected store: committed 2026-12-24T19:19:09Z, after the first logged run (2026-12-24T18:50:22Z)

| Mark | Result | Why |
|---|---|---|
| S1. Return above the same amount of SPY | FAIL | the active return is not above zero |
| S2. The same at doubled costs | FAIL | the active return is not above zero at 2x costs |
| S3. Skill against chance, corrected across rule families | FAIL | family p 1.0000 is above 0.0077 (Holm, 13 families, level 0.1) |
| S4. Deflated Sharpe against the family's own configurations | FAIL | deflated Sharpe 0.000 is below 0.9 |
| S5. Holds on the point-in-time universe | FAIL | S1 to S4 do not all hold on the point-in-time universe |
| S6. Every neighbour is above zero too | FAIL | short: active return -3.15% a year; long: active return -1.86% a year; exit30: active return -2.68% a year; nofilter: active return -4.59% a year; risk15: active return -3.11% a year |

- Family: cross_sectional_momentum. Kind: selection (benchmark: SPY, path_matched; cash: Treasury bills on both sides). Mean exposure 79%.
- Active return: -2.08% a year, t -0.61 (Newey-West, 7 lags), 90% bootstrap interval -6.71% to 3.33%; tracking error 9.64%, information ratio -0.22.
- Rule: CAGR 7.86%, max drawdown 19.70%. Benchmark: CAGR 10.61%, max drawdown 20.02%. SPY: CAGR 14.39%, max drawdown 33.78%.
- Alpha against SPY: -0.46% a year, t -0.11; beta 0.54.
- Active return by cost multiple: 1x -2.08%, 2x -2.44%, 3x -2.79%.
- Control: percentile 55.1 of 2000 runs, p 0.4488, drew from candidate_pool (the lower of two: weights copied from the rule 64.4, names sized by their own volatility 55.1); family p 1.0000 (10 rules in the family), Holm-adjusted 1.0000 over 13 families; Benjamini-Hochberg-adjusted 1.0000 (reported); drawdown percentile 96.5; the random portfolios are simulated by the research harness (the replay package's multi-day engine), not by the engine with `SimBroker`: a harness number beside the rule's engine run.
- Deflated Sharpe 0.000 against 803 configurations of the family (the whole registry holds 10,941).
- Power: a true information ratio of 0.5 a year would pass this test 0% of the time (N = 803 configurations, the same hurdle; at 0.1: 0%, 0.2: 0%, 0.3: 0%); printed, never judged.

gate_v3.yaml sha256 `9f7c46c8c2a2606e0eb819d40adc96a807f25cc36a623c57679453af03148978`. Generated 2026-12-24T19:44:06.034850Z.
