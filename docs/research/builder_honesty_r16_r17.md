# The strategy builder's honesty kit and the what-if replays (audit 4 R-16, R-17; #1270)

Research note, 14 Dec 2026, lane research2 (backend-quant). This is a proposal. It changes no code path, gate or
setting. Decision 25 (`docs/decisions/25_strategy_builder.md`) already covers most of R-16. This note lists what
the audit asks for, where decision 25 has it already, and the gaps for Product and the owner to settle before the
builder's stage D build.

## R-16: what every builder backtest needs

| Audit 4 R-16 asks for | Decision 25 | Gap |
|---|---|---|
| Every saved or run variant counted per user and per idea | Section 2 item 3: a `trial` row per run, per user and in the programme's count; section 4: the budget is enforced on the server | None in the design. Build: a per-user key in `kaibot.trial_registry` (migration 0068 mirrors the file today, one owner) |
| The deflated figure and the power line beside every backtest | Item 5: the chance interval and the power line; item 3: "the pass mark for luck is now X" | The deflated Sharpe (S4 / B2's chance test at the user's N) is not named. Proposal: print it in so many words, with that user's N |
| A per-user hold-out the builder never shows until one final look | Item 4: design window only, one final check per rule, on request, once | "Once" is per rule. A user can save a near-copy as a new rule and look again. Proposal: one final look per user and idea family, logged as a hold-out read (`config/holdout.yaml` style) |
| A warning under five years of history or under about 100 trades | Not in decision 25 | Proposal: the result page says "too little evidence to judge" under 5 years of sessions in the design window or under 100 round trips, and shows no pass or fail mark |
| "Beats SPY" at the rule's own exposure and outright | Item 5: against SPY at the rule's own exposure | Proposal: show both, as gate v3 does (S1 at the rule's exposure, B2 outright under decision 24) |

## R-17: the dashboard's what-if replays read the hold-out

`scripts/run_config_replays.py` replays the owner's settings on `config_replay.DESIGN` (1 Feb 2025 to 30 Jun 2026).
That window is inside the hold-out (`holdout_from: 2025-01-01`). Each row is labelled `holdout_read: true` (#878).
No verdict can use it. `docs/ops/holdout.md` lists it as "not guarded, by choice (for Product to confirm)".

- **Today (one owner, the intraday rules retired under M10 1.19):** little harm. The replays use minute bars, and
  the minute history starts in 2025. The research window has no minute bars, so the replay cannot be moved there.
- **With the builder:** every user tuning on the newest sessions is the tuning channel the audit warns of.
  Decision 25 item 4 already keeps the builder on the design window. Proposal: builder what-ifs run on the research
  window by default (daily bars, the same engine and `SimBroker`). The recent window is shown once per rule, as a
  logged hold-out read. Config replays of the live levels stay labelled until they are retired with the intraday
  path.

## For Product and the owner

1. Name the deflated figure and the user's N on the result page (R-16, row 2).
2. Make the final hold-out look one per user and idea family, not one per rule (R-16, row 3).
3. Add the minimum-evidence rule: 5 years or 100 round trips (R-16, row 4).
4. Confirm the what-if replays: labelled as today until the builder exists, research window by default after
   that (R-17).
