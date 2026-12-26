All three lookbacks were already run on this window: a good return here is no evidence of skill, and a narrow spread means steadier, not better.

Costs v2, near-close orders filled at: at_1550. Real 15:50 prices: 0.9925 of fills, 0.9911 of dollars; the rest at the closing print.

**Rejected** (pre-registration: spread at most two thirds of the parent's, and S1).

- Spread of CAGR over the neighbours: 3.06 points against 2.44, ratio 1.25: missed. 90% interval of the ratio: 0.40 to 2.08; at or below the mark in 21% of resamples.
- S1 (active return above zero): fails.
- Not judged, lookbacks alone: 3.06 points against 2.40, ratio 1.27.

| Run | Trials | CAGR | Sharpe | Max drawdown | Invested | Turnover | Cost bp a side |
|---|---|---|---|---|---|---|---|
| rule, 1x | 1 | 7.01% | 0.51 | 24.01% | 79.2% | 9.86 | 3.584 |
| rule, 2x | 0 | 6.67% | 0.49 | 22.97% | 79.3% | 9.84 | 7.096 |
| rule, stress | 0 | 6.69% | 0.49 | 22.92% | 82.0% | 10.10 | 7.001 |
| neighbour, short | 1 | 6.02% | 0.47 | 17.7% | 77.9% | 12.22 | 3.672 |
| neighbour, long | 1 | 9.08% | 0.63 | 16.4% | 79.0% | 8.50 | 3.525 |
| neighbour, exit30 | 1 | 7.24% | 0.53 | 19.51% | 79.4% | 8.70 | 3.548 |
| neighbour, nofilter | 1 | 6.76% | 0.46 | 28.76% | 91.0% | 11.38 | 3.586 |
| neighbour, risk15 | 1 | 7.22% | 0.5 | 27.92% | 79.3% | 9.65 | 3.533 |
| parent, 1x | 0 | 7.21% | 0.53 | 24.05% | 78.5% | 10.08 | 3.615 |
| parent, 2x | 0 | 6.76% | 0.5 | 25.28% | 78.5% | 10.06 | 7.076 |
| parent, reg60 | 1 | 4.8% | 0.39 | 20.92% | 77.1% | 12.74 | 3.716 |
| parent, reg125 | 1 | 5.56% | 0.43 | 26.79% | 78.8% | 9.10 | 3.597 |
| parent, exit30 | 1 | 7.25% | 0.53 | 20.64% | 78.9% | 9.14 | 3.588 |
| parent, nofilter | 1 | 6.43% | 0.45 | 30.12% | 90.5% | 11.67 | 3.599 |
| parent, risk15 | 1 | 6.93% | 0.49 | 28.95% | 78.9% | 9.97 | 3.597 |

Diagnostics (information only: no mark reads them; research window only)

| Run | Sortino | Calmar | Worst 2.5% of days, mean loss | Sessions to recover from the deepest fall | Longest time below a high (sessions) | Closed positions | Won | Profit factor | Mean / median holding (sessions) |
|---|---|---|---|---|---|---|---|---|---|
| rule, 1x | 0.70 | 0.29 | 2.98% | 144 | 740 | 770 | 48% | 1.46 | 49.9 / 40 |
| rule, 2x | 0.67 | 0.29 | 2.94% | 144 | 740 | 766 | 47% | 1.43 | 50.2 / 40 |
| rule, stress | 0.66 | 0.29 | 3.07% | 144 | 740 | 780 | 46% | 1.42 | 50.4 / 40 |
| neighbour, short | 0.64 | 0.34 | 2.93% | 88 | 835 | 1010 | 47% | 1.31 | 36.8 / 30 |
| neighbour, long | 0.86 | 0.55 | 3.00% | 53 | 463 | 668 | 47% | 1.71 | 58.3 / 49 |
| neighbour, exit30 | 0.72 | 0.37 | 2.99% | 116 | 712 | 666 | 49% | 1.53 | 58.2 / 47 |
| neighbour, nofilter | 0.63 | 0.23 | 3.32% | 200 | 740 | 939 | 46% | 1.36 | 47.7 / 39 |
| neighbour, risk15 | 0.68 | 0.26 | 3.20% | 148 | 744 | 546 | 47% | 1.47 | 50.2 / 40 |
| parent, 1x | 0.72 | 0.30 | 2.96% | 144 | 740 | 826 | 49% | 1.46 | 47.6 / 40 |
| parent, 2x | 0.69 | 0.27 | 2.94% | 144 | 740 | 819 | 48% | 1.43 | 47.8 / 40 |
| parent, reg60 | 0.53 | 0.23 | 2.87% | not yet | 835 | 1064 | 47% | 1.23 | 35.1 / 29 |
| parent, reg125 | 0.58 | 0.21 | 2.96% | 170 | 766 | 729 | 46% | 1.35 | 54.5 / 44 |
| parent, exit30 | 0.72 | 0.35 | 2.97% | 141 | 737 | 729 | 47% | 1.47 | 54.1 / 45 |
| parent, nofilter | 0.61 | 0.21 | 3.27% | 200 | 740 | 992 | 47% | 1.33 | 46.4 / 39 |
| parent, risk15 | 0.67 | 0.24 | 3.16% | 144 | 741 | 595 | 47% | 1.39 | 47.8 / 39 |

rule, 1x, by calendar year (information only)

| Year | Sessions | Return | SPY | Above SPY at its exposure | Deepest fall | Invested |
|---|---|---|---|---|---|---|
| 2017 | 170 | 16.27% | 13.78% | 3.58% | 6.5% | 92% |
| 2018 | 251 | -8.80% | -4.46% | -8.00% | 15.7% | 84% |
| 2019 | 252 | 5.17% | 31.13% | -9.20% | 8.5% | 80% |
| 2020 | 253 | 8.63% | 18.49% | 3.96% | 18.8% | 71% |
| 2021 | 252 | 28.21% | 28.62% | 4.09% | 9.9% | 90% |
| 2022 | 251 | -8.20% | -18.17% | 11.01% | 10.7% | 40% |
| 2023 | 250 | 5.39% | 26.19% | -12.15% | 13.5% | 88% |
| 2024 | 252 | 11.80% | 24.89% | -8.90% | 11.0% | 93% |

parent, 1x, by calendar year (information only)

| Year | Sessions | Return | SPY | Above SPY at its exposure | Deepest fall | Invested |
|---|---|---|---|---|---|---|
| 2017 | 170 | 12.04% | 13.78% | -0.01% | 6.0% | 91% |
| 2018 | 251 | -9.96% | -4.46% | -8.10% | 17.5% | 83% |
| 2019 | 252 | 2.78% | 31.13% | -11.50% | 11.2% | 80% |
| 2020 | 253 | 15.54% | 18.49% | 9.24% | 15.7% | 71% |
| 2021 | 252 | 26.14% | 28.62% | 2.70% | 8.9% | 89% |
| 2022 | 251 | -4.07% | -18.17% | 14.16% | 9.9% | 38% |
| 2023 | 250 | 7.98% | 26.19% | -11.56% | 11.5% | 88% |
| 2024 | 252 | 8.91% | 24.89% | -10.68% | 9.9% | 92% |

# Gate v3, sleeve test: trend_momentum_ensemble (2017-05-01 to 2024-12-31)

**Verdict: fail**

| Mark | Result | Why |
|---|---|---|
| S1. Return above the same amount of SPY | FAIL | the active return is not above zero |
| S2. The same at doubled costs | FAIL | the active return is not above zero at 2x costs |
| S3. Skill against chance, corrected across rule families | FAIL | family p 1.0000 is above 0.0077 (Holm, 13 families, level 0.1) |
| S4. Deflated Sharpe against the family's own configurations | FAIL | deflated Sharpe 0.000 is below 0.9 |
| S5. Holds on the point-in-time universe | FAIL | S1 to S4 do not all hold on the point-in-time universe |
| S6. Every neighbour is above zero too | FAIL | short: active return -3.56% a year; long: active return -1.07% a year; exit30: active return -2.40% a year; nofilter: active return -4.32% a year; risk15: active return -1.89% a year |

- Family: cross_sectional_momentum. Kind: selection (benchmark: SPY, path_matched; cash: Treasury bills on both sides). Mean exposure 79%.
- Active return: -2.04% a year, t -0.60 (Newey-West, 7 lags), 90% bootstrap interval -6.56% to 3.18%; tracking error 9.61%, information ratio -0.21.
- Rule: CAGR 7.52%, max drawdown 23.33%. Benchmark: CAGR 10.21%, max drawdown 19.66%. SPY: CAGR 14.39%, max drawdown 33.78%.
- Alpha against SPY: -0.85% a year, t -0.21; beta 0.55.
- Active return by cost multiple: 1x -2.04%, 2x -2.39%, 3x -2.75%.
- Control: percentile 62.8 of 2000 runs, p 0.3718, drew from candidate_pool (the lower of two: weights copied from the rule 70.9, names sized by their own volatility 62.8); family p 1.0000 (10 rules in the family), Holm-adjusted 1.0000 over 13 families; Benjamini-Hochberg-adjusted 1.0000 (reported); drawdown percentile 74.5; the random portfolios are simulated by the research harness (the replay package's multi-day engine), not by the engine with `SimBroker`: a harness number beside the rule's engine run.
- Deflated Sharpe 0.000 against 786 configurations of the family (the whole registry holds 10,923).
- Power: a true information ratio of 0.5 a year would pass this test 0% of the time (N = 786 configurations, the same hurdle; at 0.1: 0%, 0.2: 0%, 0.3: 0%); printed, never judged.

gate_v3.yaml sha256 `9f7c46c8c2a2606e0eb819d40adc96a807f25cc36a623c57679453af03148978`. Generated 2026-12-24T18:50:22.860797Z.
