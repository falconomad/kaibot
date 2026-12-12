# index_core: results of every run on record

Written 2026-12-09T14:56:54+00:00 by `scripts/export_results.py` from the reports on the research Mac. No rule was re-run. Pre-registration: `docs/prereg/index_core.md`. Family in gate v3: none.

- Trials logged: 12 configurations for this rule, 0 for its family, 10,890 in the whole registry.
- The research window is 2017-05-01 to 2024-12-31. A run's own window may go on into what is now the hold-out; those runs were made before it was frozen.
- Gate v3 marks for these runs: [`gate_v3_rescore.md`](gate_v3_rescore.md).

## engine_core, point_in_time, costs v2

Report `index_core_aggressive_pit_cap97_20261127T101525.json`, run 2026-11-27T10:15:25+00:00 at code `06b4ad8`. Account `base|1x`. Engine: simbroker. Universe: point_in_time. Cost model: v2. SPY series: spy_total_return. Stocks in the view: 489.

| Window | CAGR | Max drawdown | Sharpe | Mean exposure | SPY: CAGR / drawdown | SPY at the rule's exposure: CAGR / drawdown | Return above it a year (t) | Alpha a year (t) | Beta | Costs a year |
|---|---|---|---|---|---|---|---|---|---|---|
| As run: 2017-05-01 to 2024-12-31 | 12.20% | 18.32% | 0.97 | 85% | 14.39% / 33.78% | 12.30% / 18.29% | -0.10% (-1.47) | 2.62% (1.42) | 0.64 | 0.03% |
| Research window: 2017-05-01 to 2024-12-31 | 12.20% | 18.32% | 0.97 | 85% | 14.39% / 33.78% | 12.30% / 18.29% | -0.10% (-1.47) | 2.62% (1.42) | 0.64 | 0.03% |

- Idle cash, both versions (research window): bills paid 2.32% a year and 15% of the account was idle. At 0%: CAGR 12.20%, Sharpe 0.97, alpha 2.62% (t 1.42). In bills: CAGR 12.50%, Sharpe above bills 0.81, alpha 2.07% (t 1.15). SPY's Sharpe above bills: 0.70.
- Matched random control: none in this report.
- Gate v2 marks: none stored in this report.

### Neighbours (the plateau check)

Research window. "Against the frozen rule" is the neighbour's CAGR minus the frozen rule's.

| Neighbour | What it changes | CAGR | Against the frozen rule | Max drawdown | Sharpe | Mean exposure | Return above SPY at its exposure (t) | Alpha (t) | Beta |
|---|---|---|---|---|---|---|---|---|---|
| vol12 | - | 11.21% | -0.99 points | 15.64% | 1.00 | 78% | -0.10% (-1.62) | 2.89% (1.54) | 0.55 |
| vol18 | - | 12.28% | +0.08 points | 20.90% | 0.91 | 88% | -0.09% (-1.35) | 1.84% (1.07) | 0.71 |
| lookback63 | - | 10.85% | -1.35 points | 23.35% | 0.85 | 83% | -0.07% (-1.23) | 0.81% (0.62) | 0.69 |
| daily | - | 11.73% | -0.46 points | 18.64% | 0.95 | 85% | -0.10% (-1.49) | 2.36% (1.24) | 0.63 |
| nocap | - | 13.14% | +0.94 points | 31.55% | 0.81 | 95% | -0.07% (-1.09) | -0.22% (-0.90) | 0.93 |

### Other accounts of the same report (the report's own numbers)

| Account | Role | CAGR | Max drawdown | Sharpe | Mean exposure |
|---|---|---|---|---|---|
| base|2x | cost | 12.23% | 18.33% | 0.97 | 85.1% |
| base|3x | cost | 12.20% | 18.37% | 0.97 | 85.1% |
| base|0x | cost | 12.29% | 18.29% | 0.97 | 85.1% |
| base|stress | fill | 12.13% | 18.57% | 0.96 | 85.1% |
| level|balanced | variant | 7.18% | 10.82% | 0.96 | 50.0% |
| level|conservative | variant | 3.36% | 5.13% | 0.96 | 23.5% |
