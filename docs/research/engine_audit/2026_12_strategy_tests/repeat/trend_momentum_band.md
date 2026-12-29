**Rejected: turnover mark, S1, S2, S6 not met** (Amendment 2, item 9).

# Gate v3, sleeve test: trend_momentum_band (2017-05-01 to 2024-12-31)

**Verdict: fail, hindsight (Amendment 4 written after the first run)**

Hindsight (decision 18): these amendments came after the first logged run, so they may have been shaped by its results:

- ## Amendment 4 (24 Dec 2026, backend-quant, after the first run, before the repeat): one repeat on a corrected store: committed 2026-12-24T19:19:09Z, after the first logged run (2026-12-24T18:36:25Z)

| Mark | Result | Why |
|---|---|---|
| S1. Return above the same amount of SPY | FAIL | the active return is not above zero |
| S2. The same at doubled costs | FAIL | the active return is not above zero at 2x costs |
| S3. Skill against chance, corrected across rule families | FAIL | family p 1.0000 is above 0.0077 (Holm, 13 families, level 0.1) |
| S4. Deflated Sharpe against the family's own configurations | FAIL | deflated Sharpe 0.000 is below 0.9 |
| S5. Holds on the point-in-time universe | FAIL | S1, S2 do not all hold on the point-in-time universe |
| S6. Every neighbour is above zero too | FAIL | noband: active return -0.56% a year; exit30: active return -0.69% a year; onetranche: active return -2.52% a year; twotranches: active return -2.00% a year; nofilter: active return -1.32% a year |

Tier: evidence-based (decision 16 section 14). S3 and S4 are printed, not judged.

