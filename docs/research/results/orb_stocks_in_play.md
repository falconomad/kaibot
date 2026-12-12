# orb_stocks_in_play: results of every run on record

Written 2026-12-09T14:56:54+00:00 by `scripts/export_results.py` from the reports on the research Mac. No rule was re-run. Pre-registration: `docs/prereg/orb_stocks_in_play.md`. Family in gate v3: opening_range_breakout.

- Trials logged: 4 configurations for this rule, 4 for its family, 10,890 in the whole registry.
- The research window is 2017-05-01 to 2024-12-31. A run's own window may go on into what is now the hold-out; those runs were made before it was frozen.
- Gate v3 marks for these runs: [`gate_v3_rescore.md`](gate_v3_rescore.md).
- Pages the run scripts wrote themselves, copied unchanged: [`experiments_oneshots_summary.md`](as_reported/experiments_oneshots_summary.md).

## oneshots, today

Report `oneshots_orb_stocks_in_play_20261126T153534.json`, run 2026-11-26T15:35:34.153851+00:00 at code `2744cf6`. Account `orb_stocks_in_play`. Engine: research_harness. Universe: today. Cost model: None. SPY series: spy_total_return.

Status as the report states it: PROVISIONAL (decision 15): research harness of #113 on today's stock list (survivorship bias), cost model v1; a one-shot can fail here, it cannot pass (the go/no-go run is the engine with `SimBroker`)

| Window | CAGR | Max drawdown | Sharpe | Mean exposure | SPY: CAGR / drawdown | SPY at the rule's exposure: CAGR / drawdown | Return above it a year (t) | Alpha a year (t) | Beta | Costs a year |
|---|---|---|---|---|---|---|---|---|---|---|
| As run: 2017-05-01 to 2024-12-31 | -16.28% | 74.38% | -11.45 | 0% | 14.39% / 33.78% | 0.00% / 0.00% | -17.75% (-31.46) | -18.02% (-33.50) | 0.02 | n/a |
| Research window: 2017-05-01 to 2024-12-31 | -16.28% | 74.38% | -11.45 | 0% | 14.39% / 33.78% | 0.00% / 0.00% | -17.75% (-31.46) | -18.02% (-33.50) | 0.02 | n/a |

- Idle cash, both versions (research window): bills paid 2.32% a year and 100% of the account was idle. At 0%: CAGR -16.28%, Sharpe -11.45, alpha -18.02% (t -33.50). In bills: CAGR -14.33%, Sharpe above bills -11.45, alpha -17.98% (t -33.36). SPY's Sharpe above bills: 0.70.
- Matched random control: none in this report.
- Gate v2 marks: none stored in this report.

### Neighbours (the plateau check)

Research window. "Against the frozen rule" is the neighbour's CAGR minus the frozen rule's.

| Neighbour | What it changes | CAGR | Against the frozen rule | Max drawdown | Sharpe | Mean exposure | Return above SPY at its exposure (t) | Alpha (t) | Beta |
|---|---|---|---|---|---|---|---|---|---|
| top10 | - | -17.88% | -1.61 points | 77.92% | -9.88 | 0% | -19.68% (-25.68) | -19.90% (-26.58) | 0.01 |
| top40 | - | -13.79% | +2.48 points | 67.94% | -11.66 | 0% | -14.83% (-31.95) | -15.14% (-35.54) | 0.02 |
| stop20 | - | -13.83% | +2.45 points | 68.04% | -5.17 | 0% | -14.84% (-15.22) | -15.65% (-17.49) | 0.05 |
