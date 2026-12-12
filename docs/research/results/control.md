# control: results of every run on record

Written 2026-12-09T14:56:54+00:00 by `scripts/export_results.py` from the reports on the research Mac. No rule was re-run. Pre-registration: none (a version of another rule, or a study). Family in gate v3: none.

- Trials logged: 0 configurations for this rule, 0 for its family, 10,890 in the whole registry.
- The research window is 2017-05-01 to 2024-12-31. A run's own window may go on into what is now the hold-out; those runs were made before it was frozen.
- Gate v3 marks for these runs: [`gate_v3_rescore.md`](gate_v3_rescore.md).

## walkforward, today

Report `walkforward_balanced_wf_A_exp-control_20261112T112013.json`, run 2026-11-12T11:20:13+00:00 at code `23e8faf`. Account `control|default`. Engine: research_harness. Universe: today. Cost model: 1.0. SPY series: spy_total_return.

| Window | CAGR | Max drawdown | Sharpe | Mean exposure | SPY: CAGR / drawdown | SPY at the rule's exposure: CAGR / drawdown | Return above it a year (t) | Alpha a year (t) | Beta | Costs a year |
|---|---|---|---|---|---|---|---|---|---|---|
| As run: 2017-05-01 to 2026-11-06 | -13.83% | 75.84% | -2.47 | n/a | 14.37% / 33.78% | n/a / n/a | n/a (n/a) | -16.16% (-8.61) | 0.10 | n/a |
| Research window: 2017-05-01 to 2024-12-31 | -13.51% | 67.73% | -2.51 | n/a | 14.39% / 33.78% | n/a / n/a | n/a (n/a) | -15.90% (-8.05) | 0.10 | n/a |

- Idle cash: bills paid 2.32% a year. No exposure series, so interest cannot be added; the simulated curve's Sharpe above bills is -2.91.
- Matched random control: none in this report.
- Gate v2 marks: none stored in this report.

### Other accounts of the same report (the report's own numbers)

| Account | Role | CAGR | Max drawdown | Sharpe | Mean exposure |
|---|---|---|---|---|---|
| control|tuned | variant | n/a | 59.69% | -1.81 | n/a |

## walkforward, today, costs v1

Report `walkforward_balanced_wf_A_exp-control_20261126T150329.json`, run 2026-11-26T15:03:29+00:00 at code `ecbfb40`. Account `control|default`. Engine: research_harness. Universe: today. Cost model: v1. SPY series: spy_total_return.

| Window | CAGR | Max drawdown | Sharpe | Mean exposure | SPY: CAGR / drawdown | SPY at the rule's exposure: CAGR / drawdown | Return above it a year (t) | Alpha a year (t) | Beta | Costs a year |
|---|---|---|---|---|---|---|---|---|---|---|
| As run: 2017-05-01 to 2024-12-31 | -13.51% | 67.73% | -2.51 | 0% | 14.39% / 33.78% | 0.00% / 0.00% | -14.35% (-7.07) | -15.90% (-8.05) | 0.10 | n/a |
| Research window: 2017-05-01 to 2024-12-31 | -13.51% | 67.73% | -2.51 | 0% | 14.39% / 33.78% | 0.00% / 0.00% | -14.35% (-7.07) | -15.90% (-8.05) | 0.10 | n/a |

- Idle cash, both versions (research window): bills paid 2.32% a year and 100% of the account was idle. At 0%: CAGR -13.51%, Sharpe -2.51, alpha -15.90% (t -8.05). In bills: CAGR -11.51%, Sharpe above bills -2.51, alpha -15.66% (t -7.99). SPY's Sharpe above bills: 0.70.
- Matched random control: none in this report.
- Gate v2 marks: none stored in this report.

### Other accounts of the same report (the report's own numbers)

| Account | Role | CAGR | Max drawdown | Sharpe | Mean exposure |
|---|---|---|---|---|---|
| control|tuned | variant | n/a | 52.91% | -1.88 | n/a |
