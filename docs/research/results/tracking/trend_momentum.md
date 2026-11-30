# trend_momentum: the paper record against the SimBroker replay of the same sessions (Gate C tracking)

**Not run yet.** This page is written once a week by `scripts/tracking_report.py` (M26 12.5, #874) on the research
Mac, in the engine's checkout. It compares the paper account's own record (`kaibot.ledger_day`, the engine journal's
target lists) with a SimBroker replay of the same sessions, split where the decision's universe changed (D-19).

The first run needs two things that are not in this pull request:

1. the hold-out opening of purpose `gate_c_tracking` for `tracking_report.py`, committed by its own pull request
   (`config/holdout.yaml`: an opening is never added with other work). The replay reads daily bars from inside the
   hold-out; the paper record itself needs no opening;
2. the owner, on the Mac, in the engine's checkout: `scripts/tracking_report.py` with the engine's secrets file as
   `--env` and the opening's id as `--open-holdout` (the script's docstring), then commit this page and its JSON.

No number is shown until then.
