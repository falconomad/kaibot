# Pre-registration: trend_momentum_volcap

- **Rule:** `trend_momentum_volcap`
- **Status:** pre-registered
- **Date:** 2026-12-24
- **Author:** backend-quant
- **Issue:** engine audit December 2026, A1 section 8, candidate 2
- **Role:** sleeve
- **Kind:** selection
- **Family:** `cross_sectional_momentum` (one more rule in the family: its Bonferroni factor grows by one for every later verdict)
- **Candidate pool:** as `trend_momentum`: every index member of the day that passes its price and volume filter ($5, $50M 20-day dollar volume, point-in-time membership), before the trend and rank conditions
- **Tier:** full (decision 16)
- **Control:** the exposure-matched random control of gate v3 from the candidate pool, seed 2602. Not run with the first run (see "Pass marks"), so S3 is unknown there
- **design_saw_holdout:** true. The parent's design knew its result to November 2026, and the 15% target is the one
  `index_core` uses, set from 2017-2026 sums that include the hold-out
- **Primary hypothesis:** false

Committed before any code of this rule and before any run. Changed only by appending dated "## Amendment n" sections.

## Hypothesis

Momentum's crashes come after its volatility has risen. Holding `trend_momentum`'s book at full size only while its
own recent volatility is at or below 15% a year, and a smaller share of the same book above that, cuts the average
loss of the worst 5% of days by at least a tenth, without costing more than 1 point of active return a year. The rest
stays in cash. The rule can only hold less than its parent, never more, and picks no other stock.

Expected on the research window, net of costs, against the parent: expected shortfall 10% to 25% lower, maximum
drawdown 1 to 5 points shallower, active return between -1 and +1 point a year. **No claim is made that the rule earns
more than SPY.** The parent did not (active return -1.82% a year), and this change gives no reason to expect it.

## Who is on the other side of the trade

As for `trend_momentum` (docs/prereg/trend_momentum.md section 1). The cap adds no counterparty of its own: when it
cuts, we sell to whoever buys large, liquid stocks after a volatile spell. It costs return whenever the rebound comes
while volatility is still high. That is the price of a smaller tail.

## Published evidence

Quoted from memory, not re-read for this file:
- Barroso and Santa-Clara (2015), "Momentum has its moments": the risk of momentum is persistent, and scaling by its own
  realised volatility cut its crashes sharply.
- Daniel and Moskowitz (2016), "Momentum crashes": crashes follow market falls, when volatility is high.
- Moreira and Muir (2017), "Volatility-managed portfolios"; against it Cederburg, O'Doherty, Wang and Yan (2020): out of
  sample, volatility scaling does not raise returns reliably.
- All of it is about long-short portfolios that may borrow. This rule is long-only and may only reduce, so the
  part of the published gain that comes from raising exposure in calm times is **not** available here.

## Frozen settings

Notation: a decision is made after the close of session k for orders in session i = k + 1. E is this account's equity
marked at the close of k, p(s) the price of stock s at that close in the shares of session i.

| # | Setting | Value |
|---|---|---|
| 1 | Signal, universe, filters, entry, exit, decision days, sizing before the cap | `trend_momentum` as frozen in docs/prereg/trend_momentum.md with its amendments to 24 Dec 2026, code `strategies/momentum.TrendMomentum()` and `engine/daily.momentum_builder`, Balanced, 100% exposure cap. **Unchanged** |
| 2 | The parent's book U | the whole shares the parent's builder gives **on this account's equity**: U(s) for every held or bought stock, by the parent's own code (ranked fill, resize every second week outside 10%, 15% a name, 30 names, 40% a sector, 3% cash reserve) |
| 3 | Carrying U from one decision to the next | the parent's builder is given the book the parent would hold, not the cut one. U(s) is adjusted for splits, for the share of a purchase that did not fill, and by E / (E + D), where D is what the shares not held (U less held) gained in dollars since the last decision: this keeps U the parent's *weights* on this account's equity. While nothing has ever been cut, U is exactly what is held and the account is the parent's to the cent |
| 4 | Book return | r(t) = sum over s of w(s) x R(s, t), w(s) = U(s) p(s) / E, R the close-to-close return on split-adjusted closes without dividends (the parent's signal prices), t = k - n + 1 .. k. Cash earns 0. Today's weights are applied to the past |
| 5 | Missing return | the mean of the returns that session of the other stocks of the book; the share of filled cells is reported |
| 6 | Forecast | f = max(v20, v60), v(n) = the sample standard deviation (divisor n - 1) of the last n values of r, times the square root of 252 |
| 7 | Scale | c = min(1, 0.15 / f); c = 1 when f is 0 or fewer than 60 past sessions exist (counted) |
| 8 | Target | for every s: min(U(s), max(1, floor(c x U(s)))) shares. Sales the parent makes are made in full |
| 9 | How often | at every decision of the parent (weekly), exactly, without a buffer of its own. Between decisions nothing changes |
| 10 | Order of the orders | the parent's: sales, then reductions, then increases and purchases, best first |
| 11 | Orders, account, window | near-close DAY market orders at 15:50 ET of session i; one continuous $100,000 account through `engine.daily.run_daily` with `SimBroker`; data from 2016-01-04; judged 2017-05-01 to 2024-12-31; point-in-time store. The hold-out is not read |

## Neighbours (at most five)

One setting each:

- `cap12`: a 12% cap instead of 15%
- `cap18`: an 18% cap
- `long60`: the 60-day volatility alone

## Data and its known flaws

The daily store: raw bars, splits and point-in-time membership, dead companies included. Known flaws: a former
member has no sector label, so it is its own sector; a missing close is carried for at most 5 sessions; signal prices
leave out dividends, so an ex-dividend day looks like a small loss in the forecast. None of them looks ahead.

## Fill model

Judged at 1x **cost model v2** with each order filled at the **15:50 price** (`cost_model: v2`, `fill: at_1550`); the
same at 2x. A stock and session without a 15:50 minute fills at the closing print, counted. If the machine has no minute
history at all, every order fills at the closing print; the report then says `fill: close` and "not rejected" is
provisional until the run is repeated at 15:50. The parent always runs with the same fills, costs and data.

## Benchmark and primary metric

- Benchmark: SPY total return at the account's own exposure, session by session (gate v3's active return).
- Primary metric: the **paired** change of the one-day 5% expected shortfall against `trend_momentum`.
  ES(x) = minus the mean of the worst 5% of daily net returns (`evaluation/diagnostics.expected_shortfall`, level 0.95);
  change = ES(rule) / ES(parent) - 1.
