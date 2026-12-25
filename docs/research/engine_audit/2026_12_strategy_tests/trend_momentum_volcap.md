# trend_momentum_volcap against trend_momentum

**Not rejected**. "Not rejected" means worth more work: it is not a pass and starts nothing.

Engine + SimBroker, cost model v2, fill at_1550, 2017-05-01 to 2024-12-31 (1931 sessions), universe pit. Code 079fd321, pre-registration 27d884ca2fb9.

| Rejection mark | Rejects |
|---|---|
| shortfall not a tenth lower | no |
| interval not below zero | no |
| active return over a point worse | no |
| no better than holding less | no |

| Rule against parent, 1x costs | Rule | Parent | Change | 90% interval |
|---|---|---|---|---|
| Mean loss of the worst 5% of days | 2.12% | 2.44% | -13.0% (relative) | -16.14% to -10.19% |
| Maximum drawdown | 19.92% | 24.05% | -4.13% | -4.38% to 2.11% |
| Active return a year | -2.65% | -2.05% | -0.60% | -1.91% to 0.64% |
| Active return a year, 2x costs | -3.29% | -2.56% | -0.73% | |
| Turnover a year | 10.09 | 10.08 | x 1.00 | |

Against the parent simply held at 90% (the same average exposure, no timing): worst-5% loss -3.2%, interval -6.67% to -0.04%. The timing adds something beyond holding less.

The size on top cut at 183 of 386 decisions (47%); it kept 89.4% of the parent's dollars on average, 34.5% at the least.

| Run | CAGR | Max drawdown | Sharpe | Average invested | Active return | Turnover | n_trials |
|---|---|---|---|---|---|---|---|
| parent, 1x | 7.21% | 24.05% | 0.53 | 79% | -2.05% | 10.08 | 0 |
| parent, 2x | 6.76% | 25.28% | 0.5 | 78% | -2.56% | 10.06 | 0 |
| rule, 1x | 5.41% | 19.92% | 0.46 | 71% | -2.65% | 10.09 | 1 |
| rule, 2x | 4.72% | 21.18% | 0.42 | 71% | -3.29% | 10.16 | 0 |
| neighbour, cap12 | 5.07% | 16.96% | 0.49 | 62% | -2.40% | 9.44 | 1 |
| neighbour, cap18 | 6.23% | 21.61% | 0.49 | 75% | -2.13% | 10.20 | 1 |
| neighbour, long60 | 6.33% | 21.96% | 0.51 | 73% | -2.11% | 9.84 | 1 |
| reference, equal | 7.43% | 22.95% | 0.52 | 79% | -1.88% | 10.58 | 0 |
| reference, inverse_volatility | 7.7% | 19.48% | 0.56 | 78% | -2.08% | 11.12 | 0 |

The two reference runs hold the parent's stocks and dollars, sized plainly. They are no candidates: nothing may be chosen from them.

| Year | Rule | Parent | SPY at the rule's exposure |
|---|---|---|---|
| 2017 | 12.06% | 12.04% | 12.39% |
| 2018 | -6.71% | -9.96% | -0.81% |
| 2019 | 3.02% | 2.78% | 15.33% |
| 2020 | 7.98% | 15.54% | 1.68% |
| 2021 | 17.35% | 26.14% | 17.02% |
| 2022 | -3.60% | -4.07% | -12.40% |
| 2023 | 3.95% | 7.98% | 21.22% |
| 2024 | 9.50% | 8.91% | 21.06% |

Diagnostics (information only: no mark reads them; research window only)

| Run | Sortino | Calmar | Worst 2.5% of days, mean loss | Sessions to recover from the deepest fall | Longest time below a high (sessions) | Closed positions | Won | Profit factor | Mean / median holding (sessions) |
|---|---|---|---|---|---|---|---|---|---|
| parent, 1x | 0.72 | 0.30 | 2.96% | 144 | 740 | 826 | 49% | 1.46 | 47.6 / 40 |
| parent, 2x | 0.69 | 0.27 | 2.94% | 144 | 740 | 819 | 48% | 1.43 | 47.8 / 40 |
| rule, 1x | 0.63 | 0.27 | 2.56% | 145 | 741 | 833 | 48% | 1.37 | 48.1 / 40 |
| rule, 2x | 0.56 | 0.22 | 2.55% | 150 | 746 | 833 | 48% | 1.31 | 48.0 / 40 |
| neighbour, cap12 | 0.67 | 0.30 | 2.19% | 407 | 744 | 844 | 48% | 1.40 | 48.2 / 40 |
| neighbour, cap18 | 0.67 | 0.29 | 2.75% | 144 | 740 | 823 | 49% | 1.41 | 48.1 / 40 |
| neighbour, long60 | 0.70 | 0.29 | 2.68% | 148 | 744 | 827 | 49% | 1.45 | 48.3 / 40 |
| reference, equal | 0.72 | 0.32 | 3.05% | 116 | 712 | 837 | 49% | 1.43 | 48.6 / 40 |
| reference, inverse_volatility | 0.78 | 0.40 | 2.90% | 110 | 706 | 830 | 49% | 1.49 | 48.2 / 40 |

# Gate v3, sleeve test: trend_momentum_volcap (2017-05-01 to 2024-12-31)

**Verdict: fail**

| Mark | Result | Why |
|---|---|---|
| S1. Return above the same amount of SPY | FAIL | the active return is not above zero |
| S2. The same at doubled costs | FAIL | the active return is not above zero at 2x costs |
| S3. Skill against chance, corrected across rule families | unknown (counts as not met) | no matched random control was supplied |
| S4. Deflated Sharpe against the family's own configurations | FAIL | deflated Sharpe 0.000 is below 0.9 |
| S5. Holds on the point-in-time universe | FAIL | S1 to S4 do not all hold on the point-in-time universe |
| S6. Every neighbour is above zero too | FAIL | cap12: active return -2.40% a year; cap18: active return -2.13% a year; long60: active return -2.11% a year |

- Family: cross_sectional_momentum. Kind: selection (benchmark: SPY, path_matched; cash: Treasury bills on both sides). Mean exposure 71%.
- Active return: -2.65% a year, t -0.91 (Newey-West, 7 lags), 90% bootstrap interval -6.94% to 1.84%; tracking error 8.18%, information ratio -0.32.
- Rule: CAGR 6.04%, max drawdown 19.00%. Benchmark: CAGR 9.23%, max drawdown 15.81%. SPY: CAGR 14.39%, max drawdown 33.78%.
- Alpha against SPY: -1.45% a year, t -0.41; beta 0.46.
- Active return by cost multiple: 1x -2.65%, 2x -3.03%, 3x -3.40%.
- Deflated Sharpe 0.000 against 765 configurations of the family (the whole registry holds 10,896).
- Power: a true information ratio of 0.5 a year would pass this test 0% of the time (N = 765 configurations, the same hurdle; at 0.1: 0%, 0.2: 0%, 0.3: 0%); printed, never judged.

gate_v3.yaml sha256 `9f7c46c8c2a2606e0eb819d40adc96a807f25cc36a623c57679453af03148978`. Generated 2026-12-24T18:13:14.016991Z.

