# Gate v3 re-score of the existing rule reports

Generated 2026-12-09T14:56:54+00:00 by `scripts/gate_v3_rescore.py` from 62 reports. No rule was re-run. Marks are those of decision 16 (`docs/decisions/16_gate_v3.md`), judged on 2017-05-01 to 2024-12-31; later sessions were dropped before any number was computed from the daily files. The exception is the control's p-value (S3, the Holm column and the families table): it is the earlier report's own figure over that report's whole window. Where that window ran into the hold-out the p-value is marked with a dagger (†): it has seen hold-out sessions and is not a research-window number.

**This is a re-score, not a verdict.** Every rule below was pre-registered before decision 16, so none can pass gate v3; `provisional` means every mark that could be scored holds. Gate v2's verdicts stand as they were given.

Idle cash: Treasury bills on both sides. Trial registry: 9,876 configurations in all, from 893 runs; 293 runs replaced by their re-run after a recorded defect count 0 (5,284 configurations; decision 21).

| Rule | Run | Exposure | Active return a year | 90% interval | t | At 2x costs | Control p | Holm-adjusted | Deflated Sharpe (N) | S1 | S2 | S3 | S4 | S5 | S6 | Gate v3 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ath_breakout | oneshots, point_in_time | 95% | -6.81% | -13.75% to -0.07% | -1.63 | -6.85% | _0.7681 (greyed)_ | _greyed_ | 0.000 (1,054) | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | fail |
| ath_breakout_k20 | oneshots, point_in_time | 95% | -6.09% | -12.08% to -0.39% | -1.61 | -6.12% | n/a | n/a | 0.000 (1,054) | FAIL | FAIL | ? | FAIL | FAIL | ? | fail |
| ath_breakout_k5 | oneshots, point_in_time | 83% | -3.55% | -9.85% to 2.99% | -0.84 | -3.59% | n/a | n/a | 0.000 (1,054) | FAIL | FAIL | ? | FAIL | FAIL | ? | fail |
| control | walkforward, today, costs v1 | 0% | -14.35% | -17.67% to -11.10% | -7.07 | n/a | n/a | n/a | 0.000 (7,597) | FAIL | ? | ? | FAIL | ? | FAIL | fail |
| high_vix | walkforward, today, costs v1 | 0% | -1.98% | -3.49% to -0.64% | -2.16 | n/a | n/a | n/a | 0.000 (7,597) | FAIL | ? | ? | FAIL | ? | FAIL | fail |
| mom_12_1_band | core, point_in_time, costs v1 | 75% | 1.77% | -3.82% to 7.53% | 0.48 | 1.72% | _0.1154 (greyed)_ | _greyed_ | 0.003 (761) | pass | pass | FAIL | FAIL | FAIL | FAIL | fail, hindsight (Amendments 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27 written after the first run) |
| mom_12_1_band | core, today | 78% | 4.69% | -1.23% to 10.66% | 1.16 | n/a | _0.1891† (greyed)_ | n/a | 0.020 (761) | pass | ? | ? | FAIL | ? | pass | fail, hindsight (Amendments 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27 written after the first run) |
| mom_12_1_band_nofilter | core, point_in_time, costs v1 | 80% | 1.83% | -4.10% to 7.79% | 0.46 | 1.78% | _0.0675 (greyed)_ | _greyed_ | 0.003 (761) | pass | pass | FAIL | FAIL | FAIL | FAIL | fail |
| mom_12_1_band_nofilter | core, today | 83% | 4.65% | -1.72% to 11.02% | 1.07 | n/a | _0.1095† (greyed)_ | n/a | 0.017 (761) | pass | ? | ? | FAIL | ? | pass | fail |
| mornings | walkforward, today, costs v1 | 0% | -7.13% | -9.64% to -4.55% | -4.38 | n/a | n/a | n/a | 0.000 (7,597) | FAIL | ? | ? | FAIL | ? | FAIL | fail |
| mornings_wide_stop | walkforward, today, costs v1 | 0% | -2.67% | -4.47% to -0.80% | -2.51 | n/a | n/a | n/a | 0.000 (7,597) | FAIL | ? | ? | FAIL | ? | FAIL | fail |
| news_continuation | oneshots, today | 0% | -1.60% | -3.77% to 0.49% | -1.28 | n/a | n/a | n/a | 0.002 (12) | FAIL | ? | ? | FAIL | ? | FAIL | fail |
| news_gap_week | oneshots, point_in_time | 11% | -0.86% | -3.10% to 1.37% | -0.58 | -1.08% | _0.6052 (greyed)_ | n/a | 0.013 (12) | FAIL | FAIL | ? | FAIL | FAIL | FAIL | fail |
| orb_stocks_in_play | oneshots, today | 0% | -17.75% | -18.87% to -16.68% | -31.46 | n/a | n/a | n/a | 0.000 (4) | FAIL | ? | ? | FAIL | ? | FAIL | fail |
| overnight_spy | multiday, today | 12% | -1.72% | -2.60% to -0.82% | -2.71 | n/a | n/a | n/a | 0.000 (346) | FAIL | ? | ? | FAIL | ? | ? | fail |
| post_earnings_week | oneshots, point_in_time | 42% | -1.37% | -5.85% to 2.96% | -0.51 | -2.32% | _0.5442 (greyed)_ | n/a | 0.030 (7) | FAIL | FAIL | ? | FAIL | FAIL | FAIL | fail |
| pullback_uptrend | oneshots, point_in_time | 54% | -0.42% | -5.72% to 4.75% | -0.14 | -1.86% | _0.1704 (greyed)_ | _greyed_ | 0.024 (18) | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | fail |
| rel_strength | multiday, today | 17% | 1.95% | -0.51% to 4.59% | 1.25 | n/a | n/a | n/a | 0.029 (761) | pass | ? | ? | FAIL | ? | ? | fail |
| spy_noise_band | spy, point_in_time, 0.5 bp | 14% | 1.81% | -0.55% to 4.11% | 1.31 | n/a | _0.0020† (greyed)_ | n/a | 0.278 (15) | pass | ? | ? | FAIL | FAIL | pass | fail, hindsight (Amendment 1 written after the first run) |
| spy_noise_band | spy, point_in_time, 1 bp | 14% | 0.64% | -1.75% to 2.97% | 0.46 | n/a | n/a | n/a | 0.088 (15) | pass | ? | ? | FAIL | FAIL | pass | fail, hindsight (Amendment 1 written after the first run) |
| spy_noise_band | spy, point_in_time, 2 bp | 14% | -1.70% | -4.04% to 0.68% | -1.20 | n/a | n/a | n/a | 0.002 (15) | FAIL | ? | ? | FAIL | FAIL | pass | fail, hindsight (Amendment 1 written after the first run) |
| spy_noise_band | spy, point_in_time, model v1 | 14% | -1.03% | -3.39% to 1.33% | -0.73 | n/a | n/a | n/a | 0.007 (15) | FAIL | ? | ? | FAIL | FAIL | pass | fail, hindsight (Amendment 1 written after the first run) |
| spy_noise_band | spy_cost_rerun, point_in_time, costs v2_index, v2idx | 2% | 0.26% | -0.02% to 0.53% | 1.57 | 0.16% | n/a | n/a | 0.380 (15) | pass | pass | ? | FAIL | FAIL | ? | fail, hindsight (Amendment 1 written after the first run) |
| spy_noise_band_carry | spy, point_in_time, 0.5 bp | 21% | 2.25% | -0.75% to 5.40% | 1.27 | n/a | _0.0080† (greyed)_ | n/a | 0.251 (15) | pass | ? | ? | FAIL | FAIL | ? | fail |
| spy_noise_band_carry | spy, point_in_time, 1 bp | 21% | 1.08% | -1.95% to 4.17% | 0.61 | n/a | n/a | n/a | 0.107 (15) | pass | ? | ? | FAIL | FAIL | ? | fail |
| spy_noise_band_carry | spy, point_in_time, 2 bp | 21% | -1.25% | -4.29% to 1.84% | -0.70 | n/a | n/a | n/a | 0.009 (15) | FAIL | ? | ? | FAIL | FAIL | ? | fail |
| spy_noise_band_carry | spy, point_in_time, model v1 | 21% | -0.59% | -3.66% to 2.51% | -0.33 | n/a | n/a | n/a | 0.020 (15) | FAIL | ? | ? | FAIL | FAIL | ? | fail |
| spy_trend_filter | spy_trend, point_in_time, costs v2 | 82% | -3.60% | -9.08% to 2.07% | -0.99 | -3.64% | _0.8842† (greyed)_ | _greyed_ | 0.014 (6) | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | fail |
| spy_trend_filter | spy_trend, point_in_time, costs v1 | 82% | -3.59% | -9.08% to 2.07% | -0.99 | -3.63% | _0.8842† (greyed)_ | _greyed_ | 0.014 (6) | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | fail |
| trend_highs | multiday, today | 29% | -3.07% | -5.43% to -0.85% | -1.96 | n/a | n/a | n/a | 0.000 (1,054) | FAIL | ? | ? | FAIL | ? | ? | fail |
| trend_momentum | engine_core, point_in_time **superseded by #812** | 82% | -1.14% | -6.26% to 4.57% | -0.32 | -1.33% | _0.0725 (greyed)_ | _greyed_ | 0.000 (761) | FAIL | FAIL | FAIL | FAIL | FAIL | ? | fail, hindsight (Amendments 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31 written after the first run) |
| trend_momentum | engine_core, point_in_time, costs v1 | 82% | -1.66% | -6.77% to 3.65% | -0.49 | -1.86% | _0.2184 (greyed)_ | _greyed_ | 0.000 (761) | FAIL | FAIL | FAIL | FAIL | FAIL | ? | fail, hindsight (Amendments 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31 written after the first run) |
| trend_momentum | core, point_in_time, costs v1 | 82% | -1.70% | -6.80% to 3.63% | -0.50 | -1.90% | _0.2154 (greyed)_ | _greyed_ | 0.000 (761) | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | fail, hindsight (Amendments 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31 written after the first run) |
| trend_momentum | core, today | 84% | 1.74% | -3.57% to 7.57% | 0.49 | n/a | _0.2736† (greyed)_ | n/a | 0.004 (761) | pass | ? | ? | FAIL | ? | FAIL | fail, hindsight (Amendments 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31 written after the first run) |
| trend_momentum | near_close_1550, point_in_time, costs v2, fill at_1550 | 79% | -1.70% | -6.65% to 3.45% | -0.51 | -2.07% | n/a | n/a | 0.000 (761) | FAIL | FAIL | ? | FAIL | FAIL | ? | fail, hindsight (Amendments 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31 written after the first run) |
| trend_momentum | near_close_1550, point_in_time, costs v2, fill near_close | 82% | -1.82% | -6.97% to 3.53% | -0.54 | -2.20% | n/a | n/a | 0.000 (761) | FAIL | FAIL | ? | FAIL | FAIL | ? | fail, hindsight (Amendments 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31 written after the first run) |
| trend_momentum_gbm | engine_core, point_in_time, costs v1 | 82% | -1.51% | -5.93% to 3.13% | -0.51 | -1.74% | _0.3913 (greyed)_ | _greyed_ | 0.000 (761) | FAIL | FAIL | FAIL | FAIL | FAIL | FAIL | fail |
| weekly_fall_rebound | oneshots, point_in_time | 24% | 4.00% | -5.94% to 14.70% | 0.59 | 3.16% | _0.2554 (greyed)_ | _greyed_ | 0.112 (18) | pass | pass | FAIL | FAIL | FAIL | FAIL | fail |
| weekly_fall_rebound_20 | oneshots, point_in_time | 59% | 4.93% | -6.46% to 15.03% | 0.72 | 4.44% | _0.2714 (greyed)_ | _greyed_ | 0.124 (18) | pass | pass | FAIL | FAIL | FAIL | ? | fail |
| wide_stop | walkforward, today, costs v1 | 0% | -4.57% | -6.86% to -2.20% | -3.59 | n/a | n/a | n/a | 0.000 (7,597) | FAIL | ? | ? | FAIL | ? | FAIL | fail |
| winners_run | multiday, today | 11% | -14.57% | -18.23% to -11.06% | -6.89 | n/a | n/a | n/a | 0.000 (7,597) | FAIL | ? | ? | FAIL | ? | ? | fail |

