# trend_momentum_volcap against trend_momentum

**Rejected**. "Not rejected" means worth more work: it is not a pass and starts nothing.

Engine + SimBroker, cost model v2, fill at_1550, 2017-05-01 to 2024-12-31 (1931 sessions), universe pit. Code e400b0f9, pre-registration 768dbda6ce91.

| Rejection mark | Rejects |
|---|---|
| shortfall not a tenth lower | no |
| interval not below zero | no |
| active return over a point worse | no |
| no better than holding less | yes |

| Rule against parent, 1x costs | Rule | Parent | Change | 90% interval |
|---|---|---|---|---|
| Mean loss of the worst 5% of days | 2.12% | 2.43% | -12.5% (relative) | -15.97% to -9.28% |
| Maximum drawdown | 18.93% | 23.21% | -4.28% | -4.07% to 1.21% |
| Active return a year | -2.26% | -1.71% | -0.56% | -1.74% to 0.56% |
| Active return a year, 2x costs | -2.36% | -1.94% | -0.43% | |
| Turnover a year | 10.07 | 10.03 | x 1.00 | |

Against the parent simply held at 90% (the same average exposure, no timing): worst-5% loss -2.8%, interval -6.67% to 0.75%. The size on top is **no better than simply holding less**.

The size on top cut at 184 of 386 decisions (48%); it kept 89.5% of the parent's dollars on average, 34.5% at the least.

| Run | CAGR | Max drawdown | Sharpe | Average invested | Active return | Turnover | n_trials |
|---|---|---|---|---|---|---|---|
| parent, 1x | 7.49% | 23.21% | 0.55 | 78% | -1.71% | 10.03 | 0 |
| parent, 2x | 7.3% | 22.63% | 0.54 | 78% | -1.94% | 10.05 | 0 |
| rule, 1x | 5.85% | 18.93% | 0.5 | 71% | -2.26% | 10.07 | 1 |
| rule, 2x | 5.81% | 19.58% | 0.49 | 70% | -2.36% | 10.02 | 0 |
| neighbour, cap12 | 5.04% | 16.04% | 0.49 | 62% | -2.50% | 9.32 | 1 |
| neighbour, cap18 | 6.32% | 20.55% | 0.5 | 75% | -1.98% | 10.25 | 1 |
| neighbour, long60 | 6.01% | 22.89% | 0.49 | 72% | -1.97% | 9.76 | 1 |
| reference, equal | 7.0% | 22.36% | 0.5 | 79% | -2.30% | 10.60 | 0 |
| reference, inverse_volatility | 7.81% | 17.75% | 0.57 | 78% | -1.84% | 11.08 | 0 |

The two reference runs hold the parent's stocks and dollars, sized plainly. They are no candidates: nothing may be chosen from them.

| Year | Rule | Parent | SPY at the rule's exposure |
|---|---|---|---|
| 2017 | 14.64% | 13.96% | 12.23% |
| 2018 | -6.11% | -7.77% | -0.10% |
| 2019 | 3.33% | 2.01% | 15.26% |
| 2020 | 9.47% | 17.70% | 1.81% |
| 2021 | 17.60% | 25.03% | 16.88% |
| 2022 | -3.59% | -3.71% | -12.44% |
| 2023 | 2.69% | 5.41% | 20.46% |
| 2024 | 9.10% | 8.57% | 21.38% |

Diagnostics (information only: no mark reads them; research window only)

| Run | Sortino | Calmar | Worst 2.5% of days, mean loss | Sessions to recover from the deepest fall | Longest time below a high (sessions) | Closed positions | Won | Profit factor | Mean / median holding (sessions) |
|---|---|---|---|---|---|---|---|---|---|
| parent, 1x | 0.75 | 0.32 | 2.92% | 136 | 732 | 811 | 50% | 1.47 | 48.3 / 40 |
| parent, 2x | 0.73 | 0.32 | 2.93% | 136 | 732 | 813 | 50% | 1.46 | 48.2 / 40 |
| rule, 1x | 0.67 | 0.31 | 2.56% | 144 | 740 | 831 | 48% | 1.39 | 48.1 / 40 |
| rule, 2x | 0.67 | 0.30 | 2.56% | 145 | 741 | 829 | 48% | 1.40 | 48.3 / 40 |
| neighbour, cap12 | 0.66 | 0.31 | 2.20% | 406 | 740 | 835 | 48% | 1.38 | 48.5 / 40 |
| neighbour, cap18 | 0.68 | 0.31 | 2.76% | 144 | 740 | 825 | 49% | 1.40 | 48.2 / 40 |
| neighbour, long60 | 0.66 | 0.26 | 2.71% | 148 | 744 | 823 | 49% | 1.40 | 48.2 / 40 |
| reference, equal | 0.69 | 0.31 | 3.06% | 115 | 711 | 833 | 50% | 1.40 | 48.4 / 39 |
| reference, inverse_volatility | 0.78 | 0.44 | 2.91% | 58 | 654 | 827 | 49% | 1.47 | 48.4 / 39 |

# Gate v3, sleeve test: trend_momentum_volcap (2017-05-01 to 2024-12-31)

**Verdict: fail, hindsight (Amendment 2 written after the first run)**

Hindsight (decision 18): these amendments came after the first logged run, so they may have been shaped by its results:

- ## Amendment 2 (24 Dec 2026, backend-quant, after the first run, before the repeat): one repeat on a corrected store: committed 2026-12-24T19:19:09Z, after the first logged run (2026-12-24T18:13:14Z)

| Mark | Result | Why |
|---|---|---|
| S1. Return above the same amount of SPY | FAIL | the active return is not above zero |
| S2. The same at doubled costs | FAIL | the active return is not above zero at 2x costs |
| S3. Skill against chance, corrected across rule families | unknown (counts as not met) | no matched random control was supplied |
| S4. Deflated Sharpe against the family's own configurations | FAIL | deflated Sharpe 0.000 is below 0.9 |
| S5. Holds on the point-in-time universe | FAIL | S1 to S4 do not all hold on the point-in-time universe |
| S6. Every neighbour is above zero too | FAIL | cap12: active return -2.50% a year; cap18: active return -1.98% a year; long60: active return -1.97% a year |

- Family: cross_sectional_momentum. Kind: selection (benchmark: SPY, path_matched; cash: Treasury bills on both sides). Mean exposure 71%.
- Active return: -2.26% a year, t -0.78 (Newey-West, 7 lags), 90% bootstrap interval -6.65% to 2.30%; tracking error 8.15%, information ratio -0.28.
- Rule: CAGR 6.48%, max drawdown 17.99%. Benchmark: CAGR 9.24%, max drawdown 15.82%. SPY: CAGR 14.39%, max drawdown 33.78%.
- Alpha against SPY: -1.00% a year, t -0.28; beta 0.46.
- Active return by cost multiple: 1x -2.26%, 2x -2.63%, 3x -3.00%.
- Deflated Sharpe 0.000 against 807 configurations of the family (the whole registry holds 10,951).
- Power: a true information ratio of 0.5 a year would pass this test 0% of the time (N = 807 configurations, the same hurdle; at 0.1: 0%, 0.2: 0%, 0.3: 0%); printed, never judged.

gate_v3.yaml sha256 `9f7c46c8c2a2606e0eb819d40adc96a807f25cc36a623c57679453af03148978`. Generated 2026-12-24T19:52:13.906417Z.

