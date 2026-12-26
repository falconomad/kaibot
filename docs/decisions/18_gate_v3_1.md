# Decision 18: Gate v3.1 (the yardstick counts books, fills and hindsight)

- **Status:** proposed by Backend-quant for Product, 25 Nov 2026. It takes effect when the pull request that adds
  it is merged. Until then gate v3 (decision 16) is in force as written.
- **Who may make this change.** Decision 16 section 13 gives Product "every later change to a mark, a level, the
  window or a family (by decision record)". The stakeholder gave Product that work without asking first, on #600
  (25 Nov 2026, 17:11 CET): "full permission for Product to keep working without asking. Merge, deploy, fix, improve
  and backtest; finish M8 and M10–M12, then start the next audit." This record acts under those two texts. The
  permission names M8 and M10 to M12 and "the next audit", not M17. Product's reading is that the second audit's
  staged fixes are part of the next audit. **Product should confirm that reading when it merges.**
- **What stays the owner's.** The second audit lists "Fix the book test's goal metric (B2) before any further book
  run" among the decisions only the owner can take. **This record does not take it.** B2's branches (SPY − 2 points
  at 0.75 times SPY's drawdown, or SPY + 1 point at 1.1 times) are unchanged, number for number. This record only
  adds a test of chance that a branch must also pass, so B2 can only become harder to meet. If the owner later
  changes the goal metric, that is a separate record, and it applies only to books pre-registered after it.
- **Owner, 4 Dec 2026 (decision 22).** Cash convention: idle cash at the **T-bill rate** for book runs from now on,
  judged on the hold-out; the existing core run does not count as a pass. "Proven": **one main pre-registered
  hypothesis per family**. Judged fill: **15:50** (section 12 stands). B2's goal metric itself is **still open**;
  the record that writes these into `config/gate_v3.yaml` is #875's, not this one.
- **Evidence:** the second engine audit (claude.ai project doc `claude/kaibot-second-engine-audit.md`), Stage 6,
  ticket 6.1. Its research notes, Q2, say: "Books sit outside the correction … B2 is a point estimate", and "The
  book loophole is open. index_core has had 12 configurations in two days." Milestone M17, issue #701.
- **Changes:** how gate v3 scores books, and how a verdict is printed. **Does not change:** any rule, any setting,
  the engine, the risk gate, live paper trading, the live 27% index cap, gate v2, or the sleeve marks. A verdict
  given before this record is not reopened. The re-score (`scripts/gate_v3_rescore.py`) prints every existing
  report under the new marks as information.
