# trend_momentum_gbm: results of every run on record

Written 2026-12-09T14:56:54+00:00 by `scripts/export_results.py` from the reports on the research Mac. No rule was re-run. Pre-registration: `docs/prereg/trend_momentum_gbm.md`. Family in gate v3: cross_sectional_momentum.

- Trials logged: 6 configurations for this rule, 761 for its family, 10,890 in the whole registry.
- The research window is 2017-05-01 to 2024-12-31. A run's own window may go on into what is now the hold-out; those runs were made before it was frozen.
- Gate v3 marks for these runs: [`gate_v3_rescore.md`](gate_v3_rescore.md).

## engine_core, point_in_time, costs v1

Report `trend_momentum_gbm_balanced_pit_20261127T205734.json`, run 2026-11-27T20:57:34+00:00 at code `b580907`. Account `rule|1x`. Engine: simbroker. Universe: point_in_time. Cost model: v1. SPY series: spy_total_return. Stocks in the view: 713.

| Window | CAGR | Max drawdown | Sharpe | Mean exposure | SPY: CAGR / drawdown | SPY at the rule's exposure: CAGR / drawdown | Return above it a year (t) | Alpha a year (t) | Beta | Costs a year |
|---|---|---|---|---|---|---|---|---|---|---|
| As run: 2017-05-01 to 2024-12-31 | 9.08% | 16.36% | 0.67 | 82% | 14.39% / 33.78% | 11.00% / 19.01% | -1.51% (-0.51) | 1.93% (0.50) | 0.52 | 0.23% |
| Research window: 2017-05-01 to 2024-12-31 | 9.08% | 16.36% | 0.67 | 82% | 14.39% / 33.78% | 11.00% / 19.01% | -1.51% (-0.51) | 1.93% (0.50) | 0.52 | 0.23% |

- Idle cash, both versions (research window): bills paid 2.32% a year and 18% of the account was idle. At 0%: CAGR 9.08%, Sharpe 0.67, alpha 1.93% (t 0.50). In bills: CAGR 9.53%, Sharpe above bills 0.54, alpha 1.23% (t 0.32). SPY's Sharpe above bills: 0.70.
- Matched random control: percentile 60.9 of 2000 runs, p 0.3913; kind exposure_matched; drew from: candidate_pool; drawdown percentile 99.3.
- Gate v2 marks: none stored in this report.

### Neighbours (the plateau check)

Research window. "Against the frozen rule" is the neighbour's CAGR minus the frozen rule's.

| Neighbour | What it changes | CAGR | Against the frozen rule | Max drawdown | Sharpe | Mean exposure | Return above SPY at its exposure (t) | Alpha (t) | Beta |
|---|---|---|---|---|---|---|---|---|---|
| depth2 | - | 9.96% | +0.88 points | 15.16% | 0.74 | 82% | -1.03% (-0.35) | 3.02% (0.79) | 0.49 |
| lr10 | - | 9.67% | +0.59 points | 15.98% | 0.72 | 82% | -1.25% (-0.42) | 2.72% (0.70) | 0.50 |
| noscore | - | 9.06% | -0.03 points | 16.90% | 0.68 | 82% | -2.07% (-0.74) | 2.30% (0.58) | 0.49 |
| refit6m | - | 9.19% | +0.10 points | 17.56% | 0.69 | 82% | -1.89% (-0.65) | 2.27% (0.58) | 0.50 |
| ridge | - | 8.95% | -0.13 points | 16.61% | 0.70 | 82% | -1.83% (-0.58) | 2.54% (0.65) | 0.46 |

### Other accounts of the same report (the report's own numbers)

| Account | Role | CAGR | Max drawdown | Sharpe | Mean exposure |
|---|---|---|---|---|---|
| rule|2x | cost | 8.96% | 16.44% | 0.67 | 82.0% |
| rule|3x | cost | 8.63% | 16.65% | 0.65 | 82.1% |
| rule|0x | cost | 8.37% | 17.33% | 0.63 | 82.1% |
| rule|stress | fill | 8.03% | 20.06% | 0.61 | 82.2% |
