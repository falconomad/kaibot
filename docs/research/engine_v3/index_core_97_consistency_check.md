# The 97% index core, the original design, run once: the write-up (ticket 6.10, #710)

**Hindsight. A consistency check, never a clean test.** Both pre-registrations say so in their Amendment 6
(`docs/prereg/index_core.md`, `docs/prereg/index_core_trend_momentum.md`; `design_saw_holdout: true`). The runs were
decided on 26 Nov 2026, after the 27% and 80% results and the 80% control book had been seen. The value 97 is the
one `index_core.md` froze on 22 Nov 2026, before any run.

**The hold-out was not read.** Every number here is on the research window, 2017-05-01 to 2024-12-31
(`--end 2024-12-31`). Nothing after 2024 was computed.

**No setting changes.** The live index cap stays 27% at every level (`config/index_core.yaml`, `enabled: false`;
`BOOK_HARD_CEILINGS`). 97% exists only as a research script argument.

## Where the numbers come from

Every number below is copied from a run's own output or from the gate's re-score. None is computed here:

| Run | Job (research runner) | Report | Posted |
|---|---|---|---|
| The core at 97% | `index-core-97-2026-11-26` | `index_core_aggressive_pit_cap97_20261127T101525.json` | #710, 27 Nov 2026 10:15 UTC |
| The book at 97%, before #812 | `index-core-book-97-2026-11-26` | `index_core_trend_momentum_aggressive_pit_cap97_20261127T104028.json` | #710, 27 Nov 2026 10:40 UTC; **superseded** (501-key view, #812) |
| The book at 97%, after #812 (726 keys) | `index-core-book-97-after812-2026-11-27` | `index_core_trend_momentum_aggressive_pit_cap97_20261129T220133.json` | #812, 29 Nov 2026 22:01 UTC |
| Gate v3.1 re-score of all of them | `gate-v3-1-rescore-after812-complete-2026-11-30` | `docs/research/results/gate_v3_rescore.md`, generated 2026-11-30T10:26:44Z | the runner's results PR #951 |

The index core holds SPY only, so #812 (the 501-key view of the point-in-time universe) does not touch it: its
27 Nov run stands. The book has a stock sleeve, so only its post-#812 run counts. Its pre-#812 run is kept here as
history.

## Results, at Hunter, idle cash at 0% (the judged view)

SPY on the same sessions: CAGR **14.39%**, maximum drawdown **33.78%**.

| | CAGR | Max drawdown | Drawdown / SPY's | CAGR - SPY, points |
|---|---|---|---|---|
| Core 27% (24 Nov) | 3.38% | 5.13% | 0.15 | -11.01 |
| Core 80% (25 Nov) | 10.09% | 15.33% | 0.45 | -4.30 |
| **Core 97% (27 Nov)** | **12.20%** | **18.32%** | **0.54** | **-2.19** |
| Book 27% (after #812) | 4.17% | 6.93% | 0.21 | -10.22 |
| Book 80% (after #812) | 10.95% | 16.19% | 0.48 | -3.44 |
| **Book 97% (after #812)** | **12.01%** | **18.80%** | **0.56** | **-2.38** |
| Control book 97%, offset 0 (after #812) | 12.39% | 20.21% | 0.60 | -2.00 |

The core's neighbours at 97% were: `vol12` 11.21% / 15.64%, `vol18` 12.28% / 20.90%, `lookback63` 10.85% / 23.35%,
`daily` 11.73% / 18.64% and `nocap` 13.14% / 31.55%. At Balanced (57%) the core made 7.18% / 10.82%, and at Careful
(27%) 3.36% / 5.13%. The core's costs (1x, 2x, 3x, 0x, stress) moved its CAGR only between 12.13% and 12.29%.

## The verdict under gate v3.1 (decision 18), as the re-score prints it

| Book | N (book idea) | B2 chance (deflated Sharpe over SPY's) | B1 | B2 | B3 | B4 | B5 | B6 | B7 | Book over control | Gate v3 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `index_core`, 97% | 18 | 0.256 | pass | FAIL | FAIL | FAIL | pass | pass | pass | n/a | **fail, hindsight** |
| `index_core_trend_momentum`, 97% | 18 | 0.177 | pass | FAIL | FAIL | FAIL | pass | FAIL | FAIL | -0.50 points a year (median; -0.52 to -0.38 over 5 offsets); 90% interval -1.15 to 0.42 | **fail, hindsight** |

- **B2.** Both books miss B2's first branch on return alone: SPY minus 2 points is 12.39%. The core is 0.19
  points short and the book 0.38 points. Their drawdowns, 0.54 and 0.56 times SPY's, are well inside the branch's
  0.75. The chance test fails by much more than that: a deflated Sharpe of 0.256 and 0.177 against the 0.9 it
  needs. In the bootstrap (mean block 20 sessions), a branch holds in 37.3% of resampled decades for the core and
  32.9% for the book.
- **B6 and B7, the sleeve.** `trend_momentum_sleeve` fails the sleeve test again, as the amendment expected, so
  the book fails by construction. **B7 (the book against its control book at 97%) fails.** At every start offset the
  book trails the control, which holds the same SPY plus the sleeve's 10% budget in SPY (cut to 97% of equity,
  Amendment 6). The median gap is half a point a year. The sleeve costs return, and B7 is its measure.
- **The same story at every cap.** At 27%, 80% and 97% the core is a cheaper-drawdown SPY that trails SPY by about
  the share it holds in cash at 0%. The sleeve takes return away at every cap. The original design, at its own cap,
  tells the same story as 27% and 80%, and that was the check this ticket asked for.

## N counted

- `index_core`: **18** configurations (12 before, plus the six of the 97% run). This is what Amendment 6 expected
  (12 -> 18), and the re-score uses N = 18.
- `index_core_trend_momentum`: the re-score counts **N = 18**, not the 24 that Amendment 6 expected. The amendment
  counted 18 before the 97% run (27%, 80% and the 80% repeat of #706) plus six. Decision 21
  (`docs/decisions/21_reruns.md`, #873) changed the count: a run that has an identical re-run on corrected data
  counts 0. Each book run before #812 has such a re-run after it (27%, 80% and 97%), and the #706 repeat is the
  80% configuration again. What remains is three caps of six configurations each. This is the gate's count, read
  from the re-score; it is not recomputed here.
  A larger N would only make the chance test stricter, and it fails at 18 already.

## What this does not decide

- **The goal metric is the owner's** (#731; third audit S-13, ticket 12.6, #875). B2 above is today's B2, unchanged
  number for number (decision 18 does not take that decision). If the owner changes the goal metric, it applies only
  to books pre-registered after that record. These runs keep the verdict printed here.
- The ticket's longer list (a frozen volatility cap, a two-tranche weekly neighbour, a T-bill ETF for idle cash as a
  reported variant) is not this run. `index_core.md` says a changed construction is a new pre-registration. The
  judged view is 0% cash. The Treasury-bill view of idle cash is in the re-score's JSON, printed and not judged.
- A pass would have allowed only a proposal to the stakeholder. There is none, and no further cap is tried under
  either file.