- Interval: the gate's **stationary bootstrap** (Politis and Romano; `gate_v3.bootstrap_paths`), mean block 20 sessions,
  **2,000 draws, seed 16**, both series resampled with the same rows, 90% two-sided (5th and 95th percentiles).
- Second, printed beside it with the same draws: the change of maximum drawdown in points, and the change of active
  return.

## Pass marks

**Rejected when any one holds** (A1 section 8, row 2; judged at 1x):

1. the expected shortfall is not at least 10% lower (change above -10%);
2. the 90% interval of that change is not wholly below zero;
3. the active return is more than 1 point a year worse than the parent's.

Otherwise "not rejected", which means only: worth more work. It is not a pass and starts nothing.

Two things are printed and not judged, because a smaller book has a smaller tail for free:
- **the same cut without timing:** the parent's daily returns times one constant, the ratio of the two average exposures.
  The change of expected shortfall against that series, with its interval. If this is not below zero, the report
  must say "no better than simply holding less";
- the marks of config/gate_v3.yaml as a sleeve. S1, S2, S5 and S6 are computed. The random control (S3) is not in the
  first run: the question here is the size of the book, not the choice of stocks. So the gate's verdict can be at best
  "incomplete". To trade, the rule would have to pass gate v3 in full, with a control, like any other.

**Trials.** Four configurations count (n_trials 1): the rule and its three neighbours. The parent, the 2x costs and the
reference table count 0. No setting is chosen from the neighbours.

## Power

1,931 sessions, about 97 of them in the 5% tail. On synthetic returns with volatility clustering (40 paths, same length)
the standard error of the relative change is about 3 points (2 to 8), so a true cut of about 6% or more can be told
from zero, and a true cut of exactly 10% meets mark 1 only half the time. The tracking error against the parent was
about 3.4% a year there, so the yearly return difference has a standard error of about **1.2 points**: mark 3 catches a
large cost, not a small one, and **no gain in return below about 2 points a year could be shown at all.** The worst days
come in very few episodes (2018, 2020, 2022): the bootstrap cannot make them more.

## Seen before (hindsight)

Known to the author: the parent's research-window results (8.01% a year, maximum drawdown 20.2%, Sharpe 0.57, average
exposure 82%), its neighbours' (more risk per name gave less return and a deeper drawdown), and the general history of
2018 to 2024. So it is known that volatility rose before or during the parent's bad spells. Not known: any result of
this rule, or of any other volatility scaling of this book. The 15% was not tried against other values.

## Reference table: the same picks, sized plainly (zero trials)

Two more accounts, for orientation only. They hold the stocks and the total dollars of the parent's book (rows 2 and 3
above) at every decision, but divide the dollars differently:
- `equal`: the same dollars in every stock;
- `inverse_volatility`: in proportion to 1 / the 60-day volatility of each stock (row 5 for a missing return).

Then at most 15% of equity a stock and 40% a sector (a sector above it is cut in proportion), whole shares, at least
one; what a cap frees stays in cash. Re-divided at every weekly decision. They are not candidates: n_trials 0, no mark,
and no one may choose either from this table. To propose one needs its own pre-registration that counts it as seen.

## Amendment 1 (24 Dec 2026, backend-quant, before any run on real prices): after the independent check

An independent validator read the file and the code on made-up data. No run of this rule on real prices exists. The rule and its neighbours stay. One mark is added; none is loosened.

1. **A fourth rejection mark.** The validator showed on made-up returns that simply holding 85% of the parent, with no
   timing at all, meets marks 1 to 3. The comparison "the same cut without timing" is therefore **judged**: the rule is
   also rejected when the 90% interval of the change of expected shortfall against the parent held at the rule's own
   average exposure is not wholly below zero.
2. **S4's spread.** Runs that count 0 configurations (costs, fills, reference) no longer log an active-return Sharpe, so
   the spread S4 measures comes from counted configurations only. Near copies of one run would have made that spread
   smaller and S4 easier.

## Amendment 2 (24 Dec 2026, backend-quant, after the first run, before the repeat): one repeat on a corrected store

Written with the first run's result known (`docs/research/engine_audit/2026_12_strategy_tests/`).

1. **Why.** The store's split check had read a late volume correction of 22 December 2026 as a split dispute. Five keys
   (NFLX, AMT, XLU, AKAM@2026-11-05, BRK.B@2026-11-05) were therefore never bought in any year of the first run. The
   fault is in the data check, not in the rule. The corrected check is commit 19fad526; it changes `split_basis_days`
   of these five to 0 and removes the newest sessions from three older disputes, and nothing else in the store.
2. **What is repeated.** The same command, code, window (to 2024-12-31), costs, neighbours and marks, once.
3. **How it counts.** Every run is logged again in the same trial registry.
4. **It cannot rescue the rule.** The rule goes on only if it passes in **both** runs. A rejection or a failed gate in the
   first run stands, whatever the repeat shows. Both results are reported.
