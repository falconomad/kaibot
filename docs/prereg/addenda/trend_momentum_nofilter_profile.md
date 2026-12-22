# Pre-registered addendum: the no-filter neighbour of `trend_momentum` as a profile setting (Flexible, Custom)

- **Ticket:** M38 B2, issue #1906 (decision 31 G3, `docs/decisions/31_four_profiles.md`). Backend-quant, 22 Dec 2026.
- **Status:** frozen when committed. Append-only: a later change is a new section `## Amendment n` at the end, and
  an amendment written after any result computed under this addendum is labelled hindsight (decision 18 section 4).
- **Committed before the first run** of a paper run with the filter off. No paper run has used the setting when this
  file is committed: the engine reads it only from the code of #1906 and migration 0105.
- **What it does not change:** `docs/prereg/trend_momentum.md` (its construction, its neighbours, its marks), the
  rule's verdict or its paper experiment (decision 25), gate v3, any risk limit, `HARD_CEILINGS`, the engine's
  decision core. `mom_12_1_band_nofilter` and `mom_12_1_band` are unchanged.

## 1. What the variant is

The variant is **exactly the pre-registered neighbour `nofilter`** of `docs/prereg/trend_momentum.md` section 3
("without the SPY 200-day market filter"): every other setting of the frozen construction is the rule's. In code it is
`strategies.momentum.neighbours("trend_momentum")`'s `trend_momentum~nofilter`; on a run it is the registered rule
with `market_filter=False` (`engine/live_daily.rules_for(..., market_filter=False)`), under the rule's own name, so
the run's sleeves and orders stay the rule's. A test (`tests/unit/test_market_filter_per_run.py`) proves the two are
field for field the same apart from the name. The same holds for `mom_12_1_band` when Custom picks it (its own
pre-registration's filter; its `nofilter` version is already registered as `mom_12_1_band_nofilter`).

Section 3 of the pre-registration says the neighbours are "a plateau check, not a menu: no neighbour replaces the
frozen rule". This addendum does not change that for the rule: the variant never replaces `trend_momentum` in Kaibo
default, Guided, or a paper experiment. It allows only this: **the owner may choose it for her own paper run** with
the Flexible or Custom profile (decision 31, the owner's ask of 21 Dec 2026). Such a run is the user's choice, not the
programme's.

## 2. When the engine uses it

- Only for a run whose profile is **Flexible or Custom** and whose version in force at the session's open has
  `market_filter = false` (`kb_engine_run_profile`, point-in-time; a version saved later applies from the next
  session). Kaibo default and Guided always run with the filter (a stray `false` is ignored).
- Only on paper (every run is).
- `session_start` and the heartbeat say `market_filter: off`; the dashboard shows the "Market filter off" badge.

## 3. The replay and its trial row (before the first run)

- **The replay:** the engine with `SimBroker` (the one decision core), `python -m kaibot.engine.research --strategy
  trend_momentum --level balanced --universe pit --end 2024-12-31 --costs v1`, the research runner's allowed job
  (`ops/runner/allowed.yaml`). Its report runs the five neighbours, `nofilter` among them, and logs one trial row per
  run to `data/trials.jsonl` (mirrored to `kaibot.trial_registry`): the variant's row has `params.spec =
  "trend_momentum~nofilter"`, `params.kind = "neighbour"`, `variant = "engine_simbroker"`, `n_trials = 1`. Product
  queues one fresh run of this job before the first paper run with the filter off; its `trend_momentum~nofilter` row
  is the trial this addendum asks for. Research window only; the hold-out is not opened.
- **The family:** a Flexible run with the filter off is counted in the rule's own family (`trend_momentum`): it is a
  configuration the pre-registration declared, and its row is already counted in the rule's trial count. A Custom
  run is counted in the family **`custom`** (decision 31 guardrail 6): its own trial row is logged per saved Custom
  version (#1909), so Custom changes never raise the luck bar of the programme's rules.

## 4. How a result is labelled

- A paper run with the filter off is labelled "Market filter off" and, for Custom, "Custom paper run: not tested".
  Neither reads as a pass; the run is **never a paper experiment** under decision 25 and starts none.
- Its numbers are never used for the rule's verdict, a neighbour's mark, or gate v3.

## Amendment 1 (22 Dec 2026, before any run): a Custom run does not wait for section 3's trial row

The owner, 22 Dec 2026, 10:32 Berlin: a test on past prices never stops a Custom paper run. Section 3's "before the first
paper run with the filter off" therefore holds for Flexible runs only. The replay is still queued and its row still
counts in the rule's own family.
