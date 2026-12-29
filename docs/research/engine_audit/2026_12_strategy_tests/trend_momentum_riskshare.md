# trend_momentum_riskshare against trend_momentum

**Rejected**. "Not rejected" means worth more work: it is not a pass and starts nothing.

Engine + SimBroker, cost model v2, fill at_1550, 2017-05-01 to 2024-12-31 (1931 sessions), universe pit. Code 079fd321, pre-registration 66da71548192.

| Rejection mark | Rejects |
|---|---|
| forecast not a tenth better | no |
| no better than the past 60 days | yes |
| turnover over a fifth more | no |

| Rule against parent, 1x costs | Rule | Parent | Change | 90% interval |
|---|---|---|---|---|
| Mean loss of the worst 5% of days | 2.43% | 2.44% | -0.5% (relative) | -1.15% to 0.05% |
| Maximum drawdown | 24.23% | 24.05% | 0.18% | -0.81% to 1.03% |
| Active return a year | -2.45% | -2.05% | -0.40% | -0.83% to 0.03% |
| Active return a year, 2x costs | -2.65% | -2.56% | -0.09% | |
| Turnover a year | 10.14 | 10.08 | x 1.01 | |

Against the parent simply held at 100% (the same average exposure, no timing): worst-5% loss -0.3%, interval -0.89% to 0.31%. The size on top is **no better than simply holding less**.

The size on top cut at 33 of 386 decisions (9%); it kept 99.6% of the parent's dollars on average, 90.6% at the least.

| Forecast of the next 20 sessions' volatility | Mean error (points) | Mean signed error |
|---|---|---|
| shrunk | 4.69 | +0.70 |
| atr sum | 9.52 | +8.84 |
| past 60 days | 3.78 | -0.77 |
| sample | 4.71 | +0.68 |

Improvement of the shrunk matrix over the ATR sum: 50.8%, interval 39.02% to 61.41%, 382 decisions (left out: {'no_holding': 14, 'no_atr': 0, 'no_20_sessions_after': 4, 'short_history': 0}). The ATR sum assumes that every stock moves as one, so that mark is easy; the past 60 days are the harder one. The matrix **adds nothing over the book's own past 60 days**.

| Run | CAGR | Max drawdown | Sharpe | Average invested | Active return | Turnover | n_trials |
|---|---|---|---|---|---|---|---|
| parent, 1x | 7.21% | 24.05% | 0.53 | 79% | -2.05% | 10.08 | 0 |
| parent, 2x | 6.76% | 25.28% | 0.5 | 78% | -2.56% | 10.06 | 0 |
| rule, 1x | 6.79% | 24.23% | 0.51 | 78% | -2.45% | 10.14 | 1 |
| rule, 2x | 6.66% | 24.14% | 0.5 | 78% | -2.65% | 10.16 | 0 |
| neighbour, share150 | 7.41% | 24.27% | 0.54 | 78% | -2.21% | 10.54 | 1 |
| neighbour, share300 | 6.57% | 22.54% | 0.49 | 79% | -2.73% | 10.14 | 1 |
| neighbour, window250 | 6.93% | 24.04% | 0.51 | 78% | -2.40% | 10.13 | 1 |
| reference, equal | 7.43% | 22.95% | 0.52 | 79% | -1.88% | 10.58 | 0 |
| reference, inverse_volatility | 7.7% | 19.48% | 0.56 | 78% | -2.08% | 11.12 | 0 |

The two reference runs hold the parent's stocks and dollars, sized plainly. They are no candidates: nothing may be chosen from them.

| Year | Rule | Parent | SPY at the rule's exposure |
|---|---|---|---|
| 2017 | 11.00% | 12.04% | 12.60% |
| 2018 | -9.92% | -9.96% | -1.56% |
| 2019 | 2.29% | 2.78% | 16.26% |
| 2020 | 15.85% | 15.54% | 5.77% |
| 2021 | 24.77% | 26.14% | 24.02% |
| 2022 | -4.63% | -4.07% | -15.28% |
| 2023 | 7.53% | 7.98% | 22.19% |
| 2024 | 9.11% | 8.91% | 22.31% |

