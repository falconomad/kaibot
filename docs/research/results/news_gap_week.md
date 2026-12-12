# news_gap_week: results of every run on record

Written 2026-12-09T14:56:54+00:00 by `scripts/export_results.py` from the reports on the research Mac. No rule was re-run. Pre-registration: `docs/prereg/news_gap_week.md`. Family in gate v3: news_drift.

- Trials logged: 6 configurations for this rule, 12 for its family, 10,890 in the whole registry.
- The research window is 2017-05-01 to 2024-12-31. A run's own window may go on into what is now the hold-out; those runs were made before it was frozen.
- Gate v3 marks for these runs: [`gate_v3_rescore.md`](gate_v3_rescore.md).
- Pages the run scripts wrote themselves, copied unchanged: [`experiments_oneshots_summary.md`](as_reported/experiments_oneshots_summary.md).

## oneshots, point_in_time

Report `oneshots_news_gap_week_20261130T094056.json`, run 2026-11-30T09:40:56.413617+00:00 at code `671bd5d`. Account `news_gap_week|base|1x|cap100`. Engine: research_harness. Universe: point_in_time. Cost model: 1.0. SPY series: spy_not_stated. Stocks in the view: 713.

Status as the report states it: PROVISIONAL (decision 15): research harness of #113, cost model v1; a one-shot can fail here, it cannot pass (the go/no-go run is the engine with `SimBroker`)

| Window | CAGR | Max drawdown | Sharpe | Mean exposure | SPY: CAGR / drawdown | SPY at the rule's exposure: CAGR / drawdown | Return above it a year (t) | Alpha a year (t) | Beta | Costs a year |
|---|---|---|---|---|---|---|---|---|---|---|
| As run: 2017-05-01 to 2024-12-31 | 1.10% | 13.94% | 0.24 | 11% | 14.39% / 33.78% | 2.06% / 6.86% | -0.86% (-0.58) | 0.11% (0.06) | 0.07 | 0.23% |
| Research window: 2017-05-01 to 2024-12-31 | 1.10% | 13.94% | 0.24 | 11% | 14.39% / 33.78% | 2.06% / 6.86% | -0.86% (-0.58) | 0.11% (0.06) | 0.07 | 0.23% |

- Idle cash, both versions (research window): bills paid 2.32% a year and 89% of the account was idle. At 0%: CAGR 1.10%, Sharpe 0.24, alpha 0.11% (t 0.06). In bills: CAGR 3.17%, Sharpe above bills 0.19, alpha 0.01% (t 0.01). SPY's Sharpe above bills: 0.70.
- Matched random control: percentile 39.5 of 2000 runs, p 0.6052; kind exposure_matched; drew from: universe; drawdown percentile not in the report.
- Gate v2 marks as the report stored them: 1: fail; 2: fail; 3: fail; 4: fail; 5: cannot be judged yet (provisional data); 6: fail.
- The report's own verdict line: news_gap_week: FAIL (mark 1, 2, 3, 4, 6, control).

### Neighbours (the plateau check)

Research window. "Against the frozen rule" is the neighbour's CAGR minus the frozen rule's.

| Neighbour | What it changes | CAGR | Against the frozen rule | Max drawdown | Sharpe | Mean exposure | Return above SPY at its exposure (t) | Alpha (t) | Beta |
|---|---|---|---|---|---|---|---|---|---|
| move2 | - | 1.25% | +0.14 points | 9.95% | 0.31 | 7% | -0.18% (-0.14) | 0.55% (0.39) | 0.05 |
| relvol2 | - | -0.81% | -1.91 points | 51.47% | 0.02 | 36% | -4.86% (-1.23) | -6.60% (-1.18) | 0.46 |
| hold10 | - | 2.64% | +1.54 points | 13.08% | 0.41 | 21% | 0.19% (0.09) | 0.57% (0.24) | 0.15 |
| info8k | - | -1.71% | -2.82 points | 15.04% | -0.57 | 4% | -2.14% (-2.22) | -2.17% (-1.93) | 0.03 |

### Other accounts of the same report (the report's own numbers)

| Account | Role | CAGR | Max drawdown | Sharpe | Mean exposure |
|---|---|---|---|---|---|
| news_gap_week|base|0x|cap100 | cost | 1.31% | 13.70% | 0.29 | 10.6% |
| news_gap_week|base|2x|cap100 | cost | 0.90% | 14.04% | 0.20 | 10.6% |
| news_gap_week|base|3x|cap100 | cost | 0.66% | 14.22% | 0.16 | 10.6% |
| news_gap_week|stress|0x|cap100 | cost | -0.78% | 17.75% | -0.12 | 10.6% |
| news_gap_week|stress|1x|cap100 | fill | -1.17% | 18.06% | -0.20 | 10.6% |
| news_gap_week|stress|2x|cap100 | cost | -1.60% | 18.98% | -0.28 | 10.6% |
| news_gap_week|stress|3x|cap100 | cost | -2.02% | 20.53% | -0.37 | 10.6% |