## Why a mark is unknown or failed

- **ath_breakout** (oneshots, point_in_time): S1: the active return is not above zero; S2: the active return is not above zero at 2x costs; S3: family p 1.0000 is above 0.0167 (Holm, 12 families, level 0.1); S4: deflated Sharpe 0.000 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: trail8: active return -6.70% a year; trail12: active return -5.57% a year; atr14: active return -6.12% a year; price5: active return -6.81% a year; control p greyed out, not in Holm: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'not stated', Holm needs 'v2', benchmark is 'spy_not_stated', Holm needs 'spy_total_return', fill is 'not stated', Holm needs 'at_1550'.
- **ath_breakout_k20** (oneshots, point_in_time): S1: the active return is not above zero; S2: the active return is not above zero at 2x costs; S3: no matched random control was supplied; S4: deflated Sharpe 0.000 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: trail8: no result supplied; trail12: no result supplied; atr14: no result supplied; price5: no result supplied.
- **ath_breakout_k5** (oneshots, point_in_time): S1: the active return is not above zero; S2: the active return is not above zero at 2x costs; S3: no matched random control was supplied; S4: deflated Sharpe 0.000 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: trail8: no result supplied; trail12: no result supplied; atr14: no result supplied; price5: no result supplied.
- **control** (walkforward, today, costs v1): S1: the active return is not above zero; S2: no daily cost series was supplied; S3: no matched random control was supplied; S4: deflated Sharpe 0.000 is below 0.9; S5: no run on the point-in-time universe was supplied; S6: the pre-registration declares no neighbour: no plateau check.
- **high_vix** (walkforward, today, costs v1): S1: the active return is not above zero; S2: no daily cost series was supplied; S3: no matched random control was supplied; S4: deflated Sharpe 0.000 is below 0.9; S5: no run on the point-in-time universe was supplied; S6: the pre-registration declares no neighbour: no plateau check.
- **mom_12_1_band** (core, point_in_time, costs v1): S3: family p 0.8081 is above 0.0083 (Holm, 12 families, level 0.1); S4: deflated Sharpe 0.003 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: only6: active return -3.39% a year; control p greyed out, not in Holm: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'v1', Holm needs 'v2', fill is 'not stated', Holm needs 'at_1550'.
- **mom_12_1_band** (core, today): S2: no daily cost series was supplied; S3: 200 runs, 2000 needed; S4: deflated Sharpe 0.020 is below 0.9; S5: no run on the point-in-time universe was supplied; control p greyed out, not in Holm: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'not stated', Holm needs 'v2', data_repairs is False, Holm needs True, fill is 'not stated', Holm needs 'at_1550', 200 control runs, 2000 needed, the control did not fill every slot, so it is not matched, its window ran 464 sessions into the hold-out.
- **mom_12_1_band_nofilter** (core, point_in_time, costs v1): S3: family p 0.4723 is above 0.0083 (Holm, 12 families, level 0.1); S4: deflated Sharpe 0.003 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: only6: active return -2.71% a year; control p greyed out, not in Holm: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'v1', Holm needs 'v2', fill is 'not stated', Holm needs 'at_1550'.
- **mom_12_1_band_nofilter** (core, today): S2: no daily cost series was supplied; S3: 200 runs, 2000 needed; S4: deflated Sharpe 0.017 is below 0.9; S5: no run on the point-in-time universe was supplied; control p greyed out, not in Holm: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'not stated', Holm needs 'v2', data_repairs is False, Holm needs True, fill is 'not stated', Holm needs 'at_1550', 200 control runs, 2000 needed, the control did not fill every slot, so it is not matched, its window ran 464 sessions into the hold-out.
- **mornings** (walkforward, today, costs v1): S1: the active return is not above zero; S2: no daily cost series was supplied; S3: no matched random control was supplied; S4: deflated Sharpe 0.000 is below 0.9; S5: no run on the point-in-time universe was supplied; S6: the pre-registration declares no neighbour: no plateau check.
- **mornings_wide_stop** (walkforward, today, costs v1): S1: the active return is not above zero; S2: no daily cost series was supplied; S3: no matched random control was supplied; S4: deflated Sharpe 0.000 is below 0.9; S5: no run on the point-in-time universe was supplied; S6: the pre-registration declares no neighbour: no plateau check.
- **news_continuation** (oneshots, today): S1: the active return is not above zero; S2: no daily cost series was supplied; S3: no matched random control was supplied; S4: deflated Sharpe 0.002 is below 0.9; S5: no run on the point-in-time universe was supplied; S6: move15: active return -0.92% a year; relvol2: active return -5.42% a year; relvol5: active return -0.18% a year; stop1: active return -1.22% a year; stop2: active return -1.70% a year.
- **news_gap_week** (oneshots, point_in_time): S1: the active return is not above zero; S2: the active return is not above zero at 2x costs; S3: the control drew from universe, not from the rule's own candidate pool; S4: deflated Sharpe 0.013 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: move2: active return -0.18% a year; relvol2: active return -4.86% a year; info8k: active return -2.14% a year; control p greyed out, not in Holm: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'not stated', Holm needs 'v2', benchmark is 'spy_not_stated', Holm needs 'spy_total_return', fill is 'not stated', Holm needs 'at_1550', the control drew from universe, not the rule's own candidate pool.
- **orb_stocks_in_play** (oneshots, today): S1: the active return is not above zero; S2: no daily cost series was supplied; S3: no matched random control was supplied; S4: deflated Sharpe 0.000 is below 0.9; S5: no run on the point-in-time universe was supplied; S6: top10: active return -19.68% a year; top40: active return -14.83% a year; stop20: active return -14.84% a year.
- **overnight_spy** (multiday, today): S1: the active return is not above zero; S2: no daily cost series was supplied; S3: no matched random control was supplied; S4: deflated Sharpe 0.000 is below 0.9; S5: no run on the point-in-time universe was supplied; S6: overnight_spy_vix_max0: no result supplied; overnight_spy_vix_max25: no result supplied.
- **post_earnings_week** (oneshots, point_in_time): S1: the active return is not above zero; S2: the active return is not above zero at 2x costs; S3: the control drew from universe, not from the rule's own candidate pool; S4: deflated Sharpe 0.030 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: day2: active return -2.46% a year; hold10: active return -2.14% a year; top10pct: active return -1.04% a year; control p greyed out, not in Holm: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'not stated', Holm needs 'v2', benchmark is 'spy_not_stated', Holm needs 'spy_total_return', fill is 'not stated', Holm needs 'at_1550', the control drew from universe, not the rule's own candidate pool.
- **pullback_uptrend** (oneshots, point_in_time): S1: the active return is not above zero; S2: the active return is not above zero at 2x costs; S3: family p 0.3408 is above 0.0083 (Holm, 12 families, level 0.1); S4: deflated Sharpe 0.024 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: rsi15: active return -0.75% a year; no_sma5: active return -0.42% a year; sma150: active return -1.55% a year; control p greyed out, not in Holm: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'not stated', Holm needs 'v2', benchmark is 'spy_not_stated', Holm needs 'spy_total_return', fill is 'not stated', Holm needs 'at_1550'.
- **rel_strength** (multiday, today): S2: no daily cost series was supplied; S3: no matched random control was supplied; S4: deflated Sharpe 0.029 is below 0.9; S5: no run on the point-in-time universe was supplied; S6: rel_strength_months3_top_n5: no result supplied; rel_strength_months3_top_n10: no result supplied; rel_strength_months6_top_n10: no result supplied; rel_strength_months9_top_n5: no result supplied; rel_strength_months9_top_n10: no result supplied.
- **spy_noise_band** (spy, point_in_time, 0.5 bp): S2: no daily cost series was supplied; S3: 500 runs, 2000 needed; S4: deflated Sharpe 0.278 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; control p greyed out, not in Holm: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'not stated', Holm needs 'v2', 500 control runs, 2000 needed, its window ran 464 sessions into the hold-out.
- **spy_noise_band** (spy, point_in_time, 1 bp): S2: no daily cost series was supplied; S3: no matched random control was supplied; S4: deflated Sharpe 0.088 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe.
- **spy_noise_band** (spy, point_in_time, 2 bp): S1: the active return is not above zero; S2: no daily cost series was supplied; S3: no matched random control was supplied; S4: deflated Sharpe 0.002 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe.
- **spy_noise_band** (spy, point_in_time, model v1): S1: the active return is not above zero; S2: no daily cost series was supplied; S3: no matched random control was supplied; S4: deflated Sharpe 0.007 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe.
- **spy_noise_band** (spy_cost_rerun, point_in_time, costs v2_index, v2idx): S3: no matched random control was supplied; S4: deflated Sharpe 0.380 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: lb10: no result supplied; lb20: no result supplied; lb30: no result supplied; check15: no result supplied; exit1555: no result supplied.
- **spy_noise_band_carry** (spy, point_in_time, 0.5 bp): S2: no daily cost series was supplied; S3: 500 runs, 2000 needed; S4: deflated Sharpe 0.251 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: no pre-registration and no neighbour was supplied; control p greyed out, not in Holm: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'not stated', Holm needs 'v2', 500 control runs, 2000 needed, its window ran 464 sessions into the hold-out.
- **spy_noise_band_carry** (spy, point_in_time, 1 bp): S2: no daily cost series was supplied; S3: no matched random control was supplied; S4: deflated Sharpe 0.107 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: no pre-registration and no neighbour was supplied.
- **spy_noise_band_carry** (spy, point_in_time, 2 bp): S1: the active return is not above zero; S2: no daily cost series was supplied; S3: no matched random control was supplied; S4: deflated Sharpe 0.009 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: no pre-registration and no neighbour was supplied.
- **spy_noise_band_carry** (spy, point_in_time, model v1): S1: the active return is not above zero; S2: no daily cost series was supplied; S3: no matched random control was supplied; S4: deflated Sharpe 0.020 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: no pre-registration and no neighbour was supplied.
- **spy_trend_filter** (spy_trend, point_in_time, costs v2): S1: the active return is not above zero; S2: the active return is not above zero at 2x costs; S3: family p 0.8842 is above 0.0083 (Holm, 12 families, level 0.1); S4: deflated Sharpe 0.014 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: sma150d: active return -0.73% a year; sma200d: active return -2.13% a year; sma250d: active return -2.09% a year; weekly: active return -1.61% a year; control p greyed out, not in Holm: engine is 'research_harness', Holm needs 'simbroker', benchmark is 'spy_not_stated', Holm needs 'spy_total_return', its window ran 464 sessions into the hold-out.
- **spy_trend_filter** (spy_trend, point_in_time, costs v1): S1: the active return is not above zero; S2: the active return is not above zero at 2x costs; S3: family p 0.8842 is above 0.0083 (Holm, 12 families, level 0.1); S4: deflated Sharpe 0.014 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: sma150d: active return -0.73% a year; sma200d: active return -2.13% a year; sma250d: active return -2.09% a year; weekly: active return -1.61% a year; control p greyed out, not in Holm: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'v1', Holm needs 'v2', benchmark is 'spy_not_stated', Holm needs 'spy_total_return', its window ran 464 sessions into the hold-out.
- **trend_highs** (multiday, today): S1: the active return is not above zero; S2: no daily cost series was supplied; S3: no matched random control was supplied; S4: deflated Sharpe 0.000 is below 0.9; S5: no run on the point-in-time universe was supplied; S6: trend_highs_high_n20_trail_atr2: no result supplied; trend_highs_high_n20_trail_atr3: no result supplied; trend_highs_high_n20_trail_atr4: no result supplied; trend_highs_high_n55_trail_atr2: no result supplied; trend_highs_high_n55_trail_atr4: no result supplied; trend_highs_high_n100_trail_atr2: no result supplied; trend_highs_high_n100_trail_atr3: no result supplied; trend_highs_high_n100_trail_atr4: no result supplied.
- **trend_momentum** (engine_core, point_in_time): S1: the active return is not above zero; S2: the active return is not above zero at 2x costs; S3: family p 0.5072 is above 0.0083 (Holm, 12 families, level 0.1); S4: deflated Sharpe 0.000 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: reg60: no result supplied; reg125: no result supplied; exit30: no result supplied; nofilter: no result supplied; risk15: no result supplied; control p greyed out, not in Holm: cost_model is 'not stated', Holm needs 'v2', fill is 'not stated', Holm needs 'at_1550'.
- **trend_momentum** (engine_core, point_in_time, costs v1): S1: the active return is not above zero; S2: the active return is not above zero at 2x costs; S3: family p 1.0000 is above 0.0083 (Holm, 12 families, level 0.1); S4: deflated Sharpe 0.000 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: reg60: no result supplied; reg125: no result supplied; exit30: no result supplied; nofilter: no result supplied; risk15: no result supplied; control p greyed out, not in Holm: cost_model is 'v1', Holm needs 'v2', fill is 'not stated', Holm needs 'at_1550'.
- **trend_momentum** (core, point_in_time, costs v1): S1: the active return is not above zero; S2: the active return is not above zero at 2x costs; S3: family p 1.0000 is above 0.0083 (Holm, 12 families, level 0.1); S4: deflated Sharpe 0.000 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: reg60: active return -5.19% a year; reg125: active return -3.12% a year; exit30: active return -1.98% a year; nofilter: active return -3.53% a year; risk15: active return -2.15% a year; control p greyed out, not in Holm: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'v1', Holm needs 'v2', fill is 'not stated', Holm needs 'at_1550'.
- **trend_momentum** (core, today): S2: no daily cost series was supplied; S3: 200 runs, 2000 needed; S4: deflated Sharpe 0.004 is below 0.9; S5: no run on the point-in-time universe was supplied; S6: reg60: active return -2.34% a year; control p greyed out, not in Holm: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'not stated', Holm needs 'v2', data_repairs is False, Holm needs True, fill is 'not stated', Holm needs 'at_1550', 200 control runs, 2000 needed, the control did not fill every slot, so it is not matched, its window ran 464 sessions into the hold-out.
- **trend_momentum** (near_close_1550, point_in_time, costs v2, fill at_1550): S1: the active return is not above zero; S2: the active return is not above zero at 2x costs; S3: no matched random control was supplied; S4: deflated Sharpe 0.000 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: reg60: no result supplied; reg125: no result supplied; exit30: no result supplied; nofilter: no result supplied; risk15: no result supplied.
- **trend_momentum** (near_close_1550, point_in_time, costs v2, fill near_close): S1: the active return is not above zero; S2: the active return is not above zero at 2x costs; S3: no matched random control was supplied; S4: deflated Sharpe 0.000 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: reg60: no result supplied; reg125: no result supplied; exit30: no result supplied; nofilter: no result supplied; risk15: no result supplied.
- **trend_momentum_gbm** (engine_core, point_in_time, costs v1): S1: the active return is not above zero; S2: the active return is not above zero at 2x costs; S3: family p 1.0000 is above 0.0083 (Holm, 12 families, level 0.1); S4: deflated Sharpe 0.000 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: depth2: active return -1.03% a year; lr10: active return -1.25% a year; noscore: active return -2.07% a year; refit6m: active return -1.89% a year; ridge: active return -1.83% a year; control p greyed out, not in Holm: cost_model is 'v1', Holm needs 'v2', fill is 'not stated', Holm needs 'at_1550'.
- **weekly_fall_rebound** (oneshots, point_in_time): S3: family p 0.5107 is above 0.0083 (Holm, 12 families, level 0.1); S4: deflated Sharpe 0.112 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: market_filter: active return -1.35% a year; control p greyed out, not in Holm: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'not stated', Holm needs 'v2', benchmark is 'spy_not_stated', Holm needs 'spy_total_return', fill is 'not stated', Holm needs 'at_1550'.
- **weekly_fall_rebound_20** (oneshots, point_in_time): S3: family p 0.5427 is above 0.0083 (Holm, 12 families, level 0.1); S4: deflated Sharpe 0.124 is below 0.9; S5: S1 to S4 do not all hold on the point-in-time universe; S6: fall10: no result supplied; fall20: no result supplied; slots5: no result supplied; market_filter: no result supplied; control p greyed out, not in Holm: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'not stated', Holm needs 'v2', benchmark is 'spy_not_stated', Holm needs 'spy_total_return', fill is 'not stated', Holm needs 'at_1550'.
- **wide_stop** (walkforward, today, costs v1): S1: the active return is not above zero; S2: no daily cost series was supplied; S3: no matched random control was supplied; S4: deflated Sharpe 0.000 is below 0.9; S5: no run on the point-in-time universe was supplied; S6: the pre-registration declares no neighbour: no plateau check.
- **winners_run** (multiday, today): S1: the active return is not above zero; S2: no daily cost series was supplied; S3: no matched random control was supplied; S4: deflated Sharpe 0.000 is below 0.9; S5: no run on the point-in-time universe was supplied; S6: winners_run_hold3: no result supplied; winners_run_hold10: no result supplied.

