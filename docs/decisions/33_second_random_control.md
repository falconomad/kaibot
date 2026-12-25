# Decision 33: the random test gets a second, stricter comparison (gate v3, mark S3)

- **Date:** 24 Dec 2026.
- **Status:** **proposed to the owner.** It takes effect when the owner agrees and the pull request is merged; until
  then the gate on `main` is unchanged.
- **Asked by:** the owner's engine audit, finding A1-D2.
- **Applies to:** mark S3 of `config/gate_v3.yaml` (is a rule better than chance?). Paper money only. No rule, limit,
  order or live setting changes.

## In plain words

To see whether a rule picks good stocks, we compare it with 2,000 random portfolios. Each one buys on the same days
and with the same amounts, but other stocks.

Our rules put more money into calm stocks and less into wild ones. The random portfolios copy those amounts, so a large
amount meant for a calm stock can land on a wild one. That makes them bumpier than the rule, and the rule looks better
than it is.

From now on every random portfolio is played twice:

1. with the rule's amounts, as before;
2. with amounts that fit its own stocks: more in the calm ones, less in the wild ones, the same total.

Both results are shown. **The lower one counts.**

## Why it can only make the test harder

- The first comparison is unchanged, and the lower of the two is judged. A rule can lose its pass, never win one.
- The bar itself does not move: same 1-in-10 level for the whole programme, same correction for the number of ideas.
- No old verdict becomes a pass. Runs made before 24 Dec 2026 have only the first comparison and are read as before
  (none of them passed). A run made on or after that day without the second comparison is "not known", which is not a
  pass. So is a run whose date is not known, and neither counts in the correction for the number of ideas.
- The settings file refuses a later start date or another way of judging.

## What the audit measured (made-up prices only)

A rule that picks at random and sizes by volatility should land at the 50th percentile. It landed at **64** with the
first comparison and at **47** with the second (standard error about 1.5). For real rules the size of the effect is not
known.

## Exactly

- `sleeve.s3_control.judged_control: lower_of_copied_weights_and_own_volatility`.
- `sleeve.s3_control.own_volatility_from: 2026-12-24`.
- The second comparison uses the same draws. On each session the orders of that session (buys and resizes) keep their
  total share of the account, split in proportion to price / ATR(20) of the names drawn, read at the close before the
  fill, none above the level's limit per stock. When sales have left the random account with more or less money at
  work than the rule, the session's orders close that gap by at most a quarter of their size. Code: `random_control.own_volatility_weights`,
  `multiday_core.own_volatility_slots`.
- The p-value of S3 is the larger of the two. The first replay must hold the same money as the rule
  within 2 points in every run, as today; the second within 2 points on average over the runs.
- Mark 3 of the older gate v2 and of the engine's report reads the same lower number.
- SPY-only rules are not concerned: they hold one name.

## Limits

- On a day with a single order there is nothing to share out: that order keeps about the rule's amount. The second
  comparison therefore corrects most of the flaw, not all of it.
- A run's random test takes about twice as long (roughly 6 more minutes for 2,000 portfolios).

## The gate file

The stored table `docs/research/results/gate_v3_rescore.*` is scored again under the new gate by the job below. The job
reads stored reports; it runs no rule and logs no trial.

previous config/gate_v3.yaml sha256: `10775f80c53ce7c9f5c2d358ce9f65486fd46986c833dc655dbe43b75399694e`

re-score job: `gate-v3-rescore-second-control-2026-12-24`

Later the same day `trend_momentum_ensemble` joined a rule family (decision 18's hash note); no mark changed, and the job
above scores under the file as it is now.

config/gate_v3.yaml sha256: `9f7c46c8c2a2606e0eb819d40adc96a807f25cc36a623c57679453af03148978`
