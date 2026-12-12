# mornings: results of every run on record

Written 2026-12-09T14:56:54+00:00 by `scripts/export_results.py` from the reports on the research Mac. No rule was re-run. Pre-registration: none (a version of another rule, or a study). Family in gate v3: none.

- Trials logged: 0 configurations for this rule, 0 for its family, 10,890 in the whole registry.
- The research window is 2017-05-01 to 2024-12-31. A run's own window may go on into what is now the hold-out; those runs were made before it was frozen.
- Gate v3 marks for these runs: [`gate_v3_rescore.md`](gate_v3_rescore.md).

## walkforward, today

Report `walkforward_balanced_wf_A_exp-mornings_20261112T113047.json`, run 2026-11-12T11:30:47+00:00 at code `23e8faf`. Account `mornings|default`. Engine: research_harness. Universe: today. Cost model: 1.0. SPY series: spy_total_return.

| Window | CAGR | Max drawdown | Sharpe | Mean exposure | SPY: CAGR / drawdown | SPY at the rule's exposure: CAGR / drawdown | Return above it a year (t) | Alpha a year (t) | Beta | Costs a year |
|---|---|---|---|---|---|---|---|---|---|---|
| As run: 2017-05-01 to 2026-11-06 | -6.93% | 50.38% | -1.41 | n/a | 14.37% / 33.78% | n/a / n/a | n/a (n/a) | -8.07% (-5.19) | 0.07 | n/a |
| Research window: 2017-05-01 to 2024-12-31 | -6.99% | 43.72% | -1.49 | n/a | 14.39% / 33.78% | n/a / n/a | n/a (n/a) | -8.18% (-5.08) | 0.07 | n/a |

- Idle cash: bills paid 2.32% a year. No exposure series, so interest cannot be added; the simulated curve's Sharpe above bills is -1.96.
- Matched random control: none in this report.
- Gate v2 marks: none stored in this report.

### Other accounts of the same report (the report's own numbers)

| Account | Role | CAGR | Max drawdown | Sharpe | Mean exposure |
|---|---|---|---|---|---|
| mornings|tuned | variant | n/a | 40.49% | -1.19 | n/a |

## walkforward, today, costs v1

Report `walkforward_balanced_wf_A_exp-mornings_20261126T151014.json`, run 2026-11-26T15:10:14+00:00 at code `ecbfb40`. Account `mornings|default`. Engine: research_harness. Universe: today. Cost model: v1. SPY series: spy_total_return.

| Window | CAGR | Max drawdown | Sharpe | Mean exposure | SPY: CAGR / drawdown | SPY at the rule's exposure: CAGR / drawdown | Return above it a year (t) | Alpha a year (t) | Beta | Costs a year |
|---|---|---|---|---|---|---|---|---|---|---|
| As run: 2017-05-01 to 2024-12-31 | -6.99% | 43.72% | -1.49 | 0% | 14.39% / 33.78% | 0.00% / 0.00% | -7.13% (-4.38) | -8.18% (-5.08) | 0.07 | n/a |
| Research window: 2017-05-01 to 2024-12-31 | -6.99% | 43.72% | -1.49 | 0% | 14.39% / 33.78% | 0.00% / 0.00% | -7.13% (-4.38) | -8.18% (-5.08) | 0.07 | n/a |

- Idle cash, both versions (research window): bills paid 2.32% a year and 100% of the account was idle. At 0%: CAGR -6.99%, Sharpe -1.49, alpha -8.18% (t -5.08). In bills: CAGR -4.83%, Sharpe above bills -1.49, alpha -8.02% (t -5.00). SPY's Sharpe above bills: 0.70.
- Matched random control: none in this report.
- Gate v2 marks: none stored in this report.

### Other accounts of the same report (the report's own numbers)

| Account | Role | CAGR | Max drawdown | Sharpe | Mean exposure |
|---|---|---|---|---|---|
| mornings|tuned | variant | n/a | 37.08% | -1.31 | n/a |