## Rule families and the correction

Holm's step-down at a family-wise level of 0.1 over 12 families. A family's p-value is the smallest control p-value of its rules times the number of rules it lists; a family without a usable control counts as 1.

Gate v3.1 (decision 18 section 8): only a p-value from a run that meets `final_requires` (the engine with SimBroker, cost model v2, data repairs, SPY total return), with enough control runs, a matched control (at most 0.5% of slots unfilled) and no hold-out session enters Holm. Every other p-value is shown greyed out, in italics with the reason, and counts as 1.

| Family | Rules | Family p (in Holm) | Holm-adjusted | Clears the level | Greyed out (not in Holm) |
|---|---|---|---|---|---|
| intraday_dip_reversal | dip_reversal, winners_run | n/a | n/a | no | - |
| cross_sectional_momentum | trend_momentum, trend_momentum_gbm, mom_12_1_band, trend_momentum_band, mom_12_1_band_nofilter, rel_strength, trend_momentum_sleeve | n/a | n/a | no | _trend_momentum p 0.0725: cost_model is 'not stated', Holm needs 'v2', fill is 'not stated', Holm needs 'at_1550'_; _trend_momentum_gbm p 0.3913: cost_model is 'v1', Holm needs 'v2', fill is 'not stated', Holm needs 'at_1550'_; _mom_12_1_band p 0.1154: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'v1', Holm needs 'v2', fill is 'not stated', Holm needs 'at_1550'_; _mom_12_1_band_nofilter p 0.0675: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'v1', Holm needs 'v2', fill is 'not stated', Holm needs 'at_1550'_ |
| new_highs_breakout | trend_highs, ath_breakout | n/a | n/a | no | _ath_breakout p 0.7681: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'not stated', Holm needs 'v2', benchmark is 'spy_not_stated', Holm needs 'spy_total_return', fill is 'not stated', Holm needs 'at_1550'_ |
| spy_intraday_momentum | spy_noise_band, spy_noise_band_carry, spy_late_momentum | n/a | n/a | no | _spy_noise_band p 0.0020: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'not stated', Holm needs 'v2', 500 control runs, 2000 needed, its window ran 464 sessions into the hold-out_; _spy_noise_band_carry p 0.0080: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'not stated', Holm needs 'v2', 500 control runs, 2000 needed, its window ran 464 sessions into the hold-out_ |
| overnight_premium | overnight_spy | n/a | n/a | no | - |
| index_trend_timing | spy_trend_filter | n/a | n/a | no | _spy_trend_filter p 0.8842: engine is 'research_harness', Holm needs 'simbroker', benchmark is 'spy_not_stated', Holm needs 'spy_total_return', its window ran 464 sessions into the hold-out_ |
| opening_range_breakout | orb_stocks_in_play | n/a | n/a | no | - |
| news_drift | news_continuation, news_gap_week, preopen_negative_news_veto | n/a | n/a | no | _news_gap_week p 0.6052: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'not stated', Holm needs 'v2', benchmark is 'spy_not_stated', Holm needs 'spy_total_return', fill is 'not stated', Holm needs 'at_1550', the control drew from universe, not the rule's own candidate pool_ |
| earnings_drift | post_earnings_week, earnings_surprise_drift | n/a | n/a | no | _post_earnings_week p 0.5442: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'not stated', Holm needs 'v2', benchmark is 'spy_not_stated', Holm needs 'spy_total_return', fill is 'not stated', Holm needs 'at_1550', the control drew from universe, not the rule's own candidate pool_ |
| short_term_reversal | pullback_uptrend, weekly_fall_rebound | n/a | n/a | no | _pullback_uptrend p 0.1704: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'not stated', Holm needs 'v2', benchmark is 'spy_not_stated', Holm needs 'spy_total_return', fill is 'not stated', Holm needs 'at_1550'_; _weekly_fall_rebound p 0.2714: engine is 'research_harness', Holm needs 'simbroker', cost_model is 'not stated', Holm needs 'v2', benchmark is 'spy_not_stated', Holm needs 'spy_total_return', fill is 'not stated', Holm needs 'at_1550'_ |
| filing_flags | filing_flags_study | n/a | n/a | no | - |
| market_event_alarm | market_alarm_study | n/a | n/a | no | - |

