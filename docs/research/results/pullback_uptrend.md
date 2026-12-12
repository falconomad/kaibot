# pullback_uptrend: results of every run on record

Written 2026-12-09T14:56:54+00:00 by `scripts/export_results.py` from the reports on the research Mac. No rule was re-run. Pre-registration: `docs/prereg/pullback_uptrend.md`. Family in gate v3: short_term_reversal.

- Trials logged: 8 configurations for this rule, 18 for its family, 10,890 in the whole registry.
- The research window is 2017-05-01 to 2024-12-31. A run's own window may go on into what is now the hold-out; those runs were made before it was frozen.
- Gate v3 marks for these runs: [`gate_v3_rescore.md`](gate_v3_rescore.md).
- Pages the run scripts wrote themselves, copied unchanged: [`experiments_oneshots_summary.md`](as_reported/experiments_oneshots_summary.md).

## oneshots, point_in_time

Report `oneshots_pullback_uptrend_20261130T085634.json`, run 2026-11-30T08:56:34.783825+00:00 at code `671bd5d`. Account `pullback_uptrend|base|1x|cap100`. Engine: research_harness. Universe: point_in_time. Cost model: 1.0. SPY series: spy_not_stated. Stocks in the view: 713.

Status as the report states it: PROVISIONAL (decision 15): research harness of #113, cost model v1; a one-shot can fail here, it cannot pass (the go/no-go run is the engine with `SimBroker`)

| Window | CAGR | Max drawdown | Sharpe | Mean exposure | SPY: CAGR / drawdown | SPY at the rule's exposure: CAGR / drawdown | Return above it a year (t) | Alpha a year (t) | Beta | Costs a year |
|---|---|---|---|---|---|---|---|---|---|---|
| As run: 2017-05-01 to 2024-12-31 | 7.86% | 19.25% | 0.70 | 54% | 14.39% / 33.78% | 8.59% / 16.94% | -0.42% (-0.14) | 2.29% (0.72) | 0.39 | 1.44% |
| Research window: 2017-05-01 to 2024-12-31 | 7.86% | 19.25% | 0.70 | 54% | 14.39% / 33.78% | 8.59% / 16.94% | -0.42% (-0.14) | 2.29% (0.72) | 0.39 | 1.44% |

- Idle cash, both versions (research window): bills paid 2.32% a year and 46% of the account was idle. At 0%: CAGR 7.86%, Sharpe 0.70, alpha 2.29% (t 0.72). In bills: CAGR 8.97%, Sharpe above bills 0.59, alpha 1.93% (t 0.61). SPY's Sharpe above bills: 0.70.
- Matched random control: percentile 83.0 of 2000 runs, p 0.1704; kind exposure_matched; drew from: candidate_pool; drawdown percentile not in the report.
- Gate v2 marks as the report stored them: 1: pass; 2: fail; 3: fail; 4: fail; 5: fail; 6: fail.
- The report's own verdict line: pullback_uptrend: FAIL (mark 2, 3, 4, 5, 6).

### Neighbours (the plateau check)

Research window. "Against the frozen rule" is the neighbour's CAGR minus the frozen rule's.

| Neighbour | What it changes | CAGR | Against the frozen rule | Max drawdown | Sharpe | Mean exposure | Return above SPY at its exposure (t) | Alpha (t) | Beta |
|---|---|---|---|---|---|---|---|---|---|
| rsi5 | - | 6.78% | -1.08 points | 21.33% | 0.67 | 48% | 0.65% (0.23) | 1.75% (0.59) | 0.36 |
| rsi15 | - | 8.60% | +0.74 points | 19.32% | 0.75 | 56% | -0.75% (-0.24) | 2.65% (0.85) | 0.42 |
| slots10 | - | 12.96% | +5.10 points | 33.43% | 0.80 | 83% | 1.40% (0.36) | 3.67% (0.87) | 0.66 |
| no_sma5 | - | 7.86% | +0.00 points | 19.25% | 0.70 | 54% | -0.42% (-0.14) | 2.29% (0.72) | 0.39 |
| sma150 | - | 6.50% | -1.36 points | 20.02% | 0.61 | 54% | -1.55% (-0.52) | 1.25% (0.41) | 0.38 |

### Other accounts of the same report (the report's own numbers)

| Account | Role | CAGR | Max drawdown | Sharpe | Mean exposure |
|---|---|---|---|---|---|
| pullback_uptrend|base|0x|cap100 | cost | 9.30% | 17.05% | 0.82 | 54.3% |
| pullback_uptrend|base|2x|cap100 | cost | 6.43% | 21.96% | 0.59 | 54.3% |
| pullback_uptrend|base|3x|cap100 | cost | 4.99% | 24.91% | 0.47 | 54.2% |
| pullback_uptrend|stress|0x|cap100 | cost | 9.30% | 17.05% | 0.82 | 54.3% |
| pullback_uptrend|stress|1x|cap100 | fill | 6.43% | 21.96% | 0.59 | 54.3% |
| pullback_uptrend|stress|2x|cap100 | cost | 3.65% | 27.36% | 0.36 | 54.2% |
| pullback_uptrend|stress|3x|cap100 | cost | 1.00% | 32.33% | 0.14 | 54.2% |
| pullback_uptrend|base|1x|cap30 | exposure | 3.78% | 13.46% | 0.57 | 28.1% |
| pullback_uptrend|base|1x|cap60 | exposure | 7.86% | 19.24% | 0.70 | 54.3% |
