# low_beta_sleeve

**Rejected: S1 fails: no return above SPY at its own exposure.** Gate v3: fail, hindsight (Amendment 2 written after the first run).

Correlation of active returns with `trend_momentum`: **0.047** (90% interval -0.050 to 0.149; at most 0.3). With SPY taken out of both, for information: 0.032.

# Gate v3, sleeve test: low_beta_sleeve (2017-05-01 to 2024-12-31)

**Verdict: fail, hindsight (Amendment 2 written after the first run)**

Hindsight (decision 18): these amendments came after the first logged run, so they may have been shaped by its results:

- ## Amendment 2 (24 Dec 2026, backend-quant, after the first run, before the repeat): one repeat on a corrected store: committed 2026-12-24T19:19:09Z, after the first logged run (2026-12-24T18:18:29Z)

| Mark | Result | Why |
|---|---|---|
| S1. Return above the same amount of SPY | FAIL | the active return is not above zero |
| S2. The same at doubled costs | FAIL | the active return is not above zero at 2x costs |
| S3. Skill against chance, corrected across rule families | unknown (counts as not met) | the control's committed exposure is off by up to 6.921 pts, more than 2 |
| S4. Deflated Sharpe against the family's own configurations | FAIL | deflated Sharpe 0.001 is below 0.9 |
| S5. Holds on the point-in-time universe | FAIL | S1 to S4 do not all hold on the point-in-time universe |
| S6. Every neighbour is above zero too | FAIL | beta126: active return -9.98% a year; lowest10: active return -9.28% a year; lowest30: active return -8.71% a year; sector40: active return -8.31% a year; spyfilter: active return -8.46% a year |

- Family: low_beta. Kind: selection (benchmark: SPY, path_matched; cash: Treasury bills on both sides). Mean exposure 95%.
- Active return: -8.97% a year, t -1.65 (Newey-West, 7 lags), 90% bootstrap interval -17.12% to -1.24%; tracking error 15.81%, information ratio -0.57.
- Rule: CAGR 3.32%, max drawdown 32.81%. Benchmark: CAGR 12.75%, max drawdown 32.90%. SPY: CAGR 14.39%, max drawdown 33.78%.
- Alpha against SPY: -3.72% a year, t -0.78; beta 0.46.
- Active return by cost multiple: 1x -8.97%, 2x -9.03%, 3x -9.09%.
- Control: percentile 0.4 of 2000 runs, p 0.9960, drew from candidate_pool (the lower of two: weights copied from the rule 0.9, names sized by their own volatility 0.4); drawdown percentile 90.3; the random portfolios are simulated by the research harness (the replay package's multi-day engine), not by the engine with `SimBroker`: a harness number beside the rule's engine run.
- Deflated Sharpe 0.001 against 12 configurations of the family (the whole registry holds 10,955).
- Power: a true information ratio of 0.5 a year would pass this test 6% of the time (N = 12 configurations, the same hurdle; at 0.1: 0%, 0.2: 1%, 0.3: 2%); printed, never judged.

gate_v3.yaml sha256 `9f7c46c8c2a2606e0eb819d40adc96a807f25cc36a623c57679453af03148978`. Generated 2026-12-24T19:49:15.013762Z.

| Run | CAGR % | Max drawdown % | Sharpe | Closed positions | Filled at a real 15:50 price | n_trials |
|---|---|---|---|---|---|---|
| rule, 1x | 3.23 | 32.81 | 0.28 | 61 | 0.9832 | 1 |
| rule, 2x | 3.08 | 32.83 | 0.27 | 60 | 0.9795 | 0 |
| rule, 3x | 3.51 | 31.91 | 0.3 | 60 | 0.9784 | 0 |
| rule, 0x | 3.79 | 31.91 | 0.32 | 62 | 0.9813 | 0 |
| neighbour, beta126 | 2.61 | 25.87 | 0.25 | 91 | 0.9805 | 1 |
| neighbour, lowest10 | 3.43 | 29.32 | 0.3 | 97 | 0.9837 | 1 |
| neighbour, lowest30 | 3.43 | 33.16 | 0.29 | 53 | 0.9793 | 1 |
| neighbour, sector40 | 3.89 | 32.79 | 0.32 | 62 | 0.9838 | 1 |
| neighbour, spyfilter | 2.16 | 30.66 | 0.22 | 56 | 0.9795 | 1 |
| reference, trend_momentum | 7.49 | 23.21 | 0.55 | 811 | 0.9918 | 0 |

By calendar year, percent (2017 starts in May):

| Year | Rule | SPY at its exposure | SPY |
|---|---|---|---|
| 2017 | 2.65 | 11.95 | 13.78 |
| 2018 | -6.98 | -4.15 | -4.46 |
| 2019 | 23.95 | 28.96 | 31.13 |
| 2020 | -9.66 | 8.35 | 18.49 |
| 2021 | 11.5 | 27.61 | 28.62 |
| 2022 | 2.87 | -16.38 | -18.17 |
| 2023 | -7.73 | 25.42 | 26.19 |
| 2024 | 12.73 | 24.08 | 24.89 |

Diagnostics (information only: no mark reads them; research window only)

| Run | Sortino | Calmar | Worst 2.5% of days, mean loss | Sessions to recover from the deepest fall | Longest time below a high (sessions) | Closed positions | Won | Profit factor | Mean / median holding (sessions) |
|---|---|---|---|---|---|---|---|---|---|
| rule, 1x | 0.38 | 0.10 | 3.23% | 1106 | 1129 | 61 | 62% | 1.93 | 698.0 / 628 |
| rule, 2x | 0.37 | 0.09 | 3.23% | 1111 | 1134 | 60 | 60% | 1.86 | 705.5 / 617 |
| rule, 3x | 0.41 | 0.11 | 3.20% | 524 | 573 | 60 | 60% | 2.04 | 714.5 / 628 |
| rule, 0x | 0.43 | 0.12 | 3.20% | 517 | 573 | 62 | 63% | 2.13 | 694.6 / 617 |
| neighbour, beta126 | 0.34 | 0.10 | 2.91% | 1098 | 1121 | 91 | 55% | 1.58 | 437.1 / 231 |
| neighbour, lowest10 | 0.40 | 0.12 | 3.13% | 1097 | 1120 | 97 | 64% | 1.75 | 400.5 / 273 |
| neighbour, lowest30 | 0.40 | 0.10 | 3.26% | 1119 | 1142 | 53 | 64% | 2.07 | 827.5 / 735 |
| neighbour, sector40 | 0.44 | 0.12 | 3.21% | 1106 | 1129 | 62 | 58% | 2.26 | 684.8 / 606 |
| neighbour, spyfilter | 0.29 | 0.07 | 3.12% | not yet | 1226 | 56 | 54% | 1.58 | 693.9 / 628 |
| reference, trend_momentum | 0.75 | 0.32 | 2.92% | 136 | 732 | 811 | 50% | 1.47 | 48.3 / 40 |