## Books (the book test, decision 16 section 5)

B2 is the owner's goal metric (decision 24, 8 Dec 2026): the book beats SPY outright, its total return over the judged sessions above SPY's; drawdown is printed, not judged. Gate v3.1 (decision 18): B2 also needs the chance test: the book's Sharpe over SPY's, deflated by N, the configurations logged for the book's idea. `hindsight` in the verdict: an amendment of the pre-registration was committed after the first logged run.

Each book is re-scored from its own daily files (nothing re-run), judged at Hunter on the research window, with idle cash at 0% (the T-bill view is in the JSON). A report that records no index cap ran at the config's 27% (#600). `At run` is the verdict the run itself gave. A book's sleeve test is the one its script ran (`gate_v3_sleeve`); its rows are not in the sleeve table or in the family correction above.

| Book | Index cap at Hunter | Universe | CAGR | SPY CAGR | Max drawdown | SPY max drawdown | N (book idea) | B2 chance (deflated) | B1 | B2 | B3 | B4 | B5 | B6 | B7 | Book over control (median, range) | Sleeve test | Gate v3 | At run |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| index_core | 27% | pit | 3.38% | 14.39% | 5.13% | 33.78% | 18 (index_core) | 0.266 | pass | FAIL | FAIL | FAIL | pass | pass | pass | n/a | none | fail, hindsight (Amendments 4, 5, 6, 7 written after the first run) | fail |
| index_core | 80% | pit | 10.09% | 14.39% | 15.33% | 33.78% | 18 (index_core) | 0.258 | pass | FAIL | FAIL | FAIL | pass | pass | pass | n/a | none | fail, hindsight (Amendments 4, 5, 6, 7 written after the first run) | fail |
| index_core | 97% | pit | 12.20% | 14.39% | 18.32% | 33.78% | 18 (index_core) | 0.256 | pass | FAIL | FAIL | FAIL | pass | pass | pass | n/a | none | fail, hindsight (Amendments 4, 5, 6, 7 written after the first run) | fail |
| index_core_trend_momentum | 27% | pit | 4.17% | 14.39% | 6.93% | 33.78% | 18 (index_core_trend_momentum) | 0.079 | pass | FAIL | FAIL | FAIL | pass | FAIL | FAIL | -0.59 pts (-0.65 to -0.54, 5 offsets); 90% interval -1.32 to 0.11 | trend_momentum_sleeve: fail | fail, hindsight (Amendments 3, 4, 5, 6, 7 written after the first run) | fail |
| index_core_trend_momentum | 80% | pit | 10.95% | 14.39% | 16.19% | 33.78% | 18 (index_core_trend_momentum) | 0.196 | pass | FAIL | FAIL | FAIL | pass | FAIL | FAIL | -0.67 pts (-0.72 to -0.48, 5 offsets); 90% interval -1.46 to 0.06 | trend_momentum_sleeve: fail | fail, hindsight (Amendments 3, 4, 5, 6, 7 written after the first run) | fail |
| index_core_trend_momentum | 97% | pit | 12.01% | 14.39% | 18.80% | 33.78% | 18 (index_core_trend_momentum) | 0.177 | pass | FAIL | FAIL | FAIL | pass | FAIL | FAIL | -0.50 pts (-0.52 to -0.38, 5 offsets); 90% interval -1.15 to 0.42 | trend_momentum_sleeve: fail | fail, hindsight (Amendments 3, 4, 5, 6, 7 written after the first run) | fail |

