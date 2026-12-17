# trend_momentum: the paper record against the SimBroker replay of the same sessions (Gate C tracking)

Written 2026-12-11 by `scripts/tracking_report.py` (M26 12.5, #874). Run 1283812969414991: Paper · Hunter · $95,000 level aggressive, pot $95,000, started 2026-11-16. The live record is the paper account's own (`kaibot.ledger_day`); the replay reads market data from inside the hold-out under the logged opening of purpose `gate_c_tracking` (`config/holdout.yaml`).

Stop rule 2 of decision 15 section 11: the live daily returns track the replay outside 10 bp (mean absolute difference over a rolling 20 sessions) for 10 sessions in a row. Before the 20th common session it is not judged. This is plumbing evidence, not Gate C of any rule.

- The live universe is the full index (#849): the replay does not apply its ticker boundary yet, so its target lists name store keys where the journal names tickers.
- **Missing session: 2026-12-02** has no ledger row (`kaibot.ledger_day`), so the live return of 2026-12-03 spans 2 sessions. 2026-12-03 is not compared with the replay (#1250).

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

## 2026-12-01 to 2026-12-11: universe every point-in-time member; recorded sizes 268 to 268

Sessions compared: 7. Live -2.74%, replay -1.94%

Mean |difference| +24.7 bp; cumulative -81.7 bp; longest run above 10 bp (rolling 20): 0 sessions; stop rule 2: not judged yet (7 of 20 sessions).

| Session | Live minus replay | Rolling-20 mean absolute |
|---|---|---|
| 2026-12-01 | +44.9 bp | - |
| 2026-12-04 | -97.3 bp | - |
| 2026-12-07 | -2.8 bp | - |
| 2026-12-08 | -0.6 bp | - |
| 2026-12-09 | -18.8 bp | - |
| 2026-12-10 | -7.7 bp | - |
| 2026-12-11 | +0.6 bp | - |

Not compared (the session before has no ledger row): 2026-12-03

## The journalled target lists against the replay's decisions

The acceptance check (#874): on each journalled decision session the decision core (`engine.daily.decide_after_close`) is run on the replay's view of that evening with the book the journal says the live engine held (`md_decision.held`). Same view and same holdings must give the same names. `Ranked` is how many stocks each side ranked: the rule buys from the top 20% of them, so a view that ranked fewer stocks (a decision taken while the store refresh was still running) has a narrower band.

| Decision session | Decided (live) | Same names | Live | Replay | Ranked (live / replay) | Only live | Only replay | Buys that differ |
|---|---|---|---|---|---|---|---|---|
| 2026-11-17 | 2026-11-18 11:55 UTC | **no** | 46 | 48 | 265 / 272 | - | MAR, TSLA | band edge |
| 2026-11-24 | 2026-11-25 16:05 UTC (late) | yes | 6 | 6 | 268 / 272 | - | - | - |
| 2026-12-01 | 2026-12-04 14:31 UTC (late) | **no** | 47 | 87 | 268 / 498 | - | AIZ@2026-11-05, ALLE@2026-11-05, AMT, AWK@2026-11-05, BR@2026-11-05, BRK.B@2026-11-05, CAH@2026-11-05, CBOE@2026-11-05, CDW@2026-11-05, CHD@2026-11-05, COR@2026-11-05, CPAY@2026-11-05, CRL@2026-11-05, CTAS@2026-11-05, DG, DGX@2026-11-05, EG@2026-11-05, EXPD@2026-11-05, FAST, FDS@2026-11-05, GEHC@2026-11-05, HAS@2026-11-05, LH@2026-11-05, MAS@2026-11-05, MSCI@2026-11-05, MSI@2026-11-05, MTD@2026-11-05, NDAQ@2026-11-05, NXPI, RVTY@2026-11-05, SPGI, SWKS@2026-11-05, TYL@2026-11-05, UHS@2026-11-05, VLTO@2026-11-05, VRSN@2026-11-05, VTRS@2026-11-05, WAT@2026-11-05, WRB@2026-11-05, WST@2026-11-05 | inside the band |
| 2026-12-08 | 2026-12-09 02:56 UTC | yes | 24 | 24 | 268 / 497 | - | - | - |

### The free-running replay's target lists (information, not the check)

The SimBroker replay keeps its own book: it fills every order at the close, where the paper venue may leave a market-on-close order unfilled. A name its book held and the live book did not (`held only in the replay`) comes from an earlier fill, not from the decision.

| Decision session | Decided (live) | Same names | Live | Replay | Ranked (live / replay) | Only live | Only replay | Buys that differ | Held only in the replay | Held only live |
|---|---|---|---|---|---|---|---|---|---|---|
| 2026-11-17 | 2026-11-18 11:55 UTC | **no** | 46 | 48 | 265 / 272 | - | MAR, TSLA | band edge | - | - |
| 2026-11-24 | 2026-11-25 16:05 UTC (late) | **no** | 6 | 25 | 268 / 272 | - | A, BDX, CME, COP, CVX, DHR, DIS, GILD, HCA, IQV, ISRG, KDP, KR, MA, MCK, MDT, REGN, ULTA, V | - | A, BDX, CME, COP, CVX, DHR, DIS, GILD, HCA, IQV, ISRG, KDP, KR, MA, MCK, MDT, MPC, PSX, REGN, SNPS, ULTA, V, VLO | - |
| 2026-12-01 | 2026-12-04 14:31 UTC (late) | **no** | 47 | 87 | 268 / 498 | - | AIZ@2026-11-05, ALLE@2026-11-05, AMT, AWK@2026-11-05, BR@2026-11-05, BRK.B@2026-11-05, CAH@2026-11-05, CBOE@2026-11-05, CDW@2026-11-05, CHD@2026-11-05, COR@2026-11-05, CPAY@2026-11-05, CRL@2026-11-05, CTAS@2026-11-05, DG, DGX@2026-11-05, EG@2026-11-05, EXPD@2026-11-05, FAST, FDS@2026-11-05, GEHC@2026-11-05, HAS@2026-11-05, LH@2026-11-05, MAS@2026-11-05, MSCI@2026-11-05, MSI@2026-11-05, MTD@2026-11-05, NDAQ@2026-11-05, NXPI, RVTY@2026-11-05, SPGI, SWKS@2026-11-05, TYL@2026-11-05, UHS@2026-11-05, VLTO@2026-11-05, VRSN@2026-11-05, VTRS@2026-11-05, WAT@2026-11-05, WRB@2026-11-05, WST@2026-11-05 | inside the band | A, BDX, CME, COP, CVX, DHR, DIS, GILD, HCA, IQV, ISRG, KDP, KR, MA, MCK, MDT, REGN, ULTA, V | - |
| 2026-12-08 | 2026-12-09 02:56 UTC | **no** | 24 | 26 | 268 / 497 | HLT, LLY, MAR, PG, RSG, WMT | COP, CRL@2026-11-05, HAS@2026-11-05, MDT, MTD@2026-11-05, REGN, RVTY@2026-11-05, TYL@2026-11-05 | - | COP, CRL@2026-11-05, CVX, HAS@2026-11-05, MDT, MTD@2026-11-05, REGN, RVTY@2026-11-05, SWKS@2026-11-05, TYL@2026-11-05 | HLT, LLY, MAR, PG, RSG, WMT |
