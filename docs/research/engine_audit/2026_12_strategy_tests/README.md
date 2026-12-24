# Strategy tests of 24 December 2026 (engine audit, stage C)

Eight ideas from the engine audit, each written down in `docs/prereg/` before its run and checked by a second reader on
made-up data. The engine tests were then corrected by dated amendments; the screen needed none. Each ran once on real
prices, and the six engine tests once more on a corrected store (see [The repeat](#the-repeat-on-a-corrected-store)).
**No idea is left: every rule run as its own account was rejected in at least one of its two runs. None of the five rules run as their own account beat the same amount of SPY. The two screened ideas did not
get that far. Nothing here starts a rule, and no setting may be picked from these tables.**

- Window: 1 May 2017 to 31 December 2024 (1,931 sessions). The hold-out from January 2025 on was not read.
- The one engine core with `SimBroker`, cost model v2, orders filled at the 15:50 price, S&P 500 members of each day,
  Balanced level, one $100,000 account per run. Gate v3 as committed (`gate_v3.yaml` sha256 `9f7c46c8…`), decision 33 included.
- Active return = above the same amount of SPY, session by session.

## Results of the first run

| Idea | Verdict | Main figure | Active return a year | Report |
|---|---|---|---|---|
| Momentum without market and sector (`screen_residual_mom_12_1`) | no skill shown in the first screen | rank correlation 0.013, t 0.73, p 0.23 (needed 0.0225) | not run | [screen](screen.md) |
| Quality with momentum (`screen_quality_mom_12_1`) | cannot be judged, rejected by its own data rule | gross profit known for 43% of members, 70% needed | not run | [screen](screen.md) |
| Smaller book when it is volatile (`trend_momentum_volcap`) | **not rejected**, fails gate v3 | mean loss on the worst 5% of days 13.0% lower (90% interval 10.2% to 16.1%) | -2.65%, parent -2.05% | [volcap](trend_momentum_volcap.md) |
| Size by shared risk (`trend_momentum_riskshare`) | rejected | forecast error 4.69 points; the book's own past 60 days: 3.78 | -2.45%, parent -2.05% | [riskshare](trend_momentum_riskshare.md) |
| Longer holding in four parts (`trend_momentum_band`) | rejected | turnover over the money invested 0.85 of the parent's, 0.67 needed | -0.73% at 26% invested | [band](trend_momentum_band.md) |
| Averaged look-back (`trend_momentum_ensemble`) | rejected | spread between settings 1.25 times the parent's, at most 0.67 allowed | -2.04% | [ensemble](trend_momentum_ensemble.md) |
| Low-beta stocks (`low_beta_sleeve`) | rejected | 3.2% a year with a 33% fall; correlation with momentum 0.04 | -9.03% | [low beta](low_beta_sleeve.md) |
| Earnings: no new buy just before a report (`no_buy_before_report`) | does not pass as a filter | stopped 32 buys; +0.25% a year (90% interval -0.64% to 1.11%), but not better at doubled costs | not a rule of its own | [filter](earnings_filter.md) |
| Earnings surprise from company filings (`sue_sec_*`) | not testable | the store holds no earnings per share | not run | `docs/prereg/earnings_surprise_drift.md`, Amendment 1 |

`trend_momentum` itself, in the same runs: 7.21% a year, largest fall 24.05%, active return -2.05% a year.

## What the results mean

1. **The volatility cap fails gate v3 in the first run, and the repeat adds a rejection mark.** The worst days are milder in both runs, but in the second the gain over
   simply holding 90% of the book can no longer be told from zero (2.8% lower, interval -6.67% to +0.75%), which is its fourth
   mark. In the first run the same interval missed zero by 0.04 points. It earned 5.4% and 5.9% a year against 7.2% and 7.5%.
   Who wants a smaller fall can hold less.
2. **In the first run, twelve settings of two close relatives span 4.8% to 9.1% a year** (the parent 4.8% to 7.3%, the averaged look-back
   6.0% to 9.1%). The `long` neighbour is the best row of all runs. In the repeat the range is 4.5% to 8.4% and another setting is best (the
   parent's `exit30`). The best of many tries can look like that by chance; choosing it would be the error the gate exists for.
3. **The band's design defeats itself.** With 8 stocks a part, the list filled from the top 10% (about 48 names) at every decision, so
   the wider entry line of the neighbour `noband` never matters: its run is identical to the rule's, trade for trade.
   That neighbour tested nothing. The book was only 26% invested.
4. **Low beta failed on return, not on being different.** It moved independently of momentum as hoped. Gate v3's S3 is
   "unknown" there because the random portfolios could not match its exposure (up to 8.4 points off, 2 allowed). For
   what it is worth, it ended below 99% of them. Its return rises and falls without order from no costs to triple costs
   (3.2% to 4.2%): with so few trades, small differences in the path matter more than the costs do.

## Why the parent's figures moved

Earlier pages show `trend_momentum` at 7.7% to 8.4% a year with a largest fall of 17% to 22%. On the store of 24 December
the engine code the 22 December run used (`954aac65`), today's `main` (`56f27e22`) and the audit branch give the same
figures wherever two of them were run alike:

| Store and code | Fill | Return a year | Largest fall |
|---|---|---|---|
| 25 November, 489 stocks | close / 15:50 | 8.19% / 7.74% | 17.69% / 20.20% |
| 26 November re-run, which replaced it | 15:50 | 8.01% | 20.15% |
| 22 December, code `954aac65`, cost model v1 | close | 8.35% | 18.37% |
| 24 December, 718 stocks, code `954aac65` and audit branch, cost model v1 | close | 8.08% | 20.89% |
| 24 December, `main` | close / 15:50 | 7.83% / 7.21% | 20.72% / 24.05% |
| 24 December, audit branch | 15:50 | 7.21% | 24.05% |
| 24 December, corrected split check (direct check, no report file), code `954aac65`, cost model v1 | close | 8.35% | 18.37% |
| 24 December, corrected split check, research branch, cost model v2 | 15:50 | 7.49% | 23.21% |

So the code is not the cause; the stored data is. In November it first held 489 stocks, now 718: former index members were
added, and leaving them out flatters a test. The last step, from 22 to 24 December, was a **fault in the store's split
check**. Alpaca corrected the volume of 22 December in one of its two series only. The check read the difference as a
split dispute for NFLX, AMT, XLU and the former keys of AKAM and BRK.B, and a disputed stock without a price step is never
bought, in any year. Without these five marks the old code gives the 22 December figures to both decimals (a direct check). Repair: pull request
#2168. The same marks reach the running engine, which reads the same store: until the repair is installed it cannot buy these stocks
either.

## The repeat on a corrected store

Written down first (the newest amendment of each file, commit `e400b0f9`): same code, window, costs and marks, one run,
logged again; a rule goes on only if it passes in **both**. The gate marks these runs "hindsight", rightly: the first result
was known. The store is the same copy with the split check of #2168 (its first commit `19fad526` and its final commit
`c0de3176` give the same table).

| Idea | First run | Repeat | Why, in the repeat | Report |
|---|---|---|---|---|
| `trend_momentum_volcap` | not rejected, fails gate v3 | **rejected** | no better than holding less; active return -2.26% a year | [repeat](repeat/trend_momentum_volcap.md) |
| `trend_momentum_riskshare` | rejected | rejected | forecast error 4.66 points; the book's own past 60 days: 3.74 | [repeat](repeat/trend_momentum_riskshare.md) |
| `trend_momentum_band` | rejected | rejected | turnover ratio 0.85; active return -0.56% a year | [repeat](repeat/trend_momentum_band.md) |
| `trend_momentum_ensemble` | rejected | rejected | fails S1; the spread mark holds this time (0.44 against 1.25; 90% interval 0.36 to 1.67), so it is unstable | [repeat](repeat/trend_momentum_ensemble.md) |
| `low_beta_sleeve` | rejected | rejected | 3.2% a year, 33% fall, active return -8.97% | [repeat](repeat/low_beta_sleeve.md) |
| `no_buy_before_report` | does not pass | does not pass | worse than the book alone: -0.71% a year, 90% interval -1.65% to 0.15% | [repeat](repeat/earnings_filter.md) |

`trend_momentum` itself on the corrected store: 7.49% a year, largest fall 23.21%, active return -1.71% a year.

Four wrongly missing stocks and one sector fund, out of 718 keys, moved the yearly return of single runs by up to 1.4 points, and one spread ratio from 1.25 to 0.44. **Differences of that
size between settings cannot be told from data noise.** The first
screen also ran without these five and was not repeated: its p of 0.23 is ten times the 0.0225 it needed, over
about 500 stocks a day, and the quality idea failed on missing company data, which this does not touch.

## Limits

- Two runs on almost the same data, one market period of 7.7 years. With tracking errors of 4% to 16% a year, a true edge below roughly 2 to
  9 points a year could not be told from luck.
- Sector labels are today's, and 435 of 718 stocks (mostly former members) have none and count as their own sector, so the
  40% sector limit binds less in these tests than in the running engine.
- 0.5% to 2.2% of the fills had no real 15:50 price and used the closing print (`volcap` and `riskshare` print no share).
- The first start of `band` and `ensemble` was stopped by the machine for lack of memory before anything was printed or
  logged; both were started again from the beginning, alone.
- The filter's best-case run, with the exact report dates known in advance, earned less (5.6% a year) than the filter with
  estimated dates (7.5%) and than no filter (7.2%): a sign that differences of this size are luck.
- `trials.jsonl` in this folder holds the rows of these runs (66 counted settings, 32 of them from the repeat). They are to be appended unchanged
  to the registry on the Mac.
- [Description of the momentum rules](momentum_description.md): no test, no verdict, never to choose a setting.