Why a book mark is unknown or failed:

- **index_core** (index cap 27%, `index_core_aggressive_pit_20261124T205432.json`): B2: the book's total return 29.05% is not above SPY's 180.16% over the same sessions (-151.11 points); deflated Sharpe over SPY's 0.266 is below 0.9 (N = 18 configurations); B3: the book's total return 28.96% is not above SPY's 180.16% over the same sessions (-151.20 points); deflated Sharpe over SPY's 0.259 is below 0.9 (N = 18 configurations); B4: B1 to B3 do not all hold on the point-in-time universe; provisional: fill is 'not stated', a pass needs 'at_1550'.
- **index_core** (index cap 80%, `index_core_aggressive_pit_cap80_20261125T180328.json`): B2: the book's total return 108.88% is not above SPY's 180.16% over the same sessions (-71.28 points); deflated Sharpe over SPY's 0.258 is below 0.9 (N = 18 configurations); B3: the book's total return 108.48% is not above SPY's 180.16% over the same sessions (-71.68 points); deflated Sharpe over SPY's 0.252 is below 0.9 (N = 18 configurations); B4: B1 to B3 do not all hold on the point-in-time universe; provisional: fill is 'not stated', a pass needs 'at_1550'.
- **index_core** (index cap 97%, `index_core_aggressive_pit_cap97_20261127T101525.json`): B2: the book's total return 141.53% is not above SPY's 180.16% over the same sessions (-38.64 points); deflated Sharpe over SPY's 0.256 is below 0.9 (N = 18 configurations); B3: the book's total return 140.96% is not above SPY's 180.16% over the same sessions (-39.20 points); deflated Sharpe over SPY's 0.249 is below 0.9 (N = 18 configurations); B4: B1 to B3 do not all hold on the point-in-time universe; provisional: fill is 'not stated', a pass needs 'at_1550'.
- **index_core_trend_momentum** (index cap 27%, `index_core_trend_momentum_aggressive_pit_20261127T212753.json`): B2: the book's total return 36.80% is not above SPY's 180.16% over the same sessions (-143.36 points); deflated Sharpe over SPY's 0.079 is below 0.9 (N = 18 configurations); B3: the book's total return 36.25% is not above SPY's 180.16% over the same sessions (-143.91 points); deflated Sharpe over SPY's 0.068 is below 0.9 (N = 18 configurations); B4: B1 to B3 do not all hold on the point-in-time universe; B6: trend_momentum_sleeve: fail; B7: the book's CAGR over its control book's is -0.59 points at the median of 5 start offsets (the same budget held in SPY did as well); provisional: fill is 'not stated', a pass needs 'at_1550'.
- **index_core_trend_momentum** (index cap 80%, `index_core_trend_momentum_aggressive_pit_cap80_20261130T102644.json`): B2: the book's total return 121.79% is not above SPY's 180.16% over the same sessions (-58.38 points); deflated Sharpe over SPY's 0.196 is below 0.9 (N = 18 configurations); B3: the book's total return 120.65% is not above SPY's 180.16% over the same sessions (-59.51 points); deflated Sharpe over SPY's 0.183 is below 0.9 (N = 18 configurations); B4: B1 to B3 do not all hold on the point-in-time universe; B6: trend_momentum_sleeve: fail; B7: the book's CAGR over its control book's is -0.67 points at the median of 5 start offsets (the same budget held in SPY did as well); provisional: fill is 'close', a pass needs 'at_1550'.
- **index_core_trend_momentum** (index cap 97%, `index_core_trend_momentum_aggressive_pit_cap97_20261129T220133.json`): B2: the book's total return 138.40% is not above SPY's 180.16% over the same sessions (-41.76 points); deflated Sharpe over SPY's 0.177 is below 0.9 (N = 18 configurations); B3: the book's total return 137.19% is not above SPY's 180.16% over the same sessions (-42.98 points); deflated Sharpe over SPY's 0.166 is below 0.9 (N = 18 configurations); B4: B1 to B3 do not all hold on the point-in-time universe; B6: trend_momentum_sleeve: fail; B7: the book's CAGR over its control book's is -0.50 points at the median of 5 start offsets (the same budget held in SPY did as well); provisional: fill is 'not stated', a pass needs 'at_1550'.

