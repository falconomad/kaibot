# Research results on record

Written 2026-11-30T10:26:44+00:00 by `scripts/export_results.py` from 60 reports under `data/reports` on the research Mac. No rule was re-run. One page per pre-registration; the JSON beside each page holds every number.

Trial registry: 9,876 configurations in 883 rows (283 runs replaced by their re-run count 0, decision 21). Research window: 2017-05-01 to 2024-12-31. Gate v3 marks: [`gate_v3_rescore.md`](gate_v3_rescore.md).

| Rule | Pre-registered | Family | Runs on record | Newest report | Headline run: CAGR / max drawdown / mean exposure / alpha (t), research window |
|---|---|---|---|---|---|
| [ath_breakout](ath_breakout.md) | yes | new_highs_breakout | 3 | `oneshots_ath_breakout_20261130T090332.json` | oneshots, point_in_time: 6.17% / 22.83% / 95% / -1.21% (-0.32) |
| [control](control.md) | no | - | 2 | `walkforward_balanced_wf_A_exp-control_20261126T150329.json` | walkforward, today: -13.51% / 67.73% / n/a / -15.90% (-8.05) |
| [dip_reversal](dip_reversal.md) | yes | intraday_dip_reversal | 0 | - | no report on this machine |
| [earnings_surprise_drift](earnings_surprise_drift.md) | yes | earnings_drift | 0 | - | no report on this machine |
| [filing_flags_study](filing_flags_study.md) | yes | filing_flags | 0 | - | no report on this machine |
| [high_vix](high_vix.md) | no | - | 2 | `walkforward_balanced_wf_A_exp-high_vix_20261126T150649.json` | walkforward, today: -2.00% / 17.40% / n/a / -2.57% (-2.79) |
| [index_core](index_core.md) | yes | - | 1 | `index_core_aggressive_pit_cap97_20261127T101525.json` | engine_core, point_in_time, costs v2: 12.20% / 18.32% / 85% / 2.62% (1.42) |
| [index_core_trend_momentum](index_core_trend_momentum.md) | yes | - | 1 | `index_core_trend_momentum_aggressive_pit_cap80_20261130T102644.json` | engine_core, point_in_time, costs v2: 10.95% / 16.19% / 78% / 2.27% (1.29) |
| [market_alarm_study](market_alarm_study.md) | yes | market_event_alarm | 0 | - | no report on this machine |
| [mom_12_1_band](mom_12_1_band.md) | yes | cross_sectional_momentum | 4 | `core_balanced_mom_12_1_band_pit_20261127T194114.json` | core, point_in_time, costs v1: 11.33% / 30.20% / 75% / 0.52% (0.13) |
| [mornings](mornings.md) | no | - | 2 | `walkforward_balanced_wf_A_exp-mornings_20261126T151014.json` | walkforward, today: -6.99% / 43.72% / n/a / -8.18% (-5.08) |
| [mornings_wide_stop](mornings_wide_stop.md) | no | - | 2 | `walkforward_balanced_wf_A_exp-mornings_wide_stop_20261126T151403.json` | walkforward, today: -2.68% / 21.00% / n/a / -3.50% (-3.37) |
| [news_continuation](news_continuation.md) | yes | news_drift | 1 | `oneshots_news_continuation_20261126T153434.json` | oneshots, today: -1.64% / 19.88% / 0% / -1.92% (-1.60) |
| [news_gap_week](news_gap_week.md) | yes | news_drift | 1 | `oneshots_news_gap_week_20261130T094056.json` | oneshots, point_in_time: 1.10% / 13.94% / 11% / 0.11% (0.06) |
| [orb_stocks_in_play](orb_stocks_in_play.md) | yes | opening_range_breakout | 1 | `oneshots_orb_stocks_in_play_20261126T153534.json` | oneshots, today: -16.28% / 74.38% / 0% / -18.02% (-33.50) |
| [overnight_spy](overnight_spy.md) | yes | overnight_premium | 1 | `walkforward_balanced_md_overnight_spy_20261112T142006.json` | multiday, today: 0.10% / 3.78% / 12% / -0.25% (-0.78) |
| [post_earnings_week](post_earnings_week.md) | yes | earnings_drift | 1 | `oneshots_post_earnings_week_20261130T092440.json` | oneshots, point_in_time: 5.17% / 23.53% / 42% / -0.96% (-0.25) |
| [preopen_negative_news_veto](preopen_negative_news_veto.md) | yes | news_drift | 0 | - | no report on this machine |
| [pullback_uptrend](pullback_uptrend.md) | yes | short_term_reversal | 1 | `oneshots_pullback_uptrend_20261130T085634.json` | oneshots, point_in_time: 7.86% / 19.25% / 54% / 2.29% (0.72) |
| [rel_strength](rel_strength.md) | yes | cross_sectional_momentum | 1 | `walkforward_balanced_md_rel_strength_20261112T142003.json` | multiday, today: 4.68% / 7.75% / 17% / 3.02% (1.64) |
| [spy_late_momentum](spy_late_momentum.md) | yes | spy_intraday_momentum | 0 | - | no report on this machine |
| [spy_noise_band](spy_noise_band.md) | yes | spy_intraday_momentum | 8 | `spy_engine_balanced_20261121T172654.json` | spy_engine, point_in_time, 0.5: 0.48% / 0.50% / n/a / 0.38% (2.83) |
| [spy_noise_band_carry](spy_noise_band_carry.md) | no | spy_intraday_momentum | 4 | `spy_balanced_spy_noise_band_carry_20261113T084929.json` | spy, point_in_time, 0.5 bp: 5.56% / 9.85% / 17% / 3.96% (2.41) |
| [spy_trend_filter](spy_trend_filter.md) | yes | index_trend_timing | 2 | `spy_trend_20261113T112924.json` | spy_trend, point_in_time, costs v2: 8.24% / 27.51% / 82% / 1.24% (0.34) |
| [trend_highs](trend_highs.md) | yes | new_highs_breakout | 1 | `walkforward_balanced_md_trend_highs_20261112T141956.json` | multiday, today: 0.49% / 17.60% / 29% / -1.83% (-1.06) |
| [trend_momentum](trend_momentum.md) | yes | cross_sectional_momentum | 6 | `near_close_1550_trend_momentum_balanced_pit_20261129T220939.json` | engine_core, point_in_time, costs v2: 8.01% / 20.15% / 82% / 0.53% (0.13) |
| [trend_momentum_band](trend_momentum_band.md) | yes | cross_sectional_momentum | 0 | - | no report on this machine |
| [trend_momentum_gbm](trend_momentum_gbm.md) | yes | cross_sectional_momentum | 1 | `trend_momentum_gbm_balanced_pit_20261127T205734.json` | engine_core, point_in_time, costs v1: 9.08% / 16.36% / 82% / 1.93% (0.50) |
| [trend_momentum_sleeve](trend_momentum_sleeve.md) | yes | cross_sectional_momentum | 0 | - | no report on this machine |
| [weekly_fall_rebound](weekly_fall_rebound.md) | yes | short_term_reversal | 2 | `oneshots_weekly_fall_rebound_20261130T093109.json` | oneshots, point_in_time: 7.58% / 53.34% / 24% / -1.30% (-0.17) |
| [wide_stop](wide_stop.md) | no | - | 2 | `walkforward_balanced_wf_A_exp-wide_stop_20261126T151738.json` | walkforward, today: -4.53% / 30.62% / n/a / -5.67% (-4.63) |
| [winners_run](winners_run.md) | yes | intraday_dip_reversal | 1 | `walkforward_balanced_md_winners_run_20261112T143008.json` | multiday, today: -12.59% / 65.26% / 11% / -15.46% (-7.02) |

Every run, one small summary per report (60 reports): [`runs/`](runs/). Marks on the research window only; the control and the gate v2 marks as the run stored them.

Pages the run scripts wrote themselves are copied unchanged into [`as_reported/`](as_reported/): `experiments_core_pit_summary.md`, `experiments_core_summary.md`, `experiments_multiday_summary.md`, `experiments_oneshots_summary.md`, `experiments_spy_cost_rerun.md`, `experiments_spy_engine.md`, `experiments_spy_summary.md`, `experiments_spy_trend_summary.md`, `experiments_summary.md`, `filing_flags_study.md`, `index_cost_calibration.md`, `market_alarm_backfill.md`.

Files in `data/reports` that hold no account and were not read: `filing_flags_study.json`, `index_cost_calibration.json`, `market_alarm_backfill.json`, `trial_report.json`, `walkforward_balanced_wf_A_20261112T102028.json`.
