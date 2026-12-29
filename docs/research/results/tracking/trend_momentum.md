# trend_momentum: the paper record against the SimBroker replay of the same sessions (Gate C tracking)

Written 2026-12-24 by `scripts/tracking_report.py` (M26 12.5, #874). Run 1283812969414991: Paper · Hunter · $95,000 level aggressive, pot $95,000, started 2026-11-16. The live record is the paper account's own (`kaibot.ledger_day`); the replay reads market data from inside the hold-out under the logged opening of purpose `gate_c_tracking` (`config/holdout.yaml`).

Stop rule 2 of decision 15 section 11: the live daily returns track the replay outside 10 bp (mean absolute difference over a rolling 20 sessions) for 10 sessions in a row. Before the 20th common session it is not judged. This is plumbing evidence, not Gate C of any rule.

- The live universe is the full index (#849) from the decision of 2026-12-15: the replay names 320 store keys by their tickers from then on, as the live view does, and trades none of them before.
- **Missing session: 2026-12-02** has no ledger row (`kaibot.ledger_day`), so the live return of 2026-12-03 spans 2 sessions. 2026-12-03 is not compared with the replay (#1250).

## Stop rule 2 on the whole record (every segment pooled, #1241)

The rule as decision 15 section 10 and `config/gate_v2.yaml` `gate_c.tracking` state it: rolling 20 sessions of the paper record, 10 bp, 10 in a row. It is judged on every compared session since the start, across universe changes: each replay session already uses the universe that session had. The segments below are information.

Sessions compared: 26. Live -1.19%, replay +0.34%. Mean |difference| +25.7 bp; latest rolling-20 +22.0 bp; longest run above 10 bp: 7 sessions; stop rule 2: not fired.

Where the gap comes from (one likely cause per session from the journal; a label, not a decomposition):

| Cause | Sessions | Sum of abs(live - replay) | Share |
|---|---|---|---|
| before the first decision | 2 | 0.0 bp | 0% |
| unfilled orders | 5 | 376.5 bp | 56% |
| data timing | 19 | 291.3 bp | 44% |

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

## 2026-12-01 to 2026-12-14: universe every point-in-time member; recorded sizes 268 to 268

Sessions compared: 8. Live -3.29%, replay -2.48%

Mean |difference| +23.0 bp; cumulative -83.6 bp; longest run above 10 bp (rolling 20): 0 sessions; stop rule 2: not judged yet (8 of 20 sessions).

| Session | Live minus replay | Rolling-20 mean absolute |
|---|---|---|
| 2026-12-01 | +44.9 bp | - |
| 2026-12-04 | -88.0 bp | - |
| 2026-12-07 | -4.9 bp | - |
| 2026-12-08 | -5.9 bp | - |
| 2026-12-09 | +5.3 bp | - |
| 2026-12-10 | -16.8 bp | - |
| 2026-12-11 | -7.5 bp | - |
| 2026-12-14 | -10.7 bp | - |

Not compared (the session before has no ledger row): 2026-12-03

## 2026-12-15 to 2026-12-24: universe every point-in-time member; recorded sizes 491 to 492

Sessions compared: 8. Live +1.97%, replay +2.09%

Mean |difference| +7.2 bp; cumulative -12.1 bp; longest run above 10 bp (rolling 20): 0 sessions; stop rule 2: not judged yet (8 of 20 sessions).

| Session | Live minus replay | Rolling-20 mean absolute |
|---|---|---|
| 2026-12-15 | -21.9 bp | - |
| 2026-12-16 | -11.0 bp | - |
| 2026-12-17 | -0.5 bp | - |
| 2026-12-18 | +4.1 bp | - |
| 2026-12-21 | -1.5 bp | - |
| 2026-12-22 | +8.4 bp | - |
| 2026-12-23 | +0.7 bp | - |
| 2026-12-24 | +9.7 bp | - |

## Tracking at the journalled send minute (#1484, audit 4 R-10)

A second SimBroker replay of the same sessions, the same engine path (`run_daily`, 15:50 execution, cost model v2, as the judged 15:50 runs): each session's near-close orders fill at the open of the minute the paper engine really sent them in (`om_intent.created`; a name the live engine did not order that session at the session's median send minute), not at the closing print. A name or session without a minute bar fills at the closing print. Stop rule 2 above stays judged on the closing-print replay; this section is information: how much of the gap the send minute and the cost model explain.

Paper orders priced at their own send minute: 0 of 136.

Sessions compared: 26. Live -1.19%, send-minute replay +0.32%. Mean |difference| +25.7 bp (closing-print replay: +25.7 bp); longest run above 10 bp (rolling 20): 7 sessions.

| Session | Live minus closing-print replay | Live minus send-minute replay | Median send minute (ET) |
|---|---|---|---|
| 2026-11-16 | +0.0 bp | +0.0 bp | - |
| 2026-11-17 | +0.0 bp | +0.0 bp | - |
| 2026-11-18 | +1.1 bp | +1.7 bp | 09:31 |
| 2026-11-19 | +121.9 bp | +121.9 bp | - |
| 2026-11-20 | +43.0 bp | +43.0 bp | 09:31 |
| 2026-11-23 | -61.7 bp | -61.7 bp | - |
| 2026-11-24 | -148.8 bp | -148.8 bp | - |
| 2026-11-25 | -5.1 bp | -5.1 bp | 09:31 |
| 2026-11-27 | -27.8 bp | -27.8 bp | - |
| 2026-11-30 | +16.7 bp | +16.7 bp | - |
| 2026-12-01 | +44.9 bp | +44.9 bp | - |
| 2026-12-04 | -88.0 bp | -87.9 bp | 15:53 |
| 2026-12-07 | -4.9 bp | -4.9 bp | - |
| 2026-12-08 | -5.9 bp | -6.0 bp | - |
| 2026-12-09 | +5.3 bp | +5.3 bp | 15:50 |
| 2026-12-10 | -16.8 bp | -16.8 bp | - |
| 2026-12-11 | -7.5 bp | -7.5 bp | - |
| 2026-12-14 | -10.7 bp | -10.7 bp | 13:35 |
| 2026-12-15 | -21.9 bp | -21.9 bp | - |
| 2026-12-16 | -11.0 bp | -10.9 bp | 15:50 |
| 2026-12-17 | -0.5 bp | -0.5 bp | - |
| 2026-12-18 | +4.1 bp | +4.1 bp | - |
| 2026-12-21 | -1.5 bp | -1.5 bp | - |
| 2026-12-22 | +8.4 bp | +8.4 bp | - |
| 2026-12-23 | +0.7 bp | +0.7 bp | - |
| 2026-12-24 | +9.7 bp | +10.1 bp | - |

## The paper book against SPY (audit 4 R-15)

26 sessions (2026-11-16 to 2026-12-24): mean daily active return +0.2 bp, tracking error 25.7% a year, t = +0.01. The book holds a few dozen names at nearly full investment, so it is a concentrated bet against the index. At this tracking error an active return of 5% a year needs about 26,566 sessions to show at t = 2: a few weeks are no evidence of skill or of its absence. Information, not a test.

## Fill quality of the paper orders (#1249, audit 4 R-10)

From the journal only: orders sent per session, the share of their quantity the paper venue filled, and the send minute against 15:50 ET (the minute the judged backtest fills at). SimBroker fills every order in full; the paper venue may not (18 Nov 2026: 23 of 30 expired). Prices against the 15:50 open and the send minute's open need minute bars: they are in the next section (#1483).

| Session | Orders (buy / sell) | Filled share of quantity | Full / part / none | Expired | Sent, minutes after 15:50 (first / median / last) |
|---|---|---|---|---|---|
| 2026-11-18 | 30 (30 / 0) | 24.5% | 4 / 3 / 23 | 26 | -378.8 / -378.7 / -378.6 |
| 2026-11-20 | 7 (0 / 7) | 0.0% | 0 / 0 / 7 | 0 | -379.0 / -379.0 / -379.0 |
| 2026-11-25 | 8 (0 / 8) | 11.9% | 1 / 0 / 7 | 0 | -379.0 / -379.0 / +1.4 |
| 2026-12-04 | 55 (24 / 31) | 42.2% | 26 / 0 / 29 | 0 | -379.0 / +3.0 / +6.1 |
| 2026-12-09 | 2 (0 / 2) | 100.0% | 2 / 0 / 0 | 0 | +0.2 / +0.2 / +0.2 |
| 2026-12-14 | 24 (0 / 24) | 0.0% | 0 / 0 / 24 | 0 | -136.9 / -134.3 / -129.9 |
| 2026-12-16 | 10 (4 / 6) | 100.0% | 10 / 0 / 0 | 0 | +0.2 / +0.2 / +0.3 |

## Realised slippage of the paper fills (#1483, audit 4 R-10)

Each filled paper order's average price in basis points against the order (positive: it cost more), value-weighted per session: against the open of the 15:50 ET minute (what the judged backtest fills at), against the open of the minute the order was really sent in (`om_intent.created`), and against the price cost model v2 gives the same order at the 15:50 open; `v2 modelled` is the model's own cost. Minute bars of these sessions are inside the hold-out: they are read under this job's `gate_c_tracking` opening (Product, 15 Dec 2026, #1249 option A).

Orders 136, filled 46; priced against the 15:50 open 0, against the send minute's open 0.

No minute bars up to 2026-12-24 in the runner's data for: A, ABBV, APA, BBY, BDX, BIIB, CME, COP, CVX, DHR, DIS, GILD, HCA, HLT, IQV, ISRG, KDP, KR, LLY, MA, MAR, MCK, MDT, MPC, PFE, PG, PSX, REGN, RSG, SNPS, TMO, TSLA, ULTA, V, VLO, WMT, XOM.

| Session | Orders | Priced | bp vs 15:50 open | bp vs send-minute open | bp vs v2 price | v2 modelled bp | Scatter / worst vs 15:50 |
|---|---|---|---|---|---|---|---|
| 2026-11-18 | 30 | 0 | - | - | - | - | - / - |
| 2026-11-20 | 7 | 0 | - | - | - | - | - / - |
| 2026-11-25 | 8 | 0 | - | - | - | - | - / - |
| 2026-12-04 | 55 | 0 | - | - | - | - | - / - |
| 2026-12-09 | 2 | 0 | - | - | - | - | - / - |
| 2026-12-14 | 24 | 0 | - | - | - | - | - / - |
| 2026-12-16 | 10 | 0 | - | - | - | - | - / - |

## The journalled target lists against the replay's decisions

The acceptance check (#874): on each journalled decision session the decision core (`engine.daily.decide_after_close`) is run on the replay's view of that evening with the book the journal says the live engine held (`md_decision.held`). Same view and same holdings must give the same names. `Ranked` is how many stocks each side ranked: the rule buys from the top 20% of them, so a view that ranked fewer stocks (a decision taken while the store refresh was still running) has a narrower band.

| Decision session | Decided (live) | Same names | Live | Replay | Ranked (live / replay) | Only live | Only replay | Buys that differ |
|---|---|---|---|---|---|---|---|---|
| 2026-11-17 | 2026-11-18 11:55 UTC | **no** | 46 | 47 | 265 / 270 | - | TSLA | band edge |
| 2026-11-24 | 2026-11-25 16:05 UTC (late) | yes | 6 | 6 | 268 / 270 | - | - | - |
| 2026-12-01 | 2026-12-04 14:31 UTC (late) | yes | 47 | 47 | 268 / 270 | - | - | - |
| 2026-12-08 | 2026-12-09 02:56 UTC | yes | 24 | 24 | 268 / 270 | - | - | - |
| 2026-12-15 | 2026-12-16 08:31 UTC | yes | 20 | 20 | 490 / 494 | - | - | - |
| 2026-12-22 | 2026-12-23 08:31 UTC | yes | 20 | 20 | 491 / 494 | - | - | - |

### The free-running replay's target lists (information, not the check)

The SimBroker replay keeps its own book: it fills every order at the close, where the paper venue may leave a market-on-close order unfilled. A name its book held and the live book did not (`held only in the replay`) comes from an earlier fill, not from the decision.

| Decision session | Decided (live) | Same names | Live | Replay | Ranked (live / replay) | Only live | Only replay | Buys that differ | Held only in the replay | Held only live |
|---|---|---|---|---|---|---|---|---|---|---|
| 2026-11-17 | 2026-11-18 11:55 UTC | **no** | 46 | 47 | 265 / 270 | - | TSLA | band edge | - | - |
| 2026-11-24 | 2026-11-25 16:05 UTC (late) | **no** | 6 | 25 | 268 / 270 | - | A, BDX, CME, COP, CVX, DHR, DIS, GILD, HCA, IQV, ISRG, KDP, KR, MA, MCK, MDT, REGN, ULTA, V | - | A, BDX, CME, COP, CVX, DHR, DIS, GILD, HCA, IQV, ISRG, KDP, KR, MA, MCK, MDT, MPC, PSX, REGN, SNPS, ULTA, V, VLO | - |
| 2026-12-01 | 2026-12-04 14:31 UTC (late) | yes | 47 | 47 | 268 / 270 | - | - | - | A, BDX, CME, COP, CVX, DHR, DIS, GILD, HCA, IQV, ISRG, KDP, KR, MA, MCK, MDT, REGN, ULTA, V | - |
| 2026-12-08 | 2026-12-09 02:56 UTC | **no** | 24 | 23 | 268 / 270 | LLY, WMT | REGN | - | COP, CVX, MDT, REGN, TSLA | LLY, WMT |
| 2026-12-15 | 2026-12-16 08:31 UTC | **no** | 20 | 19 | 490 / 494 | LLY, WMT | REGN | - | REGN | LLY, WMT |
| 2026-12-22 | 2026-12-23 08:31 UTC | **no** | 20 | 19 | 491 / 494 | LLY, WMT | REGN | - | REGN | LLY, WMT |
