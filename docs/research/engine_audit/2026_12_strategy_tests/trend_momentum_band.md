**Rejected: turnover mark, S1, S2, S6 not met** (Amendment 2, item 9).

# Gate v3, sleeve test: trend_momentum_band (2017-05-01 to 2024-12-31)

**Verdict: fail**

| Mark | Result | Why |
|---|---|---|
| S1. Return above the same amount of SPY | FAIL | the active return is not above zero |
| S2. The same at doubled costs | FAIL | the active return is not above zero at 2x costs |
| S3. Skill against chance, corrected across rule families | FAIL | family p 1.0000 is above 0.0077 (Holm, 13 families, level 0.1) |
| S4. Deflated Sharpe against the family's own configurations | FAIL | deflated Sharpe 0.000 is below 0.9 |
| S5. Holds on the point-in-time universe | FAIL | S1, S2 do not all hold on the point-in-time universe |
| S6. Every neighbour is above zero too | FAIL | noband: active return -0.73% a year; exit30: active return -0.71% a year; onetranche: active return -2.57% a year; twotranches: active return -2.04% a year; nofilter: active return -1.48% a year |

Tier: evidence-based (decision 16 section 14). S3 and S4 are printed, not judged.

- Family: cross_sectional_momentum. Kind: selection (benchmark: SPY, path_matched; cash: Treasury bills on both sides). Mean exposure 26%.
- Active return: -0.73% a year, t -0.57 (Newey-West, 7 lags), 90% bootstrap interval -2.65% to 1.29%; tracking error 3.83%, information ratio -0.19.
- Rule: CAGR 4.38%, max drawdown 8.37%. Benchmark: CAGR 5.24%, max drawdown 5.44%. SPY: CAGR 14.39%, max drawdown 33.78%.
- Alpha against SPY: -0.11% a year, t -0.07; beta 0.18.
- Active return by cost multiple: 1x -0.73%, 2x -0.84%, 3x -0.94%.
- Control: percentile 42.4 of 2000 runs, p 0.5757, drew from candidate_pool (the lower of two: weights copied from the rule 52.5, names sized by their own volatility 42.4); family p 1.0000 (10 rules in the family), Holm-adjusted 1.0000 over 13 families; Benjamini-Hochberg-adjusted 1.0000 (reported); drawdown percentile 13.3; the random portfolios are simulated by the research harness (the replay package's multi-day engine), not by the engine with `SimBroker`: a harness number beside the rule's engine run.
- Deflated Sharpe 0.000 against 775 configurations of the family (the whole registry holds 10,912).
- Power: a true information ratio of 0.5 a year would pass this test 0% of the time (N = 775 configurations, the same hurdle; at 0.1: 0%, 0.2: 0%, 0.3: 0%); printed, never judged.

gate_v3.yaml sha256 `9f7c46c8c2a2606e0eb819d40adc96a807f25cc36a623c57679453af03148978`. Generated 2026-12-24T18:36:25.514334Z.

Costs v2, near-close orders filled at: at_1550. Real 15:50 prices: 0.9946 of fills, 0.9947 of dollars; the rest at the closing print.

Turnover mark (Amendment 2, items 5 and 6): both ratios at most two thirds of trend_momentum's. **Fails its own turnover mark.**

- traded a year over the mean equity: 2.82 against 10.08, ratio 0.28: holds
- traded a year over the mean dollars invested: 10.83 against 12.77, ratio 0.85: missed
- average exposure: 26.1% against 78.5%

| Run | Trials | CAGR | Sharpe | Max drawdown | Invested | Turnover | Of invested | Cost bp a side |
|---|---|---|---|---|---|---|---|---|
| rule, 1x | 1 | 2.65% | 0.5 | 11.07% | 26.1% | 2.82 | 10.83 | 3.671 |
| rule, 2x | 0 | 2.57% | 0.49 | 11.22% | 26.1% | 2.83 | 10.84 | 7.14 |
| rule, 3x | 0 | 2.44% | 0.46 | 11.55% | 26.1% | 2.84 | 10.87 | 10.601 |
| rule, 0x | 0 | 2.76% | 0.52 | 10.76% | 26.1% | 2.82 | 10.80 | 0.197 |
| rule, stress | 0 | 2.58% | 0.49 | 11.11% | 26.1% | 2.83 | 10.86 | 7.083 |
| neighbour, noband | 1 | 2.65% | 0.5 | 11.07% | 26.1% | 2.82 | 10.83 | 3.671 |
| neighbour, exit30 | 1 | 2.7% | 0.5 | 9.22% | 26.4% | 2.58 | 9.75 | 3.584 |
| neighbour, onetranche | 1 | 6.98% | 0.54 | 21.03% | 70.6% | 7.80 | 11.02 | 3.652 |
| neighbour, twotranches | 1 | 4.77% | 0.52 | 14.85% | 51.5% | 5.55 | 10.82 | 3.654 |
| neighbour, nofilter | 1 | 2.54% | 0.45 | 12.07% | 30.0% | 3.24 | 10.82 | 3.596 |
| reference, trend_momentum | 0 | 7.21% | 0.53 | 24.05% | 78.5% | 10.08 | 12.77 | 3.615 |

Diagnostics (information only: no mark reads them; research window only)

| Run | Sortino | Calmar | Worst 2.5% of days, mean loss | Sessions to recover from the deepest fall | Longest time below a high (sessions) | Closed positions | Won | Profit factor | Mean / median holding (sessions) |
|---|---|---|---|---|---|---|---|---|---|
| rule, 1x | 0.68 | 0.24 | 1.02% | 283 | 822 | 315 | 51% | 1.52 | 67.8 / 59 |
| rule, 2x | 0.66 | 0.23 | 1.02% | 283 | 822 | 315 | 50% | 1.50 | 67.8 / 59 |
| rule, 3x | 0.63 | 0.21 | 1.03% | 285 | 824 | 315 | 51% | 1.47 | 67.8 / 59 |
| rule, 0x | 0.71 | 0.26 | 1.02% | 277 | 816 | 315 | 52% | 1.54 | 67.8 / 59 |
| rule, stress | 0.67 | 0.23 | 1.02% | 283 | 822 | 315 | 49% | 1.51 | 67.8 / 59 |
| neighbour, noband | 0.68 | 0.24 | 1.02% | 283 | 822 | 315 | 51% | 1.52 | 67.8 / 59 |
| neighbour, exit30 | 0.66 | 0.29 | 1.08% | 242 | 762 | 288 | 48% | 1.51 | 74.3 / 62 |
| neighbour, onetranche | 0.74 | 0.33 | 2.79% | 115 | 513 | 663 | 51% | 1.48 | 51.9 / 39 |
| neighbour, twotranches | 0.70 | 0.32 | 1.93% | 205 | 744 | 512 | 50% | 1.50 | 62.8 / 57 |
| neighbour, nofilter | 0.61 | 0.21 | 1.10% | 246 | 786 | 370 | 49% | 1.41 | 66.0 / 58 |
| reference, trend_momentum | 0.72 | 0.30 | 2.96% | 144 | 740 | 826 | 49% | 1.46 | 47.6 / 40 |

rule, 1x, by calendar year (information only)

| Year | Sessions | Return | SPY | Above SPY at its exposure | Deepest fall | Invested |
|---|---|---|---|---|---|---|
| 2017 | 170 | 6.24% | 13.78% | 0.41% | 3.0% | 41% |
| 2018 | 251 | -0.72% | -4.46% | -0.66% | 5.4% | 28% |
| 2019 | 252 | -0.31% | 31.13% | -5.74% | 5.3% | 30% |
| 2020 | 253 | -0.39% | 18.49% | -2.14% | 6.9% | 20% |
| 2021 | 252 | 8.56% | 28.62% | 2.85% | 3.4% | 24% |
| 2022 | 251 | 0.02% | -18.17% | 5.26% | 2.8% | 12% |
| 2023 | 250 | 1.17% | 26.19% | -4.57% | 4.9% | 28% |
| 2024 | 252 | 6.16% | 24.89% | -1.03% | 5.1% | 31% |

reference, trend_momentum, by calendar year (information only)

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
