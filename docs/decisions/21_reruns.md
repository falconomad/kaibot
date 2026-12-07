# Decision 21: one rule for re-runs (all affected results or none; a re-run replaces its row in the count; one registry)

- **Status:** proposed by Backend-quant for Product, 30 Nov 2026 (M26 ticket 12.4, #873; third engine audit S-9,
  S-14, O-8 second half). It takes effect when the pull request that adds it is merged. It changes how
  `kaibot.evaluation.trials` counts configurations (the N of gate v3.1's S4 and B2 chance test, decision 18), not
  any mark, level, threshold, window or family. `config/gate_v3.yaml` and its sha256 do not change.
- **Who may make this change.** Decision 16 section 13 gives Product "every later change to a mark, a level, the
  window or a family (by decision record)"; how N is counted is decision 18's, which Product adopted under the same
  text and the stakeholder's permission on #600. This record acts under them. **Product should confirm when it
  merges.** It is not one of the owner's decisions listed on #731 or #875.
- **Hindsight, said plainly.** This record is written after the #708 and #812 re-runs posted, and it lowers N. It
  loosens the yardstick. Three things limit that. No rule, sleeve or book passes any gate today, and none would
  pass at the lower N: the #812 re-runs moved the momentum family's S4 hurdle by 0.004 (1.148 to 1.152, third audit
  Q3), and removing #708's 4,150 configurations from `intraday_dip_reversal` (about 12,800 to 8,600) lowers the
  information ratio its S4 needs from about 1.88 to about 1.84, still closed for good. The rule below is mechanical
  (a recorded defect, a time, a configuration key), so it cannot be applied to one rule and not another. And it
  only removes a row that has an identical replacement on corrected data.

## Why

Three counting rules were in use for a re-run of the same configuration (S-9):

| Re-run | Reason | How it counted |
|---|---|---|
| #266 | spin-off correction of the inputs | free, by code (`scripts/momentum_core.py`, `DATA_CORRECTIONS`) |
| #708 | eleven runs' daily files had no exposure column | in full: `dip_reversal` 8,286 to 12,431; the registry 10,890 to 15,064 |
| #812 | the point-in-time view held 501 of 726 keys | +1 per base-fill row, +6 per book (`index_core_trend_momentum` N 24 to 42) |

So N moved with housekeeping: `news_gap_week`'s deflated Sharpe fell from 0.015 to 0.009 because a sibling rule was
re-run to add a column. And which results were re-run after #812 was a choice made knowing the 501-key results
(S-14): #820 re-ran the momentum results and left the one-shots and the studies.

## The rule