Diagnostics (information only: no mark reads them; research window only)

| Run | Sortino | Calmar | Worst 2.5% of days, mean loss | Sessions to recover from the deepest fall | Longest time below a high (sessions) | Closed positions | Won | Profit factor | Mean / median holding (sessions) |
|---|---|---|---|---|---|---|---|---|---|
| parent, 1x | 0.72 | 0.30 | 2.96% | 144 | 740 | 826 | 49% | 1.46 | 47.6 / 40 |
| parent, 2x | 0.69 | 0.27 | 2.94% | 144 | 740 | 819 | 48% | 1.43 | 47.8 / 40 |
| rule, 1x | 0.69 | 0.28 | 2.93% | 144 | 740 | 820 | 48% | 1.43 | 47.8 / 40 |
| rule, 2x | 0.68 | 0.28 | 2.94% | 144 | 740 | 822 | 48% | 1.42 | 47.8 / 40 |
| neighbour, share150 | 0.74 | 0.31 | 2.92% | 144 | 740 | 826 | 49% | 1.47 | 47.8 / 40 |
| neighbour, share300 | 0.67 | 0.29 | 2.94% | 136 | 732 | 820 | 48% | 1.41 | 47.6 / 40 |
| neighbour, window250 | 0.70 | 0.29 | 2.95% | 144 | 740 | 821 | 48% | 1.44 | 47.9 / 41 |
| reference, equal | 0.72 | 0.32 | 3.05% | 116 | 712 | 837 | 49% | 1.43 | 48.6 / 40 |
| reference, inverse_volatility | 0.78 | 0.40 | 2.90% | 110 | 706 | 830 | 49% | 1.49 | 48.2 / 40 |

# Gate v3, sleeve test: trend_momentum_riskshare (2017-05-01 to 2024-12-31)

**Verdict: fail**

| Mark | Result | Why |
|---|---|---|
| S1. Return above the same amount of SPY | FAIL | the active return is not above zero |
| S2. The same at doubled costs | FAIL | the active return is not above zero at 2x costs |
| S3. Skill against chance, corrected across rule families | unknown (counts as not met) | no matched random control was supplied |
| S4. Deflated Sharpe against the family's own configurations | FAIL | deflated Sharpe 0.000 is below 0.9 |
| S5. Holds on the point-in-time universe | FAIL | S1 to S4 do not all hold on the point-in-time universe |
| S6. Every neighbour is above zero too | FAIL | share150: active return -2.21% a year; share300: active return -2.73% a year; window250: active return -2.40% a year |

- Family: cross_sectional_momentum. Kind: selection (benchmark: SPY, path_matched; cash: Treasury bills on both sides). Mean exposure 78%.
- Active return: -2.45% a year, t -0.73 (Newey-West, 7 lags), 90% bootstrap interval -7.28% to 2.85%; tracking error 9.41%, information ratio -0.26.
- Rule: CAGR 7.32%, max drawdown 23.54%. Benchmark: CAGR 10.44%, max drawdown 18.23%. SPY: CAGR 14.39%, max drawdown 33.78%.
- Alpha against SPY: -0.90% a year, t -0.22; beta 0.53.
- Active return by cost multiple: 1x -2.45%, 2x -2.82%, 3x -3.19%.
- Deflated Sharpe 0.000 against 769 configurations of the family (the whole registry holds 10,906).
- Power: a true information ratio of 0.5 a year would pass this test 0% of the time (N = 769 configurations, the same hurdle; at 0.1: 0%, 0.2: 0%, 0.3: 0%); printed, never judged.

gate_v3.yaml sha256 `9f7c46c8c2a2606e0eb819d40adc96a807f25cc36a623c57679453af03148978`. Generated 2026-12-24T18:21:06.982930Z.