- Family: cross_sectional_momentum. Kind: selection (benchmark: SPY, path_matched; cash: Treasury bills on both sides). Mean exposure 26%.
- Active return: -0.56% a year, t -0.43 (Newey-West, 7 lags), 90% bootstrap interval -2.46% to 1.48%; tracking error 3.82%, information ratio -0.15.
- Rule: CAGR 4.54%, max drawdown 8.10%. Benchmark: CAGR 5.21%, max drawdown 5.49%. SPY: CAGR 14.39%, max drawdown 33.78%.
- Alpha against SPY: 0.02% a year, t 0.02; beta 0.18.
- Active return by cost multiple: 1x -0.56%, 2x -0.66%, 3x -0.77%.
- Control: percentile 50.9 of 2000 runs, p 0.4908, drew from candidate_pool (the lower of two: weights copied from the rule 58.7, names sized by their own volatility 50.9); family p 1.0000 (10 rules in the family), Holm-adjusted 1.0000 over 13 families; Benjamini-Hochberg-adjusted 1.0000 (reported); drawdown percentile 26.1; the random portfolios are simulated by the research harness (the replay package's multi-day engine), not by the engine with `SimBroker`: a harness number beside the rule's engine run.
- Deflated Sharpe 0.000 against 792 configurations of the family (the whole registry holds 10,930).
- Power: a true information ratio of 0.5 a year would pass this test 0% of the time (N = 792 configurations, the same hurdle; at 0.1: 0%, 0.2: 0%, 0.3: 0%); printed, never judged.

gate_v3.yaml sha256 `9f7c46c8c2a2606e0eb819d40adc96a807f25cc36a623c57679453af03148978`. Generated 2026-12-24T19:36:43.941405Z.

Costs v2, near-close orders filled at: at_1550. Real 15:50 prices: 0.9952 of fills, 0.9948 of dollars; the rest at the closing print.

Turnover mark (Amendment 2, items 5 and 6): both ratios at most two thirds of trend_momentum's. **Fails its own turnover mark.**

- traded a year over the mean equity: 2.82 against 10.03, ratio 0.28: holds
- traded a year over the mean dollars invested: 10.81 against 12.73, ratio 0.85: missed
- average exposure: 26.1% against 78.4%

| Run | Trials | CAGR | Sharpe | Max drawdown | Invested | Turnover | Of invested | Cost bp a side |
|---|---|---|---|---|---|---|---|---|
| rule, 1x | 1 | 2.8% | 0.53 | 10.14% | 26.1% | 2.82 | 10.81 | 3.657 |
| rule, 2x | 0 | 2.68% | 0.51 | 10.4% | 26.1% | 2.81 | 10.78 | 7.122 |
| rule, 3x | 0 | 2.6% | 0.49 | 10.58% | 26.0% | 2.82 | 10.83 | 10.593 |
| rule, 0x | 0 | 2.87% | 0.54 | 9.93% | 26.1% | 2.82 | 10.84 | 0.196 |
| rule, stress | 0 | 2.74% | 0.52 | 10.13% | 26.0% | 2.82 | 10.82 | 7.071 |
| neighbour, noband | 1 | 2.8% | 0.53 | 10.14% | 26.1% | 2.82 | 10.81 | 3.657 |
| neighbour, exit30 | 1 | 2.66% | 0.49 | 9.15% | 26.3% | 2.60 | 9.86 | 3.57 |
| neighbour, onetranche | 1 | 6.67% | 0.52 | 22.03% | 71.1% | 7.87 | 11.04 | 3.637 |
| neighbour, twotranches | 1 | 4.79% | 0.52 | 13.56% | 51.5% | 5.51 | 10.75 | 3.64 |
| neighbour, nofilter | 1 | 2.73% | 0.48 | 10.71% | 30.1% | 3.23 | 10.75 | 3.582 |
| reference, trend_momentum | 0 | 7.49% | 0.55 | 23.21% | 78.4% | 10.03 | 12.73 | 3.626 |

Diagnostics (information only: no mark reads them; research window only)

| Run | Sortino | Calmar | Worst 2.5% of days, mean loss | Sessions to recover from the deepest fall | Longest time below a high (sessions) | Closed positions | Won | Profit factor | Mean / median holding (sessions) |
|---|---|---|---|---|---|---|---|---|---|
| rule, 1x | 0.72 | 0.28 | 1.03% | 247 | 786 | 314 | 51% | 1.55 | 67.8 / 59 |
| rule, 2x | 0.69 | 0.26 | 1.02% | 247 | 786 | 314 | 51% | 1.52 | 67.8 / 59 |
| rule, 3x | 0.67 | 0.25 | 1.02% | 277 | 816 | 314 | 50% | 1.50 | 67.8 / 59 |
| rule, 0x | 0.74 | 0.29 | 1.03% | 245 | 784 | 314 | 51% | 1.57 | 67.8 / 59 |
| rule, stress | 0.71 | 0.27 | 1.02% | 247 | 786 | 314 | 49% | 1.54 | 67.8 / 59 |
| neighbour, noband | 0.72 | 0.28 | 1.03% | 247 | 786 | 314 | 51% | 1.55 | 67.8 / 59 |
| neighbour, exit30 | 0.66 | 0.29 | 1.08% | 242 | 762 | 289 | 48% | 1.50 | 74.0 / 63 |
| neighbour, onetranche | 0.70 | 0.30 | 2.84% | 115 | 517 | 664 | 51% | 1.45 | 52.3 / 39 |
| neighbour, twotranches | 0.70 | 0.35 | 1.94% | 202 | 741 | 512 | 49% | 1.50 | 62.9 / 57 |
| neighbour, nofilter | 0.65 | 0.25 | 1.10% | 224 | 764 | 367 | 49% | 1.44 | 66.3 / 58 |
| reference, trend_momentum | 0.75 | 0.32 | 2.92% | 136 | 732 | 811 | 50% | 1.47 | 48.3 / 40 |

rule, 1x, by calendar year (information only)

| Year | Sessions | Return | SPY | Above SPY at its exposure | Deepest fall | Invested |
|---|---|---|---|---|---|---|
| 2017 | 170 | 6.15% | 13.78% | 0.33% | 2.9% | 41% |
| 2018 | 251 | 0.03% | -4.46% | 0.12% | 4.7% | 28% |
| 2019 | 252 | -0.00% | 31.13% | -5.45% | 5.2% | 30% |
| 2020 | 253 | -0.41% | 18.49% | -2.04% | 6.9% | 20% |
| 2021 | 252 | 8.71% | 28.62% | 3.00% | 3.4% | 24% |
| 2022 | 251 | 0.03% | -18.17% | 5.30% | 2.8% | 12% |
| 2023 | 250 | 1.13% | 26.19% | -4.60% | 4.9% | 28% |
| 2024 | 252 | 6.23% | 24.89% | -0.95% | 5.1% | 31% |

reference, trend_momentum, by calendar year (information only)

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
