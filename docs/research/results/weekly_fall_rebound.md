# weekly_fall_rebound: results of every run on record

Written 2026-12-09T14:56:54+00:00 by `scripts/export_results.py` from the reports on the research Mac. No rule was re-run. Pre-registration: `docs/prereg/weekly_fall_rebound.md`. Family in gate v3: short_term_reversal.

- Trials logged: 10 configurations for this rule, 18 for its family, 10,890 in the whole registry.
- The research window is 2017-05-01 to 2024-12-31. A run's own window may go on into what is now the hold-out; those runs were made before it was frozen.
- Gate v3 marks for these runs: [`gate_v3_rescore.md`](gate_v3_rescore.md).
- Pages the run scripts wrote themselves, copied unchanged: [`experiments_oneshots_summary.md`](as_reported/experiments_oneshots_summary.md).

## oneshots, point_in_time

Report `oneshots_weekly_fall_rebound_20261130T093109.json`, run 2026-11-30T09:31:09.118607+00:00 at code `671bd5d`. Account `weekly_fall_rebound|base|1x|cap100`. Engine: research_harness. Universe: point_in_time. Cost model: 1.0. SPY series: spy_not_stated. Stocks in the view: 713.

Status as the report states it: PROVISIONAL (decision 15): research harness of #113, cost model v1; a one-shot can fail here, it cannot pass (the go/no-go run is the engine with `SimBroker`)

| Window | CAGR | Max drawdown | Sharpe | Mean exposure | SPY: CAGR / drawdown | SPY at the rule's exposure: CAGR / drawdown | Return above it a year (t) | Alpha a year (t) | Beta | Costs a year |
|---|---|---|---|---|---|---|---|---|---|---|
| As run: 2017-05-01 to 2024-12-31 | 7.58% | 53.34% | 0.43 | 24% | 14.39% / 33.78% | 5.61% / 26.46% | 4.00% (0.59) | -1.30% (-0.17) | 0.76 | 0.84% |
| Research window: 2017-05-01 to 2024-12-31 | 7.58% | 53.34% | 0.43 | 24% | 14.39% / 33.78% | 5.61% / 26.46% | 4.00% (0.59) | -1.30% (-0.17) | 0.76 | 0.84% |

- Idle cash, both versions (research window): bills paid 2.32% a year and 76% of the account was idle. At 0%: CAGR 7.58%, Sharpe 0.43, alpha -1.30% (t -0.17). In bills: CAGR 9.50%, Sharpe above bills 0.40, alpha -0.09% (t -0.01). SPY's Sharpe above bills: 0.70.
- Matched random control: percentile 74.5 of 2000 runs, p 0.2554; kind exposure_matched; drew from: candidate_pool; drawdown percentile not in the report.
- Gate v2 marks as the report stored them: 1: pass; 2: fail; 3: fail; 4: fail; 5: fail; 6: fail.
- The report's own verdict line: weekly_fall_rebound: FAIL (mark 2, 3, 4, 5, 6); weekly_fall_rebound_20: FAIL (mark 2, 3, 4, 5).

### Neighbours (the plateau check)

Research window. "Against the frozen rule" is the neighbour's CAGR minus the frozen rule's.

| Neighbour | What it changes | CAGR | Against the frozen rule | Max drawdown | Sharpe | Mean exposure | Return above SPY at its exposure (t) | Alpha (t) | Beta |
|---|---|---|---|---|---|---|---|---|---|
| fall10 | - | 8.77% | +1.19 points | 59.75% | 0.43 | 59% | 2.33% (0.29) | -3.73% (-0.47) | 1.10 |
| fall20 | - | 8.17% | +0.59 points | 50.56% | 0.48 | 10% | 5.97% (0.90) | 2.11% (0.27) | 0.53 |
| slots5 | - | 11.03% | +3.45 points | 45.55% | 0.56 | 28% | 6.75% (0.97) | 2.71% (0.37) | 0.69 |
| market_filter | - | 2.32% | -5.26 points | 31.09% | 0.27 | 15% | -1.35% (-0.45) | 0.16% (0.05) | 0.18 |

### Other accounts of the same report (the report's own numbers)