## Bootstrap block sensitivity (pre-registered addendum, #709)

Printed, never judged (`docs/prereg/addenda/gate_v3_bootstrap_blocks.md`): the verdict is the one at the judged mean block of 20 sessions. Same 2,000 runs, seed 16 and 90% interval at each block; point estimates do not change. A pass whose chance test fails at a longer block reads `block-sensitive`.

| Book | Index cap | Block | CAGR over SPY, points | Total return over SPY, points | Drawdown over SPY's | Share beating SPY | Share with a shallower drawdown | se of the Sharpe gain | Hurdle | DSR |
|---|---|---|---|---|---|---|---|---|---|---|
| index_core | 27% | 20 | -20.24 to -2.22 | -417.41 to -20.56 | 0.14 to 0.26 | 1.8% | 100.0% | 0.116 | 0.216 | 0.266 |
| index_core | 27% | 60 | -19.09 to -3.12 | -376.87 to -30.00 | 0.15 to 0.24 | 1.1% | 100.0% | 0.095 | 0.176 | 0.365 |
| index_core | 27% | 120 | -18.12 to -3.70 | -345.09 to -35.53 | 0.15 to 0.23 | 0.5% | 100.0% | 0.083 | 0.154 | 0.448 |
| index_core | 80% | 20 | -9.89 to 0.73 | -260.20 to 7.73 | 0.42 to 0.74 | 8.3% | 100.0% | 0.117 | 0.217 | 0.258 |
| index_core | 80% | 60 | -8.99 to 0.10 | -225.58 to 1.38 | 0.43 to 0.71 | 5.2% | 100.0% | 0.096 | 0.179 | 0.348 |
| index_core | 80% | 120 | -8.18 to -0.55 | -195.61 to -6.40 | 0.44 to 0.69 | 2.9% | 100.0% | 0.085 | 0.158 | 0.421 |
| index_core | 97% | 20 | -6.74 to 2.00 | -183.45 to 23.37 | 0.51 to 0.89 | 18.1% | 99.5% | 0.117 | 0.217 | 0.256 |
| index_core | 97% | 60 | -5.93 to 1.25 | -151.43 to 15.02 | 0.52 to 0.85 | 13.4% | 99.8% | 0.096 | 0.179 | 0.345 |
| index_core | 97% | 120 | -5.16 to 0.64 | -128.76 to 7.84 | 0.52 to 0.82 | 9.5% | 99.9% | 0.085 | 0.157 | 0.424 |
| index_core_trend_momentum | 27% | 20 | -18.93 to -1.98 | -402.26 to -17.86 | 0.19 to 0.36 | 2.0% | 100.0% | 0.135 | 0.251 | 0.079 |
| index_core_trend_momentum | 27% | 60 | -17.78 to -2.93 | -364.01 to -28.39 | 0.20 to 0.33 | 1.1% | 100.0% | 0.110 | 0.204 | 0.095 |
| index_core_trend_momentum | 27% | 120 | -16.81 to -3.55 | -331.78 to -34.29 | 0.20 to 0.31 | 0.5% | 100.0% | 0.099 | 0.183 | 0.106 |
| index_core_trend_momentum | 80% | 20 | -8.71 to 1.33 | -231.77 to 15.52 | 0.46 to 0.83 | 10.8% | 99.8% | 0.122 | 0.226 | 0.196 |
| index_core_trend_momentum | 80% | 60 | -7.75 to 0.48 | -196.06 to 5.10 | 0.47 to 0.78 | 7.2% | 100.0% | 0.098 | 0.182 | 0.269 |
| index_core_trend_momentum | 80% | 120 | -6.79 to -0.11 | -166.83 to -1.10 | 0.48 to 0.75 | 4.6% | 100.0% | 0.086 | 0.159 | 0.332 |
| index_core_trend_momentum | 97% | 20 | -6.76 to 1.71 | -187.59 to 20.35 | 0.53 to 0.91 | 14.7% | 99.5% | 0.108 | 0.201 | 0.177 |
| index_core_trend_momentum | 97% | 60 | -5.89 to 0.82 | -153.26 to 10.62 | 0.54 to 0.86 | 10.2% | 99.6% | 0.088 | 0.164 | 0.238 |
| index_core_trend_momentum | 97% | 120 | -5.16 to 0.22 | -125.00 to 2.64 | 0.54 to 0.84 | 6.3% | 99.8% | 0.079 | 0.146 | 0.284 |

