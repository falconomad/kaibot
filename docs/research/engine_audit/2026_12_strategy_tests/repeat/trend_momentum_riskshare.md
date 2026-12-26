# trend_momentum_riskshare against trend_momentum

**Rejected**. "Not rejected" means worth more work: it is not a pass and starts nothing.

Engine + SimBroker, cost model v2, fill at_1550, 2017-05-01 to 2024-12-31 (1931 sessions), universe pit. Code e400b0f9, pre-registration a9c79c03892a.

| Rejection mark | Rejects |
|---|---|
| forecast not a tenth better | no |
| no better than the past 60 days | yes |
| turnover over a fifth more | no |

| Rule against parent, 1x costs | Rule | Parent | Change | 90% interval |
|---|---|---|---|---|
| Mean loss of the worst 5% of days | 2.45% | 2.43% | 1.2% (relative) | 0.06% to 2.19% |
| Maximum drawdown | 23.81% | 23.21% | 0.60% | -2.85% to 2.34% |
| Active return a year | -1.47% | -1.71% | 0.24% | -0.67% to 1.17% |
| Active return a year, 2x costs | -1.89% | -1.94% | 0.05% | |
| Turnover a year | 10.02 | 10.03 | x 1.00 | |

Against the parent simply held at 100% (the same average exposure, no timing): worst-5% loss 1.4%, interval 0.23% to 2.35%. The size on top is **no better than simply holding less**.

The size on top cut at 37 of 376 decisions (10%); it kept 99.6% of the parent's dollars on average, 90.6% at the least.

| Forecast of the next 20 sessions' volatility | Mean error (points) | Mean signed error |
|---|---|---|
| shrunk | 4.66 | +0.81 |
| atr sum | 9.65 | +9.17 |
| past 60 days | 3.74 | -0.71 |
| sample | 4.67 | +0.79 |

Improvement of the shrunk matrix over the ATR sum: 51.7%, interval 39.29% to 62.76%, 372 decisions (left out: {'no_holding': 24, 'no_atr': 0, 'no_20_sessions_after': 4, 'short_history': 0}). The ATR sum assumes that every stock moves as one, so that mark is easy; the past 60 days are the harder one. The matrix **adds nothing over the book's own past 60 days**.

| Run | CAGR | Max drawdown | Sharpe | Average invested | Active return | Turnover | n_trials |
|---|---|---|---|---|---|---|---|
| parent, 1x | 7.49% | 23.21% | 0.55 | 78% | -1.71% | 10.03 | 0 |
| parent, 2x | 7.3% | 22.63% | 0.54 | 78% | -1.94% | 10.05 | 0 |
| rule, 1x | 7.89% | 23.81% | 0.57 | 78% | -1.47% | 10.02 | 1 |
| rule, 2x | 7.36% | 22.81% | 0.54 | 78% | -1.89% | 10.07 | 0 |
| neighbour, share150 | 7.68% | 20.76% | 0.56 | 78% | -1.46% | 10.56 | 1 |
| neighbour, share300 | 7.65% | 23.4% | 0.56 | 79% | -1.64% | 9.97 | 1 |
| neighbour, window250 | 7.37% | 24.31% | 0.54 | 78% | -1.85% | 10.09 | 1 |
| reference, equal | 7.0% | 22.36% | 0.5 | 79% | -2.30% | 10.60 | 0 |
| reference, inverse_volatility | 7.81% | 17.75% | 0.57 | 78% | -1.84% | 11.08 | 0 |

The two reference runs hold the parent's stocks and dollars, sized plainly. They are no candidates: nothing may be chosen from them.

| Year | Rule | Parent | SPY at the rule's exposure |
|---|---|---|---|
| 2017 | 15.75% | 13.96% | 12.35% |
| 2018 | -9.08% | -7.77% | -1.87% |
| 2019 | 4.55% | 2.01% | 16.59% |
| 2020 | 13.67% | 17.70% | 5.98% |
| 2021 | 27.65% | 25.03% | 24.19% |
| 2022 | -4.08% | -3.71% | -15.10% |
| 2023 | 7.17% | 5.41% | 21.35% |
| 2024 | 9.00% | 8.57% | 23.15% |