| Account | Role | CAGR | Max drawdown | Sharpe | Mean exposure |
|---|---|---|---|---|---|
| weekly_fall_rebound|base|0x|cap100 | cost | 8.41% | 52.78% | 0.46 | 24.3% |
| weekly_fall_rebound|base|2x|cap100 | cost | 6.71% | 53.93% | 0.39 | 24.3% |
| weekly_fall_rebound|base|3x|cap100 | cost | 5.87% | 54.47% | 0.36 | 24.3% |
| weekly_fall_rebound|stress|0x|cap100 | cost | 10.87% | 62.68% | 0.53 | 24.3% |
| weekly_fall_rebound|stress|1x|cap100 | fill | 9.09% | 63.57% | 0.46 | 24.3% |
| weekly_fall_rebound|stress|2x|cap100 | cost | 7.35% | 64.43% | 0.40 | 24.3% |
| weekly_fall_rebound|stress|3x|cap100 | cost | 5.68% | 65.30% | 0.34 | 24.3% |
| weekly_fall_rebound|base|1x|cap30 | exposure | 4.26% | 23.11% | 0.44 | 13.5% |
| weekly_fall_rebound|base|1x|cap60 | exposure | 7.34% | 40.08% | 0.49 | 19.8% |

## oneshots, point_in_time (version weekly_fall_rebound_20)

Report `oneshots_weekly_fall_rebound_20261130T093109.json`, run 2026-11-30T09:31:09.118607+00:00 at code `671bd5d`. Account `weekly_fall_rebound_20|base|1x|cap100`. Engine: research_harness. Universe: point_in_time. Cost model: 1.0. SPY series: spy_not_stated. Stocks in the view: 713.

Status as the report states it: PROVISIONAL (decision 15): research harness of #113, cost model v1; a one-shot can fail here, it cannot pass (the go/no-go run is the engine with `SimBroker`)

| Window | CAGR | Max drawdown | Sharpe | Mean exposure | SPY: CAGR / drawdown | SPY at the rule's exposure: CAGR / drawdown | Return above it a year (t) | Alpha a year (t) | Beta | Costs a year |
|---|---|---|---|---|---|---|---|---|---|---|
| As run: 2017-05-01 to 2024-12-31 | 11.91% | 54.65% | 0.55 | 59% | 14.39% / 33.78% | 9.39% / 29.47% | 4.93% (0.72) | -0.37% (-0.05) | 1.01 | 0.49% |
| Research window: 2017-05-01 to 2024-12-31 | 11.91% | 54.65% | 0.55 | 59% | 14.39% / 33.78% | 9.39% / 29.47% | 4.93% (0.72) | -0.37% (-0.05) | 1.01 | 0.49% |

- Idle cash, both versions (research window): bills paid 2.32% a year and 41% of the account was idle. At 0%: CAGR 11.91%, Sharpe 0.55, alpha -0.37% (t -0.05). In bills: CAGR 12.97%, Sharpe above bills 0.50, alpha 0.60% (t 0.09). SPY's Sharpe above bills: 0.70.
- Matched random control: percentile 72.9 of 2000 runs, p 0.2714; kind exposure_matched; drew from: candidate_pool; drawdown percentile not in the report.
- Gate v2 marks as the report stored them: 1: pass; 2: fail; 3: fail; 4: fail; 5: fail; 6: cannot be judged yet (provisional data).
- The report's own verdict line: weekly_fall_rebound: FAIL (mark 2, 3, 4, 5, 6); weekly_fall_rebound_20: FAIL (mark 2, 3, 4, 5).

### Other accounts of the same report (the report's own numbers)

| Account | Role | CAGR | Max drawdown | Sharpe | Mean exposure |
|---|---|---|---|---|---|
| weekly_fall_rebound_20|base|0x|cap100 | cost | 12.47% | 54.57% | 0.57 | 59.4% |
| weekly_fall_rebound_20|base|2x|cap100 | cost | 11.37% | 54.68% | 0.53 | 59.4% |
| weekly_fall_rebound_20|base|3x|cap100 | cost | 10.86% | 54.76% | 0.51 | 59.4% |
| weekly_fall_rebound_20|stress|0x|cap100 | cost | 13.21% | 57.01% | 0.58 | 59.4% |
| weekly_fall_rebound_20|stress|1x|cap100 | fill | 12.18% | 57.06% | 0.55 | 59.5% |
| weekly_fall_rebound_20|stress|2x|cap100 | cost | 11.10% | 57.17% | 0.52 | 59.5% |
| weekly_fall_rebound_20|stress|3x|cap100 | cost | 10.11% | 57.18% | 0.48 | 59.5% |
| weekly_fall_rebound_20|base|1x|cap30 | exposure | 1.85% | 28.05% | 0.22 | 24.2% |
| weekly_fall_rebound_20|base|1x|cap60 | exposure | 9.25% | 37.75% | 0.57 | 42.6% |
