# Pre-registration: screen batch `2026_12_residual_quality` (residual momentum; quality with momentum)

- **Batch:** `2026_12_residual_quality`, one run of the tier-one screen (`docs/research/tier_one_screen/design.md`)
- **Candidates:** `screen_residual_mom_12_1` and `screen_quality_mom_12_1`
- **Status:** pre-registered
- **Date:** 2026-12-24
- **Author:** Backend-quant
- **Source:** the engine audit of 24 Dec 2026 (A1), section 8, candidates 4 and 5. The definitions and the rejection
  rules are A1's. Where A1's words leave a choice open, this file makes it and says so.
- **Family:** `cross_sectional_momentum`
- **design_saw_holdout:** true. No number from 2025 on was used for a setting here, but the family's rules were run on data
  up to November 2026 before the freeze, and those results are known.
- **Primary hypothesis:** false
- **Why in `addenda/`:** these are screen candidates, not rules. A rule's file in `docs/prereg/` puts it in a family of
  `config/gate_v3.yaml`; design section 5 does that only for a survivor (section "What follows" below).
- **Frozen when committed.** A later change is a dated `## Amendment n` at the end, before the run.

## Hypotheses

1. **Residual momentum.** The part of a stock's past year that is its own, not the market's or its sector's, continues
   more reliably than its whole return. We expect a small positive rank correlation with the next month's return.
2. **Quality with momentum.** The trends of firms with high gross profit for their assets are less fragile. Ranking on
   both should order next month's returns better than momentum alone, on the same stocks.

The likely result of both is "not proven" (section "Power").

## Who is on the other side of the trade

1. Holders who sell a stock's own good news too early (disposition effect), and investors who buy whole sectors or the
   index and so do not price company news at once.
2. Investors who pay for cheap or exciting stocks and overlook dull, profitable ones; momentum funds that ignore the
   accounts. Both groups are smaller in large US stocks than in the published samples.

## Published evidence

Quoted from memory, not looked up again: Blitz, Huij and Martens (2011), "Residual momentum": about the return of total
momentum at about half its volatility, US stocks 1930 to 2009, long minus short, monthly data, three factors. Novy-Marx
(2013), "The other side of value": gross profit to assets predicts returns about as well as book to market. Asness,
Frazzini and Pedersen (2019), "Quality minus junk". All are long minus short on wider samples, before most costs. Effects
after publication are usually smaller (McLean and Pontiff 2016). Large US stocks since 2017 may show nothing.

## Data and its known flaws

- Daily store, point-in-time S&P 500 (`--universe pit`), split-adjusted closes without dividends, a missing close carried at
  most 5 sessions. A stock is ranked on a day only when it passes the rules' own filter that day (index member, price at
  least $5, 20-day dollar volume at least $50M).
- **Sector labels are today's.** Source: `config/universe_history.yaml`, else `ingest/sp500/sectors.csv`. A company that
  left the index has none. So "sector unknown" is itself a mark of a company that later left, and the sector average is
  the average of names still here. That can leak the future into the residual score. The run reports how many ranked names had
  no sector, and the sleeve's first neighbour uses no sector at all.
- **SEC company facts** (`data/fundamentals`, built 24 Nov 2026), read with `available_date <= decision day`
  (available_date = filing day + 1 day). Later restatements count only from the day after they were filed. A value is
  the first the store's reader prefers; free-text or wrongly tagged accounts are not repaired.
- **Gross profit is missing for more than half of the companies.** The store holds the tag `GrossProfit` only; many firms
  report revenue and cost of revenue without it, and the store has no cost of revenue. Counted before writing this file,
  by date only, no price read: of the index members that are not financials, 40% to 44% have a usable value on each
  1 June and 1 December from 2017 to 2024 (174 to 193 of 430 to 441). **So candidate 2 is expected to fail its own coverage
  rule.** It is registered and counted all the same, as A1 ranks it.
- The screen measures from the decision day's close, the same close the score reads. The sleeve run does not.

## Exact definitions

Decision days: the first session of each month from 2017-05-01 whose next 21 sessions end by 2024-12-31 (91 months).
Let `k` be the decision day's row, `c` the closes, `r(j,t) = c(j,t)/c(j,t-1) - 1`, `m` SPY.

**`screen_residual_mom_12_1`**

- Window `W`: the 252 returns `t = k-251 .. k`. All 253 closes of the stock must be there, else it is not ranked.
- Sector average `s(j,t)`: the equal-weight mean of `r(i,t)` over the other stocks `i != j` with the same label that passed the
  filter at the close of `t-1` and have a return at `t`. If any `t` in `W` has fewer than 5 such stocks, or the
  stock has no label, the stock is regressed on SPY only.
- Least squares over `W` with a constant: `r(j,t) = a + b r(m,t) + g s(j,t) + e(t)`.
- Score = `sum over t = k-251 .. k-21 of (a + e(t))`, divided by `sqrt(sum over W of e(t)^2 / (252 - p))`, `p` the number of
  coefficients (3, or 2 with SPY only). The 231 returns summed are exactly those of 12-1 momentum.
- **Choice made here: the constant stays in the sum.** With a constant, the 252 errors `e(t)` sum to zero, so the sum
  of `e(t)` over the first 231 days is minus the sum over the last 21: the score would be last month's reversal, not
  momentum. The stock's own drift `a` is what "stock-specific trend" means, so what is summed is the return less the
  market's and the sector's part. The volatility below the line is that of the errors.
- Higher is better.

**`screen_quality_mom_12_1`**

- `mom = c(k-21)/c(k-252) - 1`.
- `gpa`: gross profit of the newest fiscal year known on the decision day (a flow of 350 to 380 days) over total assets at
  that year's end, both as known that day. The year's end may be at most 550 days before the decision day. Assets must be
  above zero. A yearly figure is used because it has no season and is the published definition; interim filings are not
  spliced in.
