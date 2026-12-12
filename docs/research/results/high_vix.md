# high_vix: results of every run on record

Written 2026-12-09T14:56:54+00:00 by `scripts/export_results.py` from the reports on the research Mac. No rule was re-run. Pre-registration: none (a version of another rule, or a study). Family in gate v3: none.

- Trials logged: 0 configurations for this rule, 0 for its family, 10,890 in the whole registry.
- The research window is 2017-05-01 to 2024-12-31. A run's own window may go on into what is now the hold-out; those runs were made before it was frozen.
- Gate v3 marks for these runs: [`gate_v3_rescore.md`](gate_v3_rescore.md).

## walkforward, today

Report `walkforward_balanced_wf_A_exp-high_vix_20261112T115122.json`, run 2026-11-12T11:51:22+00:00 at code `23e8faf`. Account `high_vix|default`. Engine: research_harness. Universe: today. Cost model: 1.0. SPY series: spy_total_return.

| Window | CAGR | Max drawdown | Sharpe | Mean exposure | SPY: CAGR / drawdown | SPY at the rule's exposure: CAGR / drawdown | Return above it a year (t) | Alpha a year (t) | Beta | Costs a year |
|---|---|---|---|---|---|---|---|---|---|---|
| As run: 2017-05-01 to 2026-11-06 | -1.68% | 17.40% | -0.62 | n/a | 14.37% / 33.78% | n/a / n/a | n/a (n/a) | -2.18% (-2.73) | 0.03 | n/a |
| Research window: 2017-05-01 to 2024-12-31 | -2.00% | 17.40% | -0.70 | n/a | 14.39% / 33.78% | n/a / n/a | n/a (n/a) | -2.57% (-2.79) | 0.04 | n/a |

- Idle cash: bills paid 2.32% a year. No exposure series, so interest cannot be added; the simulated curve's Sharpe above bills is -1.52.
- Matched random control: none in this report.
- Gate v2 marks: none stored in this report.

### Other accounts of the same report (the report's own numbers)

| Account | Role | CAGR | Max drawdown | Sharpe | Mean exposure |
|---|---|---|---|---|---|
| high_vix|tuned | variant | n/a | 27.51% | -1.17 | n/a |

## walkforward, today, costs v1

Report `walkforward_balanced_wf_A_exp-high_vix_20261126T150649.json`, run 2026-11-26T15:06:49+00:00 at code `ecbfb40`. Account `high_vix|default`. Engine: research_harness. Universe: today. Cost model: v1. SPY series: spy_total_return.

| Window | CAGR | Max drawdown | Sharpe | Mean exposure | SPY: CAGR / drawdown | SPY at the rule's exposure: CAGR / drawdown | Return above it a year (t) | Alpha a year (t) | Beta | Costs a year |
|---|---|---|---|---|---|---|---|---|---|---|
| As run: 2017-05-01 to 2024-12-31 | -2.00% | 17.40% | -0.70 | 0% | 14.39% / 33.78% | 0.00% / 0.00% | -1.98% (-2.16) | -2.57% (-2.79) | 0.04 | n/a |
| Research window: 2017-05-01 to 2024-12-31 | -2.00% | 17.40% | -0.70 | 0% | 14.39% / 33.78% | 0.00% / 0.00% | -1.98% (-2.16) | -2.57% (-2.79) | 0.04 | n/a |

- Idle cash, both versions (research window): bills paid 2.32% a year and 100% of the account was idle. At 0%: CAGR -2.00%, Sharpe -0.70, alpha -2.57% (t -2.79). In bills: CAGR 0.27%, Sharpe above bills -0.70, alpha -2.48% (t -2.71). SPY's Sharpe above bills: 0.70.
- Matched random control: none in this report.
- Gate v2 marks: none stored in this report.

### Other accounts of the same report (the report's own numbers)

| Account | Role | CAGR | Max drawdown | Sharpe | Mean exposure |
|---|---|---|---|---|---|
| high_vix|tuned | variant | n/a | 19.09% | -1.01 | n/a |
