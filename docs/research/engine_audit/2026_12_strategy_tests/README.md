# Strategy tests of 24 December 2026 (engine audit, stage C)

Eight ideas from the engine audit, each written down in `docs/prereg/` before its run and checked by a second reader on
made-up data. The engine tests were then corrected by dated amendments; the screen needed none. Each ran once on real
prices. **None of the five rules run as their own account beat the same amount of SPY. The two screened ideas did not
get that far. Nothing here starts a rule, and no setting may be picked from these tables.**

- Window: 1 May 2017 to 31 December 2024 (1,931 sessions). The hold-out from January 2025 on was not read.
- The one engine core with `SimBroker`, cost model v2, orders filled at the 15:50 price, S&P 500 members of each day,
  Balanced level, one $100,000 account per run. Gate v3 as committed (`gate_v3.yaml` sha256 `9f7c46c8…`), decision 33 included.
- Active return = above the same amount of SPY, session by session.

## Results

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

1. **The volatility cap does what it says and no more.** The worst days are milder, and slightly milder than by simply
   holding 90% of the book (3.2% lower, interval 0.04% to 6.7%, so barely). It earned 5.4% a year against 7.2%. It stays
   a candidate for the question "how much fall do you want", never for "how to earn more".
2. **Twelve settings of two close relatives span 4.8% to 9.1% a year** (the parent 4.8% to 7.3%, the averaged look-back
   6.0% to 9.1%). The `long` neighbour is the best row of all runs. The best of many tries can look like that by chance; choosing it would be the error the gate exists for.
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

So the code is not the cause; the stored history is. In November it first held 489 stocks, now 718: former index members
were added, and leaving them out flatters a test. That does not explain the last step. The store already held 716 stocks
on 9 December (8.31%, largest fall 18.37%, cost model v1), and the 22 December run gave 8.35%. **The change between 22
and 24 December is unexplained.** Taking out the three new keys (LNG, MOS, ROIV) or setting the membership date back did
not bring the old figure back, and no stored price of an index member inside the window was revised in those days. It
must be found before the review of `trend_momentum` on 25 to 31 January. The three rows for 24 December come from
direct checks without a report file; the 15:50 figures are also in every report here.

## Limits

- One run each, one market period of 7.7 years. With tracking errors of 4% to 16% a year, a true edge below roughly 2 to
  9 points a year could not be told from luck.
- Sector labels are today's, and 435 of 718 stocks (mostly former members) have none and count as their own sector, so the
  40% sector limit binds less in these tests than in the running engine.
- 0.5% to 2.2% of the fills had no real 15:50 price and used the closing print (`volcap` and `riskshare` print no share).
- The first start of `band` and `ensemble` was stopped by the machine for lack of memory before anything was printed or
  logged; both were started again from the beginning, alone.
- The filter's best-case run, with the exact report dates known in advance, earned less (5.6% a year) than the filter with
  estimated dates (7.5%) and than no filter (7.2%): a sign that differences of this size are luck.
- `trials.jsonl` in this folder holds the rows of these runs (34 counted settings). They are to be appended unchanged
  to the registry on the Mac.
- [Description of the momentum rules](momentum_description.md): no test, no verdict, never to choose a setting.