- **Files:** this record; `config/gate_v3.yaml` (`version: "3.1"`, `book.b2_chance`, `books.<book>.idea`);
  `src/kaibot/evaluation/gate_v3.py`; `src/kaibot/evaluation/prereg.py` (the commit time of each amendment);
  `scripts/gate_v3_rescore.py`, `scripts/index_core.py`, `scripts/index_core_book.py`;
  `tests/unit/test_gate_v3_1_books.py`. Section 6 (#702): `src/kaibot/evaluation/trials.py`,
  `src/kaibot/replay/config_replay.py`, `scripts/trend_momentum_gbm.py`, `scripts/trend_momentum_band.py`;
  `tests/unit/test_gate_v3_1_trial_sharpes.py`. Section 7 (#703): `src/kaibot/evaluation/results.py`,
  `src/kaibot/replay/spy_noise_band.py`; `tests/unit/test_gate_v3_1_timing_exposure.py`. Section 8 (#704):
  `tests/unit/test_gate_v3_1_holm_inputs.py`. Section 9 (#705):
  `docs/prereg/TEMPLATE.md`, `docs/prereg/index_core.md`, `docs/prereg/index_core_trend_momentum.md`;
  `tests/unit/test_gate_v3_1_design_saw_holdout.py`. Section 10 (#706): `config/gate_v3.yaml` (`book.b7_control_book`),
  `src/kaibot/evaluation/gate_v3.py`, `src/kaibot/strategies/index_core.py` (`ControlBook`),
  `scripts/index_core_book.py`, `scripts/gate_v3_rescore.py`, `docs/prereg/index_core_trend_momentum.md`
  (Amendment 5); `tests/unit/test_gate_v3_1_control_book.py`.

## 1. What changes (ticket 6.1)

| # | What | Before (gate v3) | After (gate v3.1) | Why |
|---|---|---|---|---|
| 1 | Book configurations | counted in the registry, used by nothing | counted per **book idea**: every book listed under `books:` with the same `idea` shares N; N is printed with every book verdict and in the re-score | A book was in no family and in no correction (decision 16 section 15, item 5), so a book could be amended until one configuration crossed B2 by chance |
| 2 | B2 | a point estimate: either branch, on one path | either branch **and** the chance test of section 2 (`book.b2_chance`, DSR at least 0.90) | The audit: B2 judged one path after twelve configurations |
| 3 | B3 | B1 and B2 at doubled costs | the same, with B2 as in row 2 (same N) | B3 repeats B2 |
| 4 | Hindsight | the pre-registration's prose could say "written after the results"; the verdict did not | every amendment of the pre-registration **committed after the first logged run** of the rule or book idea is listed, and the verdict is printed as "`<verdict>`, hindsight (Amendment n written after the first run)" | The audit: "label any amendment written after results as 'hindsight' in the verdict itself, not only in the prereg text" |

## 2. The chance test of B2

The statistic is the book's daily Sharpe minus SPY's, d = SR(book) − SR(SPY), with idle cash at 0% as judged. The
null hypothesis is "no Sharpe gain over SPY". A book that only holds less SPY has SPY's Sharpe, so this is what a
book with no timing or selection skill shows.

- V is the variance of d over the gate's own paired stationary-bootstrap resamples (2,000, mean block 20, seed
  16; book and SPY resampled with the same rows). It is the sampling variance of this statistic. It plays the part
  that the 1/(T−1) floor plays in S4.
- The hurdle SR0 is the expected best of N unskilled configurations (Bailey and López de Prado,
  `metrics.expected_max_sharpe(N, V)`). N is the configurations of the book's idea (section 3).
- DSR = Φ((d − SR0) / √V). The test holds when DSR ≥ 0.90 (= 1 − the level, as S4). With N = 1 there is no
  hurdle and this is the probabilistic Sharpe of d.
- No registry, or no configuration of the idea logged: N is unknown, so the test is unknown and B2 is unknown.
  Unknown never passes. A run that is judged before it appends its own rows (`scripts/index_core.py`,
  `scripts/index_core_book.py`) adds its own configurations to N (`unlogged_configurations`).

The audit offered two forms: a bootstrap share, or a deflated test with N = book configurations. The deflated
test is used because only it counts the configurations tried. The bootstrap share of resamples that meet B2's
branches is still printed and still not judged.

## 3. Book ideas

`books.<book>.idea` names the idea a book tests. The default is the book's own name. Today:

| Book | Idea | Configurations in the registry (re-score of 25 Nov 2026) |
|---|---|---|
| `index_core` | `index_core` | 12: the 27% and 80% caps, each the judged run and 5 neighbours |
| `index_core_trend_momentum` | `index_core_trend_momentum` | 12 |

A new book that changes a cap, a volatility target or a sleeve of an existing book is the same idea and names that
idea, so its configurations add to the same N. Keeping the core and the core with a sleeve as two ideas is a
choice, and it is the lighter one. Counting both under one idea would give N = 24 for each. Product can merge
them by changing one line, before the next book run.

## 4. Hindsight

`prereg.load` records, for each "## Amendment n" heading of the pre-registration, the time of the first commit
that carried it (`Prereg.amendment_log`). The gate compares that time with the first logged run: the earlier of
the run being judged and the first registry row of the rule, or of any book of the idea. An amendment committed
later is hindsight. So is one whose commit time is not known, because it is not shown to come before the run. The
test is the commit time, not the amendment's words. Amendments say "before any run at this cap" or "no real
result had been seen", and both can be true while results of another kind were already in.

The label is a label. It does not by itself fail a mark. The marks stay as they are, and the hindsight is shown
where the verdict is read.

## 5. Effect on the published re-score

> **Superseded by #812** (M26 12.1, #870): the book figures this record quotes in sections 5 and 10 (the book at 80%
> 10.87% against the core's 10.09%, the sleeve's −1.14% a year, "the 0.78 points") come from runs of 24 to 26 Nov on
> the 501-key point-in-time view, before the fix of #817 (27 Nov 2026 18:22 UTC). The core's own figures
> (`index_core`, SPY only) are not affected. Replacements: the book at 27% ([job
> `index-core-book-after812-2026-11-27`](https://github.com/falconomad/kaibot/issues/812#issuecomment-7228469422):
> 4.17%, control 4.79% to 4.89%), at 97% ([job
> `index-core-book-97-after812-2026-11-27`](https://github.com/falconomad/kaibot/issues/812#issuecomment-7263343063))
> and at 80% (job `index-core-book-80-after812-rerun-2026-11-30`, queued: the first re-run was cut off on 28 Nov and
> never posted). The gate table on `main` until the after-#812 re-score is merged is also a 501-key table. The rules
> and marks this record adopts are not affected: only the quoted numbers are.

- No book or sleeve verdict can turn from fail into pass: B2 and B3 only gain a condition.
- `index_core` (27% and 80%) and `index_core_trend_momentum` (27% and 80%) already fail B2 on its branches. They
  now show N = 12, the chance test's DSR, and "hindsight" for Amendment 4 of `docs/prereg/index_core.md` (committed
  25 Nov 2026 18:48 CET, after the first run on 24 Nov) and Amendment 3 of
  `docs/prereg/index_core_trend_momentum.md`.
- The published table is regenerated by the runner job of #701 (`ops/runner/queue.yaml`), once every Stage 6
  change is on main.

## 6. Ticket 6.2: S4's trial variance comes from active-return Sharpes (#702)

S4 is the deflated Sharpe of the sleeve's **active** return (decision 16 section 4). Its V, the variance of the
family's trial Sharpes, was read from `metrics.daily_sharpe_ann`, the Sharpe of each trial's **absolute** daily
return (`replay/config_replay.py`, every research script). The units matched (daily), but the series did not.
The audit marked this [confirmed] and noted that the 1/(T−1) floor usually binds anyway.

| What | Before | After |
|---|---|---|
| The trial Sharpe S4 reads | `daily_sharpe_ann` (absolute return) | `daily_active_sharpe_ann`: the annualised Sharpe of the trial's active return on the research window, computed by `gate_v3.active_sharpe_ann` exactly as S4 computes the series it tests (`s4_deflated_sharpe.trial_sharpes: active_return`) |
| Old rows | used in V | still counted in N, **flagged** (`trial_sharpes_absolute_only_flagged` in S4's numbers), never used in V. The registry is append-only, so they are never rewritten |
| Fewer than two active Sharpes in the family | not possible: V from the absolute ones | V unknown, so the 1/(T−1) floor of amendment 1 is the V used, the strict default of the deflated Sharpe |
| Writers | `daily_sharpe_ann` only | `scripts/trend_momentum_gbm.py`, `scripts/trend_momentum_band.py` and the sleeve rows of `scripts/index_core_book.py` also log `daily_active_sharpe_ann`. The config-panel replay (`replay/config_replay.py`) has no SPY-at-exposure benchmark, so it logs none and says `daily_sharpe_series: absolute_return`. Its rows are flagged |

Gate v2 and the M4 gate judge absolute returns, so they keep reading `daily_sharpe_ann`.

**Effect.** Every row in today's registry is absolute-only, so every family's V becomes the 1/(T−1) floor until
active Sharpes are logged. Where the absolute Sharpes varied more than the floor, the hurdle is lower than before.
No verdict can pass because of this. S4 is one of six marks, and every rule in the re-score either predates
decision 16, and so cannot pass (decision 16 section 8), or fails S1: `trend_momentum_gbm`, −0.46% a year
(#474). `trend_momentum_sleeve` takes the evidence-based tier, where S4 is printed and not judged. A rule run
from now on logs active Sharpes, and its V is their spread.

## 7. Ticket 6.3: the timing benchmark sees an intraday rule's exposure (#703)

Decision 16 benchmarks a timing sleeve with "SPY at the sleeve's average exposure". The exposure it read was the
share of equity invested **at each close**. An intraday rule such as `spy_noise_band` is flat at every close, so
its benchmark held no SPY and S1 measured "beats cash" (re-score of 25 Nov 2026: "Exposure 0%"; #454: "mean position
13.16% of equity" intraday).

| What | Before | After |
|---|---|---|
| `sleeve.benchmark.timing` | `average_matched`: SPY at the mean close exposure | `average_matched_time_weighted`: SPY at the mean of each session's exposure, the **larger of its close exposure and its time-weighted intraday exposure** (the share of the session's minutes the rule was invested) |
| Where the intraday exposure comes from | nowhere | `Account.intraday_exposure`. `replay/spy_noise_band.run_account` writes `exposure_intraday` to the daily file. For a daily file written before this change, `results.intraday_exposure` derives it from the trades file beside it (entry and exit minutes; an early close counted as 390 minutes, a slight understatement). Nothing is re-run |
| A timing sleeve with no intraday series | — | unchanged: the close exposure, as before |
| The sleeve's own idle cash in bills | `1 −` the close exposure going into the session | `1 −` the larger of that and the session's intraday exposure: money in SPY during the session earns no bill rate (so an intraday rule is not credited a full day of bills) |
| Selection sleeves | — | unchanged: `path_matched` |

The audit offered two readings: time-weighted intraday exposure, or open-to-close SPY at the mean exposure. The
re-score reads only reports, and those hold SPY close-to-close, not its open. So the first reading is used, with
SPY close-to-close. This charges an intraday rule SPY's overnight drift as well, which makes the benchmark the
stricter of the two. An open-to-close benchmark needs SPY's daily opens in the reports, and is a later change.

**Effect.** `spy_noise_band` and `spy_noise_band_carry` now show their intraday exposure and are compared with that
much SPY. Their active return falls, because SPY rose over the window. No verdict can pass because of this. The
benchmark's exposure is never below the old one, SPY rose over the research window (14.4% a year), and every
intraday SPY rule predates decision 16, so it cannot pass (decision 16 section 8).

## 8. Ticket 6.4: what enters Holm, a control tolerance, and the mislabelled row (#704)

| # | What | Before | After |
|---|---|---|---|
| 1 | P-values in Holm | the best-evidenced run's control p of each rule, from any run with 500 or more runs and a matched control. So `spy_intraday_momentum` "cleared" the level on the 0.5 bp-cost run's p (0.0020), which is cost-optimistic, from a 500-run control, and whose window ran into the hold-out (†) | only a p-value from a run that meets `sleeve.final_requires` (engine with SimBroker, cost model v2, data repairs, SPY total return), with the control runs its family needs (`control_runs_for`: 2,000 for several rules), a matched control (row 2) drawn from the rule's own pool or random times, and no session after 2024-12-31 (`s3_control.holm_inputs: final_requires`). Every other p-value is **shown greyed out** (in italics, with its reasons) in the sleeve table and the families table, and counts as 1 in Holm |
| 2 | The control's match | one unfilled slot in any of 2,000 runs made the control unmatched and S3 unknown (#474: 1 of 946) | **pre-registered tolerance**: the control is matched when, over **all** its runs together, at most **0.5%** of its slots are unfilled (`floor(0.005 × slots)`, so 4 of 946), and its committed exposure stays within its own tolerance (2 points) in every run (`s3_control.unfilled_slots_max_share: 0.005`; the config may only lower it) |
| 3 | The `trend_momentum (?, point_in_time)` row | the reference run of `trend_momentum` inside `trend_momentum_gbm`'s report was read as a base run of `trend_momentum`, given the GBM's control (p 0.1644, "the control did not fill every slot") and the kind "?" | a row labelled `reference|…` has the role `reference`: it is not a run of that rule's own and gets no report-level control. A report's `source` (engine, cost model) is read, so the GBM report is `engine_core` with its cost model, not "?" and "not stated" |

**Hindsight, by this record's own rule (section 4).** Row 2 is written after #474's result was seen. It is
labelled so here. Its effect on that run is to make S3 judged: the GBM control (p 0.164, times 7 rules in the
family) fails Holm, so S3 turns from unknown to fail. It cannot make anything pass. Row 1 only removes p-values
from the correction, so it can only raise the adjusted p-values of the families that keep theirs.

**Effect on the published table.** `spy_intraday_momentum`'s family p is greyed out (cost not v2, 500 runs where
2,000 are needed, hold-out sessions), so the family counts as 1 and no family clears the level. The other rows
that fed Holm until now (`trend_momentum`, `mom_12_1_band`, `mom_12_1_band_nofilter`, `pullback_uptrend`,
`weekly_fall_rebound`, `spy_trend_filter`, `spy_noise_band_carry`) are greyed out with their reasons, except where
a run meets every condition.

## 9. Ticket 6.5: "out-of-sample" needs a design that did not see the hold-out (#705)

The final check on the hold-out (decision 16 section 7) was labelled "out-of-sample" whenever the rule's first
run came after the freeze (21 Nov 2026). That ignores what shaped the design. `index_core`'s 15% volatility target
came from the audit's sums over 2017 to 2026, which include the hold-out, so its first run on 24 Nov did not make
its check clean.

| What | Before | After |
|---|---|---|
| The pre-registration | no field | `design_saw_holdout: true` or `false`, then why (in `docs/prereg/TEMPLATE.md`; read by `prereg.load` as `Prereg.design_saw_holdout`, the last one in the file wins, so an appended amendment can declare it; any other value counts as not declared) |
| "Out-of-sample check" | first run on or after the freeze | first run on or after the freeze **and** `design_saw_holdout: false` (`holdout_check.clean_needs`) |
| `design_saw_holdout: true`, or not declared | — | **"consistency check"**, whatever the first-run date. Not declared counts as true, the safe reading |
| `index_core`, `index_core_trend_momentum` | would have been "out-of-sample" (first run 24 Nov) | Amendment 5 (`index_core`) and Amendment 4 (`index_core_trend_momentum`) declare `design_saw_holdout: true`. Their check is a consistency check |

The two amendments change no setting, neighbour, mark or run, only the label. They are written after results, so
gate v3.1 prints them as hindsight (section 4). That is correct, and it makes nothing easier to pass.

## 10. Ticket 6.6: a sleeve is judged against the same budget in SPY, on five start offsets (#706)

> **Superseded by #812:** the figures in the next paragraph are 501-key numbers; see the note under section 5 for
> their replacements. The re-runs on 726 keys at 27% and 97% still show the book behind its control book at every
> offset; the 80% re-run is pending.

The audit marked this [confirmed]: "Sleeve value judged against idle cash; one path per configuration". The book
with the `trend_momentum` sleeve at 80% earned 10.87% against the core's 10.09%, but the sleeve's selection effect
against exposure-matched SPY was −1.14% a year and the book's alpha did not move. The 0.78 points compare the book
with a core whose sleeve budget sits in cash at 0%. "The same budget held in SPY would probably have done as well."
And one path decides nothing: #474 found 1–2 points a year between near-identical runs.

| What | Before | After |
|---|---|---|
| What a sleeve's value in a book is measured against | nothing in the book test (B6 reads the sleeve test, which compares the sleeve alone with SPY at its own exposure); the reports set the book beside the core, whose sleeve budget is idle cash | the **budget-matched control book** (`strategies.index_core.ControlBook`): the same core with the same volatility cap, decided on the book's own days, with the sleeves' whole budget held in SPY. Its index cap is the core's cap plus the budget (80 + 10 = 90% at Hunter), so its SPY is w × C + B % of equity |
| Paths | one: the run that starts on the window's first session | **five start offsets**: 0, 5, 10, 15 and 20 sessions after the window's first (`book.b7_control_book.start_offsets_sessions`; `offsets_min: 5`). At each offset the book and its control start on the same session and run to the same end. Offset 0 of the book is the judged run |
| The mark | — | **B7**: the book's CAGR over its control book's (points) is above 0 at the **median** offset. The spread over the offsets (median, min, max, range, standard deviation) of the CAGR, the Sharpe and the drawdown differences is printed with every book verdict and in the re-score, and is not judged |
| A book with no return sleeve (`index_core`) | — | B7 holds: there is nothing to compare |
| A book with a return sleeve and no control book (every report before this change) | — | B7 is unknown, and unknown never passes |

Hunter at 1x costs only: the control is the benchmark of the judged configuration, not of its neighbours or its
cost reports. The control's rows and the book's rows at offsets other than 0 are logged with n_trials 0: the
control is a benchmark, and an offset is a path of a configuration already counted. The median is judged, not the
worst offset, because a single bad start is the noise the offsets are there to average; the minimum is printed so
it can be read.

**Effect.** B7 only adds a condition, so no verdict can turn from fail to pass. `index_core` is unchanged.
`index_core_trend_momentum` (27% and 80%) already fails B2 and B6; its B7 is unknown in the re-score until the book
is re-run with the control (job `index-core-book-80-control-2026-11-26`, posting to #706). The amendment that adds
B7 to that book's pre-registration (`docs/prereg/index_core_trend_momentum.md` Amendment 5) is written after its
results were seen, so gate v3.1 prints it as hindsight (section 4). That is correct.

## 11. A new rule in a family: `earnings_surprise_drift` (#797, 26 Nov 2026)

`config/gate_v3.yaml` lists `earnings_surprise_drift` (decision 20 and its Amendment 1;
`docs/prereg/earnings_surprise_drift.md`) under the existing `earnings_drift` family, next to `post_earnings_week`,
with `v3_declared: true` (pre-registered after decision 16) and `existing_control: universe`. Every pre-registration
must sit in exactly one family (`tests/unit/test_gate_v3.py`). **No mark, level, window or other family changes.**
Its effect: the family's deflated Sharpe counts the new rule's configurations (7 trials, plus neighbours when run)
together with `post_earnings_week`'s, so the bar for the family can only rise. Nothing has run yet.

## 12. M26 ticket 12.7 (#876): the 15:50 fill in the final requirements, and what the re-score prints

Third engine audit S-6, S-7, S-8, S-11, S-12, S-17. One change to `config/gate_v3.yaml`, the rest printing only.

| What | Before | After |
|---|---|---|
| The fill a pass needs (S-8) | not named: research judged a daily rule's near-close orders at the closing print | `final_requires.fill: at_1550` for sleeves and books: the 15:50 price the paper account gets (decision 19, option B, chosen by Product on #707 on 26 Nov 2026). A run whose source does not say `fill: at_1550` is **provisional**, and its control p-value stays out of Holm. Timing sleeves fill intraday and are not held to it (`gate_v3.final_requires`). It only adds a condition, so no verdict can turn from fail into pass |
| Bootstrap block (S-6, #709) | only the judged mean block of 20 sessions | the re-score also prints, never judges, every book's B2 intervals, shares and chance test (V, hurdle, DSR) and every sleeve's S1 interval at 60 and 120 sessions, as the addendum `docs/prereg/addenda/gate_v3_bootstrap_blocks.md` froze them (`b2_blocks`, `s1_blocks`). A pass whose chance test fails at a longer block reads "block-sensitive" |
| Intraday fills on the engine path (S-7, #703) | an engine run of an intraday rule had only close exposure, so its timing benchmark held T-bills | `scripts/spy_engine.py` writes `exposure_intraday` from its round trips; a timing run that filled intraday without the column gets S1, S2 and S4 **unknown**, never a pass |
| B7 (S-11) | the median over five offsets that decide on the same weekdays | the paired-bootstrap 90% interval of the judged offset's CAGR over the control book's is printed beside the median, not judged. Offsets that move the decision weekday need a pre-registered amendment and a run; not done here |
| The evidence-based label (S-12) | "evidence-based, not proven here" | the same label with its odds: a sleeve with no skill gets it about one time in three |
| Row labels (S-17) | the "near_close_1550" row was the closing-print account; the cost re-run read `research_harness`; walk-forward rows were "in no family" | the 15:50 report shows one row per fill (`fill close`, `fill at_1550`); the cost re-run and the 15:50 re-run read `simbroker`; walk-forward experiments are scored as `dip_reversal` |

Who decides the fill: Product chose option B on #707 under the stakeholder's permission on #600, while #731
lists the closing auction among the owner's rows. This section implements option B in research only (no order,
send window or live setting changes) and asks the owner to confirm on #731. If the owner picks option A instead,
the line goes back by decision record.

## 13. A trial registry that lost rows is counted at its floor (#1441, Product, 14 Dec 2026)

The research workspace was reset on 10 Dec 2026 and `data/trials.jsonl` lost 367 rows (893 on 9 Dec, 526 from
12 Dec). They cannot be recovered: the Mac's copy has held 526 rows since 25 Nov, and `kaibot.trial` and
`kaibot.trial_registry` are empty. The committed floor (`src/kaibot/evaluation/registry_floor.json`, 893 rows) tells
a short registry. Rather than leave every later test "incomplete", the gate counts the lost rows: when the registry is
short and the floor is known, each of the K missing rows counts as one configuration (the least a row stands for) of
every family and every book idea, so N for the deflated Sharpe (S4) and for a book's chance test (B2, B3) is the
logged configurations plus K, and the whole registry is counted at the floor. The mark is scored as normal and
prints "registry short by K rows; trials counted at the floor". The lost trials still count against every new
result, which is the conservative side: a larger N only raises the hurdle. Holm's correction across families reads
no registry count and is unchanged. Only a registry that is short with no known floor stays "incomplete".

**Amendment, 21 Dec 2026 (S6-15 of #1596; Product, with the owner's delegation).** "One configuration each" was the
least a lost row stands for, while the average row in the registry stands for about 11 configurations and a
walk-forward row for hundreds, so "counted at the floor" overstated the correction. The committed floor
(`registry_floor.json`) records rows (893) and configurations (9,876); both are now compared. The K lost rows count
as C configurations, where C is the larger of K and the configuration floor less the configurations read, and C is
added to the N of every family (S4) and every book idea (B2, B3). The whole registry is therefore never counted
below either floor. The note now reads "registry short by K rows; at least C configurations counted for them":
"at least", because the true number cannot be known. This only raises N, so no verdict becomes easier; a verdict
already printed is not re-scored by this amendment and is not loosened by it. Code: `Registry.lost_configurations`
in `src/kaibot/evaluation/trials.py`; tests: `tests/unit/test_s6_15_configuration_floor.py`.

## The configuration this record adopts

Every gate report records the sha256 of `config/gate_v3.yaml` as `gate_sha`. A test
(`tests/unit/test_gate_v3_1_books.py`) checks the line below against the file. Any later edit of the file must
update this line in the same pull request, together with the section that explains the edit.

8 Dec 2026: decision 24 (the owner's goal metric, A1 of #731) replaced B2's two branches with "the book's total
return above SPY's over the same sessions" (`book.b2_spy`); the chance test of section 2 is unchanged. The hash
before that edit was `7c7ac565dc0e0ee2d064025fcf1a26f586b4490b81d4c817ae70e510169847fe`.

14 Dec 2026: #1248 (audit 4 R-9) wrote decision 23's idle-cash convention into `book.cash` with its date
(decision 23's implementation record); nothing judged changes. The hash before that edit was
`be5a43495e7c61f6c9361de804f017bfe57d78282149454d7e43863c3e44b013`.

15 Dec 2026: #1247 (audit 4 R-8; the owner's decision #1273 option D, decision 24 section 8.3) added B2's
drawdown ceiling `book.b2_spy.max_drawdown_vs_spy_max: 1.1`: B2 now also needs the book's maximum drawdown no deeper
than 1.1 x SPY's over the same sessions. The hash before that edit was
`9f4d5957dd34037692d7ca5910e9dcd80428c6b890cf1acfa45de23d66611af2`.

24 Dec 2026: decision 33 (engine audit A1-D2) added S3's second random control, `sleeve.s3_control.judged_control` and
`own_volatility_from`: the lower of two percentiles is judged. The hash before that edit was
`10775f80c53ce7c9f5c2d358ce9f65486fd46986c833dc655dbe43b75399694e`.

24 Dec 2026, later: `trend_momentum_ensemble` (docs/prereg/trend_momentum_ensemble.md) joins the family
`cross_sectional_momentum`, which now lists eight rules, so S3's correction inside that family is 8 instead of 7 for
later verdicts: harder, never easier. No mark, level or window changes. The hash before that edit was
`42bcf8f9f60b468cb41b774645d0614505c51c5a689741363525cb85aa4a68d8`.

24 Dec 2026: two pre-registered rules joined the family `cross_sectional_momentum`, `trend_momentum_volcap` and
`trend_momentum_riskshare` (docs/prereg/, engine audit A1 section 8). No mark or level changed; the family's correction
grows by two. The hash before that edit was `42bcf8f9f60b468cb41b774645d0614505c51c5a689741363525cb85aa4a68d8`.

24 Dec 2026, later the same day: two registrations before any run, no mark changed (decision 16 section 17). The new
family `low_beta` makes thirteen, so Holm asks more of every later rule; `earnings_surprise_drift` declares its
candidate pool. The hash before that edit was
`42bcf8f9f60b468cb41b774645d0614505c51c5a689741363525cb85aa4a68d8`.

24 Dec 2026, the three registrations above together: they were written side by side on the same file, so each names the
same earlier hash. In the file as it is now `cross_sectional_momentum` lists ten rules, S3's correction inside it is 10
instead of 7, and there are thirteen families.

config/gate_v3.yaml sha256: `9f7c46c8c2a2606e0eb819d40adc96a807f25cc36a623c57679453af03148978`
