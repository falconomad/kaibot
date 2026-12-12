# index_core_trend_momentum: results of every run on record

Written 2026-12-09T14:56:54+00:00 by `scripts/export_results.py` from the reports on the research Mac. No rule was re-run. Pre-registration: `docs/prereg/index_core_trend_momentum.md`. Family in gate v3: none.

- Trials logged: 12 configurations for this rule, 0 for its family, 10,890 in the whole registry.
- The research window is 2017-05-01 to 2024-12-31. A run's own window may go on into what is now the hold-out; those runs were made before it was frozen.
- Gate v3 marks for these runs: [`gate_v3_rescore.md`](gate_v3_rescore.md).

## engine_core, point_in_time, costs v2

Report `index_core_trend_momentum_aggressive_pit_cap80_20261130T102644.json`, run 2026-11-30T10:26:44+00:00 at code `2310c33`. Account `book|1x`. Engine: simbroker. Universe: point_in_time. Cost model: v2. SPY series: spy_total_return. Stocks in the view: 713.

| Window | CAGR | Max drawdown | Sharpe | Mean exposure | SPY: CAGR / drawdown | SPY at the rule's exposure: CAGR / drawdown | Return above it a year (t) | Alpha a year (t) | Beta | Costs a year |
|---|---|---|---|---|---|---|---|---|---|---|
| As run: 2017-05-01 to 2024-12-31 | 10.95% | 16.19% | 0.95 | 78% | 14.39% / 33.78% | 11.26% / 16.56% | -0.28% (-0.83) | 2.27% (1.29) | 0.58 | 0.07% |
| Research window: 2017-05-01 to 2024-12-31 | 10.95% | 16.19% | 0.95 | 78% | 14.39% / 33.78% | 11.26% / 16.56% | -0.28% (-0.83) | 2.27% (1.29) | 0.58 | 0.07% |

- Idle cash, both versions (research window): bills paid 2.32% a year and 22% of the account was idle. At 0%: CAGR 10.95%, Sharpe 0.95, alpha 2.27% (t 1.29). In bills: CAGR 11.43%, Sharpe above bills 0.79, alpha 1.75% (t 1.02). SPY's Sharpe above bills: 0.70.
- Matched random control: percentile 79.8 of 2000 runs, p 0.2024; kind exposure_matched; drew from: not stated; drawdown percentile 99.7.
- Gate v2 marks: none stored in this report.

### Neighbours (the plateau check)

Research window. "Against the frozen rule" is the neighbour's CAGR minus the frozen rule's.

| Neighbour | What it changes | CAGR | Against the frozen rule | Max drawdown | Sharpe | Mean exposure | Return above SPY at its exposure (t) | Alpha (t) | Beta |
|---|---|---|---|---|---|---|---|---|---|
| budget5 | - | 10.50% | -0.46 points | 15.54% | 0.96 | 74% | -0.18% (-1.06) | 2.20% (1.35) | 0.56 |
| vol12 | - | 10.32% | -0.63 points | 14.03% | 0.99 | 73% | -0.26% (-0.76) | 2.67% (1.52) | 0.51 |
| vol18 | - | 11.10% | +0.14 points | 18.04% | 0.90 | 81% | -0.23% (-0.67) | 1.67% (1.02) | 0.64 |
| lookback63 | - | 9.95% | -1.01 points | 21.02% | 0.84 | 77% | -0.26% (-0.76) | 0.82% (0.61) | 0.62 |
| nocap | - | 12.01% | +1.05 points | 28.53% | 0.82 | 87% | -0.22% (-0.64) | -0.03% (-0.07) | 0.83 |
| control | - | 11.64% | +0.69 points | 18.03% | 0.96 | 80% | -0.09% (-1.39) | 2.25% (1.46) | 0.63 |
| control | - | 11.42% | +0.47 points | 18.04% | 0.95 | 80% | -0.09% (-1.40) | 2.12% (1.39) | 0.63 |
| control | - | 11.81% | +0.85 points | 18.07% | 0.97 | 80% | -0.09% (-1.39) | 2.40% (1.55) | 0.63 |
| control | - | 11.64% | +0.69 points | 18.05% | 0.96 | 80% | -0.09% (-1.40) | 2.19% (1.41) | 0.63 |
| control | - | 11.63% | +0.67 points | 18.06% | 0.96 | 80% | -0.09% (-1.40) | 2.27% (1.46) | 0.63 |

### Other accounts of the same report (the report's own numbers)

| Account | Role | CAGR | Max drawdown | Sharpe | Mean exposure |
|---|---|---|---|---|---|
| book|2x | cost | 10.92% | 16.21% | 0.94 | 78.5% |
| book|3x | cost | 10.88% | 16.19% | 0.94 | 78.5% |
| book|0x | cost | 11.04% | 16.14% | 0.95 | 78.5% |
| book|stress | fill | 10.91% | 16.23% | 0.95 | 78.5% |
| book_level|balanced | variant | 7.39% | 11.74% | 0.91 | 53.9% |
| book_level|conservative | variant | 3.53% | 6.28% | 0.84 | 27.2% |
| book_offset|5 | variant | 10.95% | 16.23% | 0.95 | 78.5% |
| book_offset|10 | variant | 11.19% | 16.16% | 0.96 | 78.3% |
| book_offset|15 | variant | 10.92% | 16.20% | 0.94 | 78.4% |
| book_offset|20 | variant | 10.96% | 16.20% | 0.94 | 78.4% |
