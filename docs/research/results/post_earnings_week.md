# post_earnings_week: results of every run on record

Written 2026-12-09T14:56:54+00:00 by `scripts/export_results.py` from the reports on the research Mac. No rule was re-run. Pre-registration: `docs/prereg/post_earnings_week.md`. Family in gate v3: earnings_drift.

- Trials logged: 7 configurations for this rule, 7 for its family, 10,890 in the whole registry.
- The research window is 2017-05-01 to 2024-12-31. A run's own window may go on into what is now the hold-out; those runs were made before it was frozen.
- Gate v3 marks for these runs: [`gate_v3_rescore.md`](gate_v3_rescore.md).
- Pages the run scripts wrote themselves, copied unchanged: [`experiments_oneshots_summary.md`](as_reported/experiments_oneshots_summary.md).

## oneshots, point_in_time

Report `oneshots_post_earnings_week_20261130T092440.json`, run 2026-11-30T09:24:40.820669+00:00 at code `671bd5d`. Account `post_earnings_week|base|1x|cap100`. Engine: research_harness. Universe: point_in_time. Cost model: 1.0. SPY series: spy_not_stated. Stocks in the view: 713.

Status as the report states it: PROVISIONAL (decision 15): research harness of #113, cost model v1; a one-shot can fail here, it cannot pass (the go/no-go run is the engine with `SimBroker`)

| Window | CAGR | Max drawdown | Sharpe | Mean exposure | SPY: CAGR / drawdown | SPY at the rule's exposure: CAGR / drawdown | Return above it a year (t) | Alpha a year (t) | Beta | Costs a year |
|---|---|---|---|---|---|---|---|---|---|---|
| As run: 2017-05-01 to 2024-12-31 | 5.17% | 23.53% | 0.45 | 42% | 14.39% / 33.78% | 6.99% / 17.46% | -1.37% (-0.51) | -0.96% (-0.25) | 0.45 | 0.95% |
| Research window: 2017-05-01 to 2024-12-31 | 5.17% | 23.53% | 0.45 | 42% | 14.39% / 33.78% | 6.99% / 17.46% | -1.37% (-0.51) | -0.96% (-0.25) | 0.45 | 0.95% |

- Idle cash, both versions (research window): bills paid 2.32% a year and 58% of the account was idle. At 0%: CAGR 5.17%, Sharpe 0.45, alpha -0.96% (t -0.25). In bills: CAGR 6.58%, Sharpe above bills 0.38, alpha -0.89% (t -0.23). SPY's Sharpe above bills: 0.70.
- Matched random control: percentile 45.6 of 2000 runs, p 0.5442; kind exposure_matched; drew from: universe; drawdown percentile not in the report.
- Gate v2 marks as the report stored them: 1: pass; 2: fail; 3: fail; 4: fail; 5: fail; 6: fail.
- The report's own verdict line: post_earnings_week: FAIL (mark 2, 3, 4, 5, 6).

### Neighbours (the plateau check)

Research window. "Against the frozen rule" is the neighbour's CAGR minus the frozen rule's.

| Neighbour | What it changes | CAGR | Against the frozen rule | Max drawdown | Sharpe | Mean exposure | Return above SPY at its exposure (t) | Alpha (t) | Beta |
|---|---|---|---|---|---|---|---|---|---|
| day2 | - | 4.13% | -1.03 points | 24.60% | 0.38 | 42% | -2.46% (-0.89) | -1.86% (-0.48) | 0.45 |
| hold10 | - | 5.71% | +0.54 points | 32.22% | 0.43 | 57% | -2.14% (-0.76) | -2.90% (-0.76) | 0.64 |
| top10pct | - | 3.70% | -1.47 points | 16.71% | 0.40 | 27% | -1.04% (-0.51) | -0.54% (-0.16) | 0.31 |
| slots20 | - | 4.81% | -0.35 points | 16.72% | 0.54 | 30% | 0.12% (0.07) | 0.46% (0.16) | 0.31 |

### Other accounts of the same report (the report's own numbers)

| Account | Role | CAGR | Max drawdown | Sharpe | Mean exposure |
|---|---|---|---|---|---|
| post_earnings_week|base|0x|cap100 | cost | 6.13% | 23.31% | 0.52 | 41.5% |
| post_earnings_week|base|2x|cap100 | cost | 4.25% | 23.71% | 0.38 | 41.5% |
| post_earnings_week|base|3x|cap100 | cost | 3.30% | 24.86% | 0.31 | 41.5% |
| post_earnings_week|stress|0x|cap100 | cost | 2.78% | 30.22% | 0.27 | 41.5% |
| post_earnings_week|stress|1x|cap100 | fill | 0.98% | 33.52% | 0.14 | 41.5% |
| post_earnings_week|stress|2x|cap100 | cost | -0.77% | 36.92% | 0.01 | 41.5% |
| post_earnings_week|stress|3x|cap100 | cost | -2.46% | 40.08% | -0.12 | 41.5% |
| post_earnings_week|base|1x|cap30 | exposure | 1.35% | 11.52% | 0.25 | 19.5% |
| post_earnings_week|base|1x|cap60 | exposure | 4.17% | 15.73% | 0.47 | 31.3% |
