# Screen batch 2026_12_residual_quality

Window 2017-05-01 to 2024-12-31, 91 monthly decisions, level 0.0450 (Benjamini-Hochberg over 2). Code 6181ba5f. Rank IC: correlation of the score with the next 21 sessions' return over SPY, after the entry charge. No number here is a verdict on a rule.

| Candidate | Mean rank IC | t | p for the batch | Adjusted p | Coverage | Result |
|---|---|---|---|---|---|---|
| `screen_residual_mom_12_1` | 0.013 | 0.73 | 0.233 | 0.467 | - | rejected |
| `screen_quality_mom_12_1` | - | - | 1.000 | 1.000 | 43% | rejected |

## `screen_residual_mom_12_1`

Counts over all decisions: ranked 43847, spy_only 6905, ranked_a_day 481.83516483516485.

| Mean rank IC | 2017 | 2018 | 2019 | 2020 | 2021 | 2022 | 2023 | 2024 |
|---|---|---|---|---|---|---|---|---|
| score | 0.051 | 0.039 | -0.029 | 0.026 | -0.050 | 0.027 | -0.016 | 0.074 |

## `screen_quality_mom_12_1`

coverage 43% is under 70%: rejected, rank ICs not computed.
Counts over all decisions: ranked 16503, no_gross_profit 21762, financials_left_out 5582.

Ledger line to append (docs/research/tier_one_screen/budget.md):

| 2026-12-24 | 2026_12_residual_quality | batch | 0.090000 | 0.045000 | 0.047120 | 0 | 0.042880 |