- Financials (label XLF) are not ranked. A stock without `gpa` is not ranked, and is counted.
- Score = half the percentile rank of `mom` plus half the percentile rank of `gpa`, both among the stocks that have
  both that day. Ties share the average rank.
- **Compared with** `mom` alone, on exactly the same stocks and days.
- **Coverage** = ranked stocks / stocks that pass the filter, have `mom` and are not labelled financial, summed over all
  decision days.

## Primary metric

The screen's own (`config/screen.yaml`, unchanged): per decision day the Spearman correlation across stocks between the
score and the next 21 sessions' return minus SPY's, a stock entering the top 20% paying 20 bp; the mean over months, its
Newey-West t and one-sided p. A stock that stops trading inside the month counts at its terminal return (A1-D4).

- Candidate 1: the p-value of that mean.
- Candidate 2: the monthly **difference**, its correlation minus that of `mom` alone (each with its own entry charge). Its
  p-value for the batch is the larger of the difference's and the candidate's own, so it must beat momentum (A1) and
  must itself be above zero (the screen's test for every candidate).

Benchmark: SPY's return over the same 21 sessions. A rank correlation has no exposure; SPY total return at the rule's own
exposure, cost model v2 at 1x and 2x and 15:50 fills are the sleeve run's (below).

## Rejection rules (A1 section 8)

- The batch runs Benjamini-Hochberg at the first batch's level, 0.045, over its **two** p-values. In plain numbers: one alone
  survives at p of 0.0225 or less; both survive at 0.045 or less.
- **Candidate 1 is rejected** when it does not survive that level.
- **Candidate 2 is rejected** when its paired gain is not above zero at that level, **or its coverage is under 70%**.
- When coverage is under 70% the candidate's p-value is 1 and its correlations are **not computed**: a later
  registration with a fuller store then meets unseen numbers. It still counts as one of the two and as one trial.
- A rejected candidate is not run through the engine and not re-screened with other settings in this batch. Nothing else is
  a reason to keep one.

## Trials

Two (one row per candidate, `variant: screen`, n_trials 1 each), logged before the report is written. The comparison
`mom` alone is not a candidate: 12-1 momentum is on record. The batch costs the ledger 0.047 and leaves 0.0429.

## What was already seen (hindsight)

`mom_12_1_band` and `trend_momentum` on this same window: active return +1.77% (t 0.48) and -1.82% (t -0.54), their lookback
neighbours and their yearly tables. So the reader knows that momentum was weak and that 2020 to 2022 were hard for it.
No residual score, no gross-profit score and no rank correlation of any signal has been computed on this window. The
coverage counts above were seen.

## Power

91 months. *Assumed*, not measured here: a monthly rank correlation of a momentum score in large stocks has a standard
deviation of about 0.15 to 0.20, so the mean's standard error is about 0.016 to 0.021. To survive alone (t about 2.0) the
measured mean must be about 0.03 to 0.04. A true mean of 0.025, a good published value, passes about 20% to 35% of the time;
80% needs about 0.045 to 0.06. The paired difference has less noise, but its expected gain is smaller too. So a rejection
here does not show that the effect is absent, and a survivor is probably overstated.

## What follows if a candidate survives (written now, before the screen)

One full sleeve run per survivor, nothing changed in the score. Before it, the survivor gets its own file in
`docs/prereg/` (its text copied from here plus its screen numbers) and its line in `config/gate_v3.yaml`.

- **Names:** `residual_momentum_sleeve`, `quality_momentum_sleeve`. Role sleeve, kind selection, family
  `cross_sectional_momentum`, candidate pool: every stock that passes the filter that day (for quality: and could be
  ranked). No evidence-based tier. Primary hypothesis: false, so S4 counts the family's configurations.
- **Construction:** `mom_12_1_band`'s, with only the score replaced: decision for the first session of each month on data to
  the close before; enter the top 10%, best first, at most 20 names; sell what leaves the top 20%; size = equity x 0.1% /
  ATR(20), not resized; Balanced limits, 40% a sector; no new buys while SPY is not above its 200-day average. Long only.
- **Engine:** `engine.daily.run_daily` with `SimBroker`, $100,000, 2017-05-01 to 2024-12-31, point-in-time universe, cost
  model v2 at 0x, 1x, 2x and 3x, orders at the 15:50 price (`execution="at_1550"`, which needs the 15:50 minute store).
- **Five neighbours** each. Residual: `spy_only` (no sector for any stock), `reg126` (126-day regression, sum of
  t-126 .. t-21), `exit30` (sell below the top 30%), `names10`, `risk15` (0.15% ATR risk). Quality: `gp_third` (one third
  weight on gross profit), `gp_two_thirds`, `exit30`, `names10`, `risk15`.
- **Control:** 2,000 exposure-matched random portfolios, both versions (decision 33), seed 20261224.
- **Benchmark and metric:** SPY total return at the sleeve's own daily exposure; annualised active return.
- **Trials:** six per survivor (the rule and its five neighbours); cost runs count 0.
- **Rejected when** any of S1 (active return above zero), S2 (still above zero at 2x costs), S5 (point-in-time) or S6 (every
  neighbour above zero) fails. **Passed only when** S3 (random control, Holm across families) and S4 (deflated Sharpe at least
  0.90) hold too. Anything between is "not proven" and goes no further. Marks: `config/gate_v3.yaml`, none loosened.
- **Also reported, not judged:** a comparison with `mom_12_1_band` on the same fills, `evaluation/diagnostics.py`, a table
  by year. The hold-out stays closed unless every mark holds.
- A pass is a finding for the owner. It starts nothing by itself, on paper or otherwise.