Diagnostics (information only: no mark reads them; research window only)

| Run | Sortino | Calmar | Worst 2.5% of days, mean loss | Sessions to recover from the deepest fall | Longest time below a high (sessions) | Closed positions | Won | Profit factor | Mean / median holding (sessions) |
|---|---|---|---|---|---|---|---|---|---|
| parent, 1x | 0.75 | 0.32 | 2.92% | 136 | 732 | 811 | 50% | 1.47 | 48.3 / 40 |
| parent, 2x | 0.73 | 0.32 | 2.93% | 136 | 732 | 813 | 50% | 1.46 | 48.2 / 40 |
| rule, 1x | 0.78 | 0.33 | 2.95% | 141 | 737 | 818 | 50% | 1.50 | 47.8 / 40 |
| rule, 2x | 0.74 | 0.32 | 2.94% | 116 | 712 | 815 | 49% | 1.46 | 48.2 / 40 |
| neighbour, share150 | 0.77 | 0.37 | 2.92% | 115 | 711 | 825 | 49% | 1.46 | 48.0 / 40 |
| neighbour, share300 | 0.76 | 0.33 | 2.93% | 141 | 737 | 814 | 49% | 1.47 | 48.2 / 40 |
| neighbour, window250 | 0.74 | 0.30 | 2.95% | 143 | 739 | 819 | 49% | 1.46 | 48.0 / 40 |
| reference, equal | 0.69 | 0.31 | 3.06% | 115 | 711 | 833 | 50% | 1.40 | 48.4 / 39 |
| reference, inverse_volatility | 0.78 | 0.44 | 2.91% | 58 | 654 | 827 | 49% | 1.47 | 48.4 / 39 |

# Gate v3, sleeve test: trend_momentum_riskshare (2017-05-01 to 2024-12-31)

**Verdict: fail, hindsight (Amendment 2 written after the first run)**

Hindsight (decision 18): these amendments came after the first logged run, so they may have been shaped by its results:

- ## Amendment 2 (24 Dec 2026, backend-quant, after the first run, before the repeat): one repeat on a corrected store: committed 2026-12-24T19:19:09Z, after the first logged run (2026-12-24T18:21:06Z)

| Mark | Result | Why |
|---|---|---|
| S1. Return above the same amount of SPY | FAIL | the active return is not above zero |
| S2. The same at doubled costs | FAIL | the active return is not above zero at 2x costs |
| S3. Skill against chance, corrected across rule families | unknown (counts as not met) | no matched random control was supplied |
| S4. Deflated Sharpe against the family's own configurations | FAIL | deflated Sharpe 0.000 is below 0.9 |
| S5. Holds on the point-in-time universe | FAIL | S1 to S4 do not all hold on the point-in-time universe |
| S6. Every neighbour is above zero too | FAIL | share150: active return -1.46% a year; share300: active return -1.64% a year; window250: active return -1.85% a year |

- Family: cross_sectional_momentum. Kind: selection (benchmark: SPY, path_matched; cash: Treasury bills on both sides). Mean exposure 78%.
- Active return: -1.47% a year, t -0.44 (Newey-West, 7 lags), 90% bootstrap interval -6.28% to 3.78%; tracking error 9.43%, information ratio -0.16.
- Rule: CAGR 8.42%, max drawdown 23.11%. Benchmark: CAGR 10.48%, max drawdown 18.61%. SPY: CAGR 14.39%, max drawdown 33.78%.
- Alpha against SPY: 0.06% a year, t 0.01; beta 0.54.
- Active return by cost multiple: 1x -1.47%, 2x -1.83%, 3x -2.20%.
- Deflated Sharpe 0.000 against 811 configurations of the family (the whole registry holds 10,955).
- Power: a true information ratio of 0.5 a year would pass this test 0% of the time (N = 811 configurations, the same hurdle; at 0.1: 0%, 0.2: 0%, 0.3: 0%); printed, never judged.

gate_v3.yaml sha256 `9f7c46c8c2a2606e0eb819d40adc96a807f25cc36a623c57679453af03148978`. Generated 2026-12-24T20:00:27.303112Z.