| Rule | Run | S1 interval at 20 | at 60 | at 120 |
|---|---|---|---|---|
| ath_breakout | oneshots, point_in_time | -13.75% to -0.07% | -13.95% to 0.03% | -13.93% to -0.43% |
| ath_breakout_k20 | oneshots, point_in_time | -12.08% to -0.39% | -12.51% to 0.16% | -12.66% to -0.16% |
| ath_breakout_k5 | oneshots, point_in_time | -9.85% to 2.99% | -10.09% to 2.96% | -10.64% to 2.97% |
| control | walkforward, today, costs v1 | -17.67% to -11.10% | -17.74% to -10.99% | -18.07% to -10.56% |
| high_vix | walkforward, today, costs v1 | -3.49% to -0.64% | -3.53% to -0.51% | -3.50% to -0.52% |
| mom_12_1_band | core, point_in_time, costs v1 | -3.82% to 7.53% | -3.83% to 7.82% | -3.87% to 7.62% |
| mom_12_1_band | core, today | -1.23% to 10.66% | -1.24% to 10.52% | -0.82% to 10.18% |
| mom_12_1_band_nofilter | core, point_in_time, costs v1 | -4.10% to 7.79% | -4.02% to 8.17% | -3.83% to 7.81% |
| mom_12_1_band_nofilter | core, today | -1.72% to 11.02% | -1.73% to 10.62% | -1.12% to 10.15% |
| mornings | walkforward, today, costs v1 | -9.64% to -4.55% | -9.72% to -4.42% | -9.92% to -4.15% |
| mornings_wide_stop | walkforward, today, costs v1 | -4.47% to -0.80% | -4.41% to -0.83% | -4.50% to -0.74% |
| news_continuation | oneshots, today | -3.77% to 0.49% | -3.66% to 0.36% | -3.67% to 0.42% |
| news_gap_week | oneshots, point_in_time | -3.10% to 1.37% | -3.22% to 1.49% | -3.23% to 1.42% |
| orb_stocks_in_play | oneshots, today | -18.87% to -16.68% | -19.06% to -16.47% | -19.26% to -16.36% |
| overnight_spy | multiday, today | -2.60% to -0.82% | -2.45% to -0.99% | -2.35% to -1.14% |
| post_earnings_week | oneshots, point_in_time | -5.85% to 2.96% | -5.85% to 3.32% | -5.82% to 3.32% |
| pullback_uptrend | oneshots, point_in_time | -5.72% to 4.75% | -5.85% to 5.08% | -6.24% to 5.60% |
| rel_strength | multiday, today | -0.51% to 4.59% | -0.52% to 4.50% | -0.56% to 4.53% |
| spy_noise_band | spy, point_in_time, 0.5 bp | -0.55% to 4.11% | -0.60% to 4.39% | -0.70% to 4.72% |
| spy_noise_band | spy, point_in_time, 1 bp | -1.75% to 2.97% | -1.78% to 3.25% | -1.90% to 3.57% |
| spy_noise_band | spy, point_in_time, 2 bp | -4.04% to 0.68% | -4.14% to 0.90% | -4.23% to 1.21% |
| spy_noise_band | spy, point_in_time, model v1 | -3.39% to 1.33% | -3.45% to 1.57% | -3.56% to 1.88% |
| spy_noise_band | spy_cost_rerun, point_in_time, costs v2_index, v2idx | -0.02% to 0.53% | -0.03% to 0.56% | -0.05% to 0.59% |
| spy_noise_band_carry | spy, point_in_time, 0.5 bp | -0.75% to 5.40% | -0.61% to 4.94% | -0.39% to 4.83% |
| spy_noise_band_carry | spy, point_in_time, 1 bp | -1.95% to 4.17% | -1.75% to 3.78% | -1.52% to 3.65% |
| spy_noise_band_carry | spy, point_in_time, 2 bp | -4.29% to 1.84% | -4.06% to 1.41% | -3.85% to 1.31% |
| spy_noise_band_carry | spy, point_in_time, model v1 | -3.66% to 2.51% | -3.40% to 2.07% | -3.19% to 1.97% |
| spy_trend_filter | spy_trend, point_in_time, costs v2 | -9.08% to 2.07% | -8.82% to 1.60% | -8.55% to 0.89% |
| spy_trend_filter | spy_trend, point_in_time, costs v1 | -9.08% to 2.07% | -8.81% to 1.60% | -8.55% to 0.90% |
| trend_highs | multiday, today | -5.43% to -0.85% | -5.20% to -0.95% | -5.07% to -1.09% |
| trend_momentum | engine_core, point_in_time | -6.26% to 4.57% | -6.52% to 4.80% | -6.99% to 4.90% |
| trend_momentum | engine_core, point_in_time, costs v1 | -6.77% to 3.65% | -6.74% to 3.66% | -7.01% to 3.72% |
| trend_momentum | core, point_in_time, costs v1 | -6.80% to 3.63% | -6.72% to 3.45% | -6.89% to 3.51% |
| trend_momentum | core, today | -3.57% to 7.57% | -3.87% to 7.74% | -4.38% to 7.85% |
| trend_momentum | near_close_1550, point_in_time, costs v2, fill at_1550 | -6.65% to 3.45% | -6.63% to 3.35% | -6.85% to 3.55% |
| trend_momentum | near_close_1550, point_in_time, costs v2, fill near_close | -6.97% to 3.53% | -6.90% to 3.47% | -7.09% to 3.39% |
| trend_momentum_gbm | engine_core, point_in_time, costs v1 | -5.93% to 3.13% | -5.81% to 2.90% | -5.61% to 2.53% |
| weekly_fall_rebound | oneshots, point_in_time | -5.94% to 14.70% | -6.32% to 14.69% | -6.75% to 14.67% |
| weekly_fall_rebound_20 | oneshots, point_in_time | -6.46% to 15.03% | -4.37% to 13.43% | -2.45% to 12.06% |
| wide_stop | walkforward, today, costs v1 | -6.86% to -2.20% | -6.92% to -2.14% | -7.13% to -1.83% |
| winners_run | multiday, today | -18.23% to -11.06% | -18.36% to -10.83% | -18.61% to -10.46% |

