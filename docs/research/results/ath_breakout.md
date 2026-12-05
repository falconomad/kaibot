# ath_breakout: results of every run on record

Written 2026-11-30T10:26:44+00:00 by `scripts/export_results.py` from the reports on the research Mac. No rule was re-run. Pre-registration: `docs/prereg/ath_breakout.md`. Family in gate v3: new_highs_breakout.

- Trials logged: 18 configurations for this rule, 1,054 for its family, 9,876 in the whole registry.
- The research window is 2017-05-01 to 2024-12-31. A run's own window may go on into what is now the hold-out; those runs were made before it was frozen.
- Gate v3 marks for these runs: [`gate_v3_rescore.md`](gate_v3_rescore.md).
- Pages the run scripts wrote themselves, copied unchanged: [`experiments_oneshots_summary.md`](as_reported/experiments_oneshots_summary.md).

## oneshots, point_in_time

Report `oneshots_ath_breakout_20261130T090332.json`, run 2026-11-30T09:03:32.362957+00:00 at code `671bd5d`. Account `ath_breakout|base|1x|cap100|seed0`. Engine: research_harness. Universe: point_in_time. Cost model: 1.0. SPY series: spy_not_stated. Stocks in the view: 713.

Status as the report states it: PROVISIONAL (decision 15): research harness of #113, cost model v1; a one-shot can fail here, it cannot pass (the go/no-go run is the engine with `SimBroker`)

| Window | CAGR | Max drawdown | Sharpe | Mean exposure | SPY: CAGR / drawdown | SPY at the rule's exposure: CAGR / drawdown | Return above it a year (t) | Alpha a year (t) | Beta | Costs a year |
|---|---|---|---|---|---|---|---|---|---|---|
| As run: 2017-05-01 to 2024-12-31 | 6.17% | 22.83% | 0.47 | 95% | 14.39% / 33.78% | 13.47% / 26.41% | -6.81% (-1.63) | -1.21% (-0.32) | 0.55 | 0.04% |
| Research window: 2017-05-01 to 2024-12-31 | 6.17% | 22.83% | 0.47 | 95% | 14.39% / 33.78% | 13.47% / 26.41% | -6.81% (-1.63) | -1.21% (-0.32) | 0.55 | 0.04% |

- Idle cash, both versions (research window): bills paid 2.32% a year and 5% of the account was idle. At 0%: CAGR 6.17%, Sharpe 0.47, alpha -1.21% (t -0.32). In bills: CAGR 6.27%, Sharpe above bills 0.32, alpha -2.13% (t -0.57). SPY's Sharpe above bills: 0.70.
- Matched random control: percentile 23.2 of 2000 runs, p 0.7681; kind exposure_matched; drew from: candidate_pool; drawdown percentile not in the report.
- Gate v2 marks as the report stored them: 1: fail; 2: fail; 3: fail; 4: fail; 5: fail; 6: fail.
- The report's own verdict line: ath_breakout: FAIL (mark 1, 2, 3, 4, 5, 6, ath-1).

### Neighbours (the plateau check)

Research window. "Against the frozen rule" is the neighbour's CAGR minus the frozen rule's.

| Neighbour | What it changes | CAGR | Against the frozen rule | Max drawdown | Sharpe | Mean exposure | Return above SPY at its exposure (t) | Alpha (t) | Beta |
|---|---|---|---|---|---|---|---|---|---|
| trail8 | - | 5.83% | -0.33 points | 27.93% | 0.44 | 95% | -6.70% (-1.59) | -1.66% (-0.41) | 0.57 |
| trail12 | - | 6.81% | +0.64 points | 24.81% | 0.49 | 95% | -5.57% (-1.41) | -1.75% (-0.48) | 0.64 |
| atr14 | - | 6.84% | +0.67 points | 33.32% | 0.48 | 95% | -6.12% (-1.46) | -1.83% (-0.43) | 0.65 |
| price5 | - | 6.17% | +0.00 points | 22.83% | 0.47 | 95% | -6.81% (-1.63) | -1.21% (-0.32) | 0.55 |

### Other accounts of the same report (the report's own numbers)

