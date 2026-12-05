# trend_momentum: the paper record against the SimBroker replay of the same sessions (Gate C tracking)

Written 2026-12-04 by `scripts/tracking_report.py` (M26 12.5, #874). Run 1283812969414991: Paper · Hunter · $95,000 level aggressive, pot $95,000, started 2026-11-16. The live record is the paper account's own (`kaibot.ledger_day`); the replay reads market data from inside the hold-out under the logged opening of purpose `gate_c_tracking` (`config/holdout.yaml`).

Stop rule 2 of decision 15 section 11: the live daily returns track the replay outside 10 bp (mean absolute difference over a rolling 20 sessions) for 10 sessions in a row. Before the 20th common session it is not judged. This is plumbing evidence, not Gate C of any rule.


## 2026-11-16 to 2026-11-30: universe the 288 plain keys (before #817)

Sessions compared: 10. Live +0.20%, replay +0.78%

Mean |difference| +42.6 bp; cumulative -60.8 bp; longest run above 10 bp (rolling 20): 0 sessions; stop rule 2: not judged yet (10 of 20 sessions).

| Session | Live minus replay | Rolling-20 mean absolute |
|---|---|---|
| 2026-11-16 | +0.0 bp | - |
| 2026-11-17 | +0.0 bp | - |
| 2026-11-18 | +1.1 bp | - |
| 2026-11-19 | +121.9 bp | - |
| 2026-11-20 | +43.0 bp | - |
| 2026-11-23 | -61.7 bp | - |
| 2026-11-24 | -148.8 bp | - |
| 2026-11-25 | -5.1 bp | - |
| 2026-11-27 | -27.8 bp | - |
| 2026-11-30 | +16.7 bp | - |

## 2026-12-01 to 2026-12-04: universe every point-in-time member

Sessions compared: 3. Live +0.62%, replay +0.22%

Mean |difference| +66.2 bp; cumulative +39.4 bp; longest run above 10 bp (rolling 20): 0 sessions; stop rule 2: not judged yet (3 of 20 sessions).

| Session | Live minus replay | Rolling-20 mean absolute |
|---|---|---|
| 2026-12-01 | +44.9 bp | - |
| 2026-12-03 | +74.1 bp | - |
| 2026-12-04 | -79.6 bp | - |

## The journalled target lists against the replay's

| Decision session | Same names | Live | Replay | Only live | Only replay |
|---|---|---|---|---|---|
| 2026-11-17 | **no** | 46 | 48 | - | MAR, TSLA |
| 2026-11-24 | **no** | 6 | 25 | - | A, BDX, CME, COP, CVX, DHR, DIS, GILD, HCA, IQV, ISRG, KDP |
| 2026-12-01 | **no** | 47 | 87 | - | AIZ@2026-11-05, ALLE@2026-11-05, AMT, AWK@2026-11-05, BR@2026-11-05, BRK.B@2026-11-05, CAH@2026-11-05, CBOE@2026-11-05, CDW@2026-11-05, CHD@2026-11-05, COR@2026-11-05, CPAY@2026-11-05 |