## Power of each verdict (printed, never judged)

How often the deflated-Sharpe test would pass a rule with real skill: a true information ratio (sleeves, S4) or Sharpe gain over SPY (books, B2's chance test) of 0.5 a year, with the same N, hurdle and sampling error as the verdict. A low number means a fail says little.

| Rule or book | Run | N | Power |
|---|---|---|---|
| ath_breakout | oneshots, point_in_time | 1,054 | 0% |
| ath_breakout_k20 | oneshots, point_in_time | 1,054 | 0% |
| ath_breakout_k5 | oneshots, point_in_time | 1,054 | 0% |
| control | walkforward, today, costs v1 | 7,597 | 0% |
| high_vix | walkforward, today, costs v1 | 7,597 | 0% |
| mom_12_1_band | core, point_in_time, costs v1 | 761 | 0% |
| mom_12_1_band | core, today | 761 | 0% |
| mom_12_1_band_nofilter | core, point_in_time, costs v1 | 761 | 0% |
| mom_12_1_band_nofilter | core, today | 761 | 0% |
| mornings | walkforward, today, costs v1 | 7,597 | 0% |
| mornings_wide_stop | walkforward, today, costs v1 | 7,597 | 0% |
| news_continuation | oneshots, today | 12 | 6% |
| news_gap_week | oneshots, point_in_time | 12 | 6% |
| orb_stocks_in_play | oneshots, today | 4 | 17% |
| overnight_spy | multiday, today | 346 | 0% |
| post_earnings_week | oneshots, point_in_time | 7 | 10% |
| pullback_uptrend | oneshots, point_in_time | 18 | 4% |
| rel_strength | multiday, today | 761 | 0% |
| spy_noise_band | spy, point_in_time, 0.5 bp | 15 | 5% |
| spy_noise_band | spy, point_in_time, 1 bp | 15 | 5% |
| spy_noise_band | spy, point_in_time, 2 bp | 15 | 5% |
| spy_noise_band | spy, point_in_time, model v1 | 15 | 5% |
| spy_noise_band | spy_cost_rerun, point_in_time, costs v2_index, v2idx | 15 | 5% |
| spy_noise_band_carry | spy, point_in_time, 0.5 bp | 15 | 5% |
| spy_noise_band_carry | spy, point_in_time, 1 bp | 15 | 5% |
| spy_noise_band_carry | spy, point_in_time, 2 bp | 15 | 5% |
| spy_noise_band_carry | spy, point_in_time, model v1 | 15 | 5% |
| spy_trend_filter | spy_trend, point_in_time, costs v2 | 6 | 12% |
| spy_trend_filter | spy_trend, point_in_time, costs v1 | 6 | 12% |
| trend_highs | multiday, today | 1,054 | 0% |
| trend_momentum | engine_core, point_in_time | 761 | 0% |
| trend_momentum | engine_core, point_in_time, costs v1 | 761 | 0% |
| trend_momentum | core, point_in_time, costs v1 | 761 | 0% |
| trend_momentum | core, today | 761 | 0% |
| trend_momentum | near_close_1550, point_in_time, costs v2, fill at_1550 | 761 | 0% |
| trend_momentum | near_close_1550, point_in_time, costs v2, fill near_close | 761 | 0% |
| trend_momentum_gbm | engine_core, point_in_time, costs v1 | 761 | 0% |
| weekly_fall_rebound | oneshots, point_in_time | 18 | 4% |
| weekly_fall_rebound_20 | oneshots, point_in_time | 18 | 4% |
| wide_stop | walkforward, today, costs v1 | 7,597 | 0% |
| winners_run | multiday, today | 7,597 | 0% |
| index_core | index cap 27% | 18 | 88% |
| index_core | index cap 80% | 18 | 87% |
| index_core | index cap 97% | 18 | 87% |
| index_core_trend_momentum | index cap 27% | 18 | 71% |
| index_core_trend_momentum | index cap 80% | 18 | 83% |
| index_core_trend_momentum | index cap 97% | 18 | 93% |

## Superseded by #812

1 rows above (marked **superseded by #812**) are scored from reports of point-in-time runs made before the fix of #817 (27 Nov 2026 18:22 UTC), on the 501-key view of #812. Their marks are not current. What replaces each:

- **trend_momentum** (`engine_balanced_trend_momentum_pit_20261123T130025.json`): replaced by the re-run on the corrected point-in-time view (#817; 716 keys in its view), job `engine-trend-momentum-pit-726-c5-2026-12-09`: [result](https://github.com/falconomad/kaibot/issues/870#issuecomment-7555150637).

## Runs that could not be scored

| Rule | Run | Report | Why |
|---|---|---|---|
| control | walkforward, today | `walkforward_balanced_wf_A_exp-control_20261112T112013.json` | the daily file has no exposure column |
| high_vix | walkforward, today | `walkforward_balanced_wf_A_exp-high_vix_20261112T115122.json` | the daily file has no exposure column |
| mornings | walkforward, today | `walkforward_balanced_wf_A_exp-mornings_20261112T113047.json` | the daily file has no exposure column |
| mornings_wide_stop | walkforward, today | `walkforward_balanced_wf_A_exp-mornings_wide_stop_20261112T120228.json` | the daily file has no exposure column |
| spy_noise_band | spy_engine, point_in_time, 0.5 | `spy_engine_balanced_20261121T172654.json` | the daily file has no exposure column |
| spy_noise_band | spy_engine, point_in_time, 1 | `spy_engine_balanced_20261121T172654.json` | the daily file has no exposure column |
| spy_noise_band | spy_engine, point_in_time, v2 | `spy_engine_balanced_20261121T172654.json` | the daily file has no exposure column |
| wide_stop | walkforward, today | `walkforward_balanced_wf_A_exp-wide_stop_20261112T114103.json` | the daily file has no exposure column |

gate_v3.yaml sha256 `be5a43495e7c61f6c9361de804f017bfe57d78282149454d7e43863c3e44b013`.