| Account | Role | CAGR | Max drawdown | Sharpe | Mean exposure |
|---|---|---|---|---|---|
| ath_breakout|base|0x|cap100|seed0 | cost | 6.24% | 22.82% | 0.47 | 95.1% |
| ath_breakout|base|2x|cap100|seed0 | cost | 6.16% | 22.80% | 0.47 | 95.1% |
| ath_breakout|base|3x|cap100|seed0 | cost | 6.04% | 22.89% | 0.46 | 95.2% |
| ath_breakout|stress|0x|cap100|seed0 | cost | 6.24% | 22.82% | 0.47 | 95.1% |
| ath_breakout|stress|1x|cap100|seed0 | fill | 6.16% | 22.80% | 0.47 | 95.1% |
| ath_breakout|stress|2x|cap100|seed0 | cost | 6.00% | 22.84% | 0.46 | 95.2% |
| ath_breakout|stress|3x|cap100|seed0 | cost | 5.88% | 22.94% | 0.45 | 95.2% |
| ath_breakout|base|1x|cap30|seed0 | exposure | 0.81% | 11.67% | 0.17 | 31.0% |
| ath_breakout|base|1x|cap60|seed0 | exposure | 4.02% | 14.94% | 0.45 | 60.0% |

## oneshots, point_in_time (version ath_breakout_k20)

Report `oneshots_ath_breakout_20261130T090332.json`, run 2026-11-30T09:03:32.362957+00:00 at code `671bd5d`. Account `ath_breakout_k20|base|1x|cap100|seed24`. Engine: research_harness. Universe: point_in_time. Cost model: 1.0. SPY series: spy_not_stated. Stocks in the view: 713.

Status as the report states it: PROVISIONAL (decision 15): research harness of #113, cost model v1; a one-shot can fail here, it cannot pass (the go/no-go run is the engine with `SimBroker`)

| Window | CAGR | Max drawdown | Sharpe | Mean exposure | SPY: CAGR / drawdown | SPY at the rule's exposure: CAGR / drawdown | Return above it a year (t) | Alpha a year (t) | Beta | Costs a year |
|---|---|---|---|---|---|---|---|---|---|---|
| As run: 2017-05-01 to 2024-12-31 | 6.39% | 22.49% | 0.49 | 95% | 14.39% / 33.78% | 12.94% / 24.49% | -6.09% (-1.61) | -1.43% (-0.40) | 0.58 | 0.04% |
| Research window: 2017-05-01 to 2024-12-31 | 6.39% | 22.49% | 0.49 | 95% | 14.39% / 33.78% | 12.94% / 24.49% | -6.09% (-1.61) | -1.43% (-0.40) | 0.58 | 0.04% |

- Idle cash, both versions (research window): bills paid 2.32% a year and 5% of the account was idle. At 0%: CAGR 6.39%, Sharpe 0.49, alpha -1.43% (t -0.40). In bills: CAGR 6.49%, Sharpe above bills 0.34, alpha -2.30% (t -0.65). SPY's Sharpe above bills: 0.70.
- Matched random control: none in this report.
- Gate v2 marks: none stored in this report.

## oneshots, point_in_time (version ath_breakout_k5)

Report `oneshots_ath_breakout_20261130T090332.json`, run 2026-11-30T09:03:32.362957+00:00 at code `671bd5d`. Account `ath_breakout_k5|base|1x|cap100|seed179`. Engine: research_harness. Universe: point_in_time. Cost model: 1.0. SPY series: spy_not_stated. Stocks in the view: 713.

Status as the report states it: PROVISIONAL (decision 15): research harness of #113, cost model v1; a one-shot can fail here, it cannot pass (the go/no-go run is the engine with `SimBroker`)

| Window | CAGR | Max drawdown | Sharpe | Mean exposure | SPY: CAGR / drawdown | SPY at the rule's exposure: CAGR / drawdown | Return above it a year (t) | Alpha a year (t) | Beta | Costs a year |
|---|---|---|---|---|---|---|---|---|---|---|
| As run: 2017-05-01 to 2024-12-31 | 6.86% | 26.62% | 0.49 | 83% | 14.39% / 33.78% | 11.03% / 24.93% | -3.55% (-0.84) | -0.84% (-0.20) | 0.58 | 0.04% |
| Research window: 2017-05-01 to 2024-12-31 | 6.86% | 26.62% | 0.49 | 83% | 14.39% / 33.78% | 11.03% / 24.93% | -3.55% (-0.84) | -0.84% (-0.20) | 0.58 | 0.04% |

- Idle cash, both versions (research window): bills paid 2.32% a year and 17% of the account was idle. At 0%: CAGR 6.86%, Sharpe 0.49, alpha -0.84% (t -0.20). In bills: CAGR 7.23%, Sharpe above bills 0.37, alpha -1.46% (t -0.35). SPY's Sharpe above bills: 0.70.
- Matched random control: none in this report.
- Gate v2 marks: none stored in this report.
