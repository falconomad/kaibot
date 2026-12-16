# Research results in the repository (M11 tickets 2.1 and 2.2)

The ten-year results are written by the research scripts into `data/reports` on the research Mac. `data/` is not
in git, so until now the numbers lived on one machine and in issue comments. This folder is where they are
committed.

The pages are written by two scripts that must run where `data/reports` is. Neither re-runs a rule, reads a
price bar or logs a trial. Both are deterministic (#452): the time on a page is the newest report's own time,
and no path of the Mac is written (the data folder is `data/`), so a rerun on the same reports changes no file.
The research runner can run the export (`ops/runner/queue.yaml`); it does not commit, so the branch below is
still made by hand.

No `git pull` in `~/Projects/kaibot`: it is the engine's folder, and its code changes only at an engine start
([always_on.md](../../ops/always_on.md#new-code-reaches-the-engines-folder-only-at-a-start-832)). If a script named
here is missing or older than this page, restart the engine outside market hours first.

```
cd ~/Projects/kaibot
.venv/bin/python scripts/fetch_tbill.py --env ~/Projects/kaibot-secrets/.env    # once: the Treasury-bill rate
.venv/bin/python scripts/export_results.py                                       # one page per pre-registration
.venv/bin/python scripts/gate_v3_rescore.py                                      # the gate v3 table
.venv/bin/python scripts/run_tables.py                                           # regime, attribution, capacity (#1344)
git checkout -b results/export-2026-11
git add docs/research/results && git commit -m "docs: research results exported from the Mac"
git push -u origin results/export-2026-11        # then a pull request from that branch
```

What appears:

| File | What it holds |
|---|---|
| `README.md` | The index: every pre-registration, its runs on record, the headline numbers |
| `<rule>.md`, `<rule>.json` | Per kind of run, from the newest report: what the run was, CAGR, drawdown, Sharpe, mean exposure, SPY on the same sessions, SPY at the rule's exposure, alpha with its t, beta, idle cash both ways, the control's percentile, the gate v2 marks as stored, the trial count, and the neighbours |
| `runs/<report>.json` | Every run, not only the newest of its kind (#452): one small file per report with each base account's marks on the research window only (CAGR, drawdown, Sharpe, exposure, alpha and its t, beta, SPY at the rule's exposure, idle cash in bills), its neighbours' headline and the trial count; the control's percentile and the gate v2 marks as the run stored them on its own window |
| `as_reported/` | The one-table pages the run scripts printed (`experiments_*.md`, the two studies' reports), copied unchanged |
| `gate_v3_rescore.md`, `.json` | Every run scored under gate v3 (decision 16) |
| `run_tables.md`, `.json` | For each scored row with a committed series (#1245): active return and drawdown by regime (SPY trend, VIX high/low, known at the prior close), the beta / size / sector split of the active return, and a capacity note (share of each name's daily volume at the pot and at 10x; needs `--trades-dir`). Reporting only (#1344): nothing judged reads it |
| `index_cost_calibration.md` | The index-fund spread table of ticket 2.3, once measured |

How to read a page:

- **Two windows.** "As run" is the run's own window, as it was made and already reported. "Research window" is
  2017-05-01 to 2024-12-31. Runs made before 21 Nov 2026 go on into what is now the hold-out; their "as run" row
  is history, not a new read of the hold-out.
- **"SPY at the rule's exposure"** is what the same amount of market, with no stock picking, made. "Return above
  it" is the rule's return minus that.
- **A page that says "no account of this rule is in data/reports"** means exactly that. No number is filled in
  from memory or from an issue comment.
- **Gate v2 marks** are printed as the report stored them. They are never recomputed here.

For `trend_momentum` (ticket 2.2) the page answers, from runs already made: how much of the account was
invested, its beta and alpha, and what each of the five neighbours did (`reg60` and `reg125` for the lookback,
`exit30` for the exit band, `nofilter` for the index filter, `risk15` for the size).

## Known hindsight conventions of the research runs (#878, third engine audit D-20)

Two conventions of the point-in-time research harness use knowledge a trader would not have had on the day. Both
are small, both are disclosed in every report, and neither is used by the live engine. They stay as they are; any
claim drawn from a research run carries them.

| Convention | Where | What it knows early | How big, and where it is printed |
|---|---|---|---|
| A key whose split basis is disputed is sold at the close **before** the first disputed session | `kaibot.replay.multiday_core` (the `disputed` keys; `DailyStore.adjustment_report`) | that a data dispute about that company's split will start the next day | the number of keys is printed in each report as `excluded_split_basis` |
| S&P 500 membership changes between the five IVV cross-check dates (31 Dec 2016, 30 Sep 2019, 31 Dec 2021, 31 Dec 2023, 30 Jun 2026) are not verified day by day | `kaibot.ingest.sp500_pit`, `docs/ops/pit_universe.md` | a change recorded a few days early is a few days of look-ahead in membership | not measured; the cross-check is an exact match on all five dates |

Also hold-out-derived, and said where it is used: the index-fund cost bucket (`index_cost_calibration.md`), measured
on 2026 sessions, and the dashboard's what-if replays (`scripts/run_config_replays.py`), whose window lies inside the
hold-out and whose trial rows say `holdout_read: true`.
