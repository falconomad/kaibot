# low_beta_sleeve

**Rejected: S1 fails: no return above SPY at its own exposure.** Gate v3: fail.

Correlation of active returns with `trend_momentum`: **0.035** (90% interval -0.062 to 0.136; at most 0.3). With SPY taken out of both, for information: 0.022.

# Gate v3, sleeve test: low_beta_sleeve (2017-05-01 to 2024-12-31)

**Verdict: fail**

| Mark | Result | Why |
|---|---|---|
| S1. Return above the same amount of SPY | FAIL | the active return is not above zero |
| S2. The same at doubled costs | FAIL | the active return is not above zero at 2x costs |
| S3. Skill against chance, corrected across rule families | unknown (counts as not met) | the control's committed exposure is off by up to 8.43 pts, more than 2 |
| S4. Deflated Sharpe against the family's own configurations | FAIL | deflated Sharpe 0.002 is below 0.9 |
| S5. Holds on the point-in-time universe | FAIL | S1 to S4 do not all hold on the point-in-time universe |
| S6. Every neighbour is above zero too | FAIL | beta126: active return -9.83% a year; lowest10: active return -9.33% a year; lowest30: active return -8.69% a year; sector40: active return -8.23% a year; spyfilter: active return -8.41% a year |

- Family: low_beta. Kind: selection (benchmark: SPY, path_matched; cash: Treasury bills on both sides). Mean exposure 95%.
- Active return: -9.03% a year, t -1.66 (Newey-West, 7 lags), 90% bootstrap interval -17.19% to -1.31%; tracking error 15.89%, information ratio -0.57.
- Rule: CAGR 3.24%, max drawdown 32.81%. Benchmark: CAGR 12.72%, max drawdown 32.90%. SPY: CAGR 14.39%, max drawdown 33.78%.
- Alpha against SPY: -3.76% a year, t -0.78; beta 0.46.
- Active return by cost multiple: 1x -9.03%, 2x -9.09%, 3x -9.15%.
- Control: percentile 0.6 of 2000 runs, p 0.9940, drew from candidate_pool (the lower of two: weights copied from the rule 0.9, names sized by their own volatility 0.6); drawdown percentile 91.8; the random portfolios are simulated by the research harness (the replay package's multi-day engine), not by the engine with `SimBroker`: a harness number beside the rule's engine run.
- Deflated Sharpe 0.002 against 6 configurations of the family (the whole registry holds 10,906).
- Power: a true information ratio of 0.5 a year would pass this test 12% of the time (N = 6 configurations, the same hurdle; at 0.1: 1%, 0.2: 2%, 0.3: 4%); printed, never judged.

gate_v3.yaml sha256 `9f7c46c8c2a2606e0eb819d40adc96a807f25cc36a623c57679453af03148978`. Generated 2026-12-24T18:18:29.330701Z.

| Run | CAGR % | Max drawdown % | Sharpe | Closed positions | Filled at a real 15:50 price | n_trials |
|---|---|---|---|---|---|---|
| rule, 1x | 3.15 | 32.81 | 0.28 | 60 | 0.9794 | 1 |
| rule, 2x | 3.44 | 32.83 | 0.29 | 59 | 0.9793 | 0 |
| rule, 3x | 4.0 | 31.91 | 0.33 | 60 | 0.9813 | 0 |
| rule, 0x | 4.16 | 31.91 | 0.34 | 60 | 0.9785 | 0 |
| neighbour, beta126 | 2.82 | 25.87 | 0.27 | 90 | 0.9791 | 1 |
| neighbour, lowest10 | 3.36 | 30.16 | 0.29 | 95 | 0.9837 | 1 |
| neighbour, lowest30 | 3.48 | 33.16 | 0.29 | 52 | 0.9817 | 1 |
| neighbour, sector40 | 4.0 | 32.79 | 0.33 | 62 | 0.9825 | 1 |
| neighbour, spyfilter | 2.22 | 30.66 | 0.22 | 55 | 0.9808 | 1 |
| reference, trend_momentum | 7.21 | 24.05 | 0.53 | 827 | 0.991 | 0 |

By calendar year, percent (2017 starts in May):

| Year | Rule | SPY at its exposure | SPY |
|---|---|---|---|
| 2017 | 2.65 | 11.95 | 13.78 |
| 2018 | -6.98 | -4.15 | -4.46 |
| 2019 | 23.95 | 28.96 | 31.13 |
| 2020 | -9.9 | 8.42 | 18.49 |
| 2021 | 10.66 | 27.62 | 28.62 |
| 2022 | 2.42 | -16.55 | -18.17 |
| 2023 | -8.17 | 25.4 | 26.19 |
| 2024 | 14.22 | 24.08 | 24.89 |

Diagnostics (information only: no mark reads them; research window only)

| Run | Sortino | Calmar | Worst 2.5% of days, mean loss | Sessions to recover from the deepest fall | Longest time below a high (sessions) | Closed positions | Won | Profit factor | Mean / median holding (sessions) |
|---|---|---|---|---|---|---|---|---|---|
| rule, 1x | 0.38 | 0.10 | 3.22% | 1111 | 1134 | 60 | 62% | 1.89 | 705.1 / 618 |
| rule, 2x | 0.40 | 0.10 | 3.21% | 1097 | 1120 | 59 | 63% | 1.98 | 714.9 / 628 |
| rule, 3x | 0.45 | 0.13 | 3.20% | 515 | 572 | 60 | 62% | 2.23 | 715.9 / 628 |
| rule, 0x | 0.46 | 0.13 | 3.19% | 515 | 573 | 60 | 63% | 2.23 | 716.6 / 628 |
| neighbour, beta126 | 0.36 | 0.11 | 2.92% | 1097 | 1120 | 90 | 54% | 1.64 | 440.9 / 252 |
| neighbour, lowest10 | 0.40 | 0.11 | 3.16% | 1097 | 1120 | 95 | 63% | 1.73 | 411.6 / 273 |
| neighbour, lowest30 | 0.40 | 0.11 | 3.26% | 1114 | 1137 | 52 | 63% | 2.11 | 847.9 / 735 |
| neighbour, sector40 | 0.45 | 0.12 | 3.20% | 1098 | 1121 | 62 | 58% | 2.29 | 677.1 / 606 |
| neighbour, spyfilter | 0.30 | 0.07 | 3.11% | not yet | 1226 | 55 | 53% | 1.60 | 703.8 / 649 |
| reference, trend_momentum | 0.72 | 0.30 | 2.96% | 144 | 740 | 826 | 49% | 1.46 | 47.6 / 40 |