1. **All or none.** When a named data or reporting defect is found, every result it touched is re-run, or none is.
   A result that cannot be re-run **unchanged** (same pre-registration, same settings, research window only) is
   stamped **"invalid, not re-run"** with the reason and may not be cited. Which results fall in each group is
   decided by that test, before any re-run posts, and is listed in one place (`kaibot.evaluation.supersede` and
   the results pages, #870). Nobody picks a subset because it looks interesting.
2. **The defect is recorded before its re-runs.** `trials.RERUN_DEFECTS` names the defect (its issue), the time the
   fix (or the queueing of its re-runs) reached `main`, the date its re-run window closes, and its scope: the
   report families its re-runs belong to (trial-id prefixes of the scripts they were queued for), point-in-time
   only or not, and the strategies it never covers. It is append-only and added by the pull request that queues the
   re-runs.
3. **A re-run replaces its row in the count.** A registry row of one of a defect's report families, logged before
   the fix, is replaced by a row of the **same configuration** logged between the fix and the window's close. A run
   of the same name in another report family (an ablation's next version), or after the window, is a new trial. The same configuration is the same
   strategy and the same trial id once the run time is taken out (`trials.config_key`: every replay names a trial
   `<report tag>_<label>`, and the tag keeps the set, level, universe and index cap). The replaced row counts 0 and
   carries `superseded_by` and `n_trials_logged`; the re-run counts its own `n_trials`. A future writer may also
   name the rows it replaces in a `supersedes: [trial ids]` field.
4. **The file is never rewritten.** The old row stays in `data/trials.jsonl` as it was logged; only the count
   changes (`trials.apply_reruns`). `trial_registry.py push` copies rows as logged. A replaced row's Sharpe leaves
   S4's trial variance (it is not a trial of its own).
5. **What is not a re-run still counts.** A second run before the fix, another cap or universe, a run outside the
   defect's scope (the index core is SPY only, so #812 never covers it), and a result stamped "invalid, not re-run"
   all keep their rows in N. The rule can only remove a row that has an identical replacement on corrected data.
6. **One registry.** The engine checkout's and the runner's `data/trials.jsonl` were two files (O-8): a hand run
   landed in one, the runner's gate table counted the other. From now on the runner's `data/trials.jsonl` is a
   link to the engine's (`scripts/install_runner.sh`), every append takes the registry's lock (beside the real
   file), and `scripts/trial_registry.py compare` and `union` find and merge the rows one copy lacks, append-only.
   Every results pull request already records the registry's sha256 and row count (#708).
7. **Printing.** The registry summary gives runs and configurations apart, and how many runs were replaced
   (`runs`, `configurations`, `superseded_rows`, `configurations_replaced_by_reruns`); the re-score and the
   results index print them.

## The defects on record

| Defect | Fixed on `main` (UTC) | Window closes | Report families (trial-id prefixes) | Re-runs |
|---|---|---|---|---|
| #708 | 26 Nov 2026 14:44:43 (#778 queued the re-runs) | 30 Nov 2026 | `balanced_wf_A_exp-` (the walk-forward experiments of `dip_reversal`), `oneshots_news_continuation_`, `oneshots_orb_stocks_in_play_`, `spy_cost_rerun_` (the `spy_noise_band` cost re-run) | the eleven re-runs of #708 |
| #812 | 27 Nov 2026 18:22 (#817 merged) | 31 Dec 2026 | `core_balanced_`, `trend_momentum_gbm_`, `index_core_trend_momentum_`, `near_close_1550_`, `oneshots_`, `engine_`; point-in-time rows only; never `index_core` or a rule named `spy_*` (SPY only) | #820's nine jobs and #870's: the five daily one-shots, the 80% book again, and the owner's engine runs |
| #876 (S-7) | 30 Nov 2026 09:20:04 (#931 merged: `spy_engine.py` writes `exposure_intraday`) | 31 Jan 2027 | `spy_engine_` (the engine + SimBroker runs of the SPY rule) and `spy_cost_rerun_` (its cost re-run, which writes the same daily rows; added 5 Dec 2026, before any re-run was logged) | the owner's `scripts/spy_engine.py --end 2024-12-31 --level balanced` by hand (the runner refuses engine targets), and the runner's `spy-cost-rerun-intraday-2026-12-05` (`spy_cost_rerun.py --end 2024-12-31`, which logs `n_trials` 1: its re-run replaces the 26 Nov row instead of adding one). Its rows log `n_trials` 0 (a report of a configuration the harness counted), so N does not move; the entry keeps the 21 Nov run's Sharpes out of S4's trial variance once the re-run is in |

#266 stays as it was: the momentum script already logs the first runs on spin-off-corrected inputs with `n_trials`
0 at write time, which gives the same count.

## Effect

- The registry total falls by the configurations of the replaced rows: about 4,150 for #708 (the walk-forward's
  grid) and a few dozen for #812. `index_core_trend_momentum` stays at N 24 after its three re-runs instead of
  rising to 42. The exact figures are printed by the next re-score (job
  `gate-v3-1-rescore-after812-complete-2026-11-30`), from the registry on the Mac.
- No verdict changes: every rule, sleeve and book fails today on marks that do not depend on N (B2's branches, S1,
  S3 greyed out, B7).

## What this record does not do

It does not decide which results are worth re-running for any reason other than a defect, it does not change a
mark, and it does not open the hold-out. The owner's research decisions (#875) and decision 20's amendment (#877)
are not touched.
