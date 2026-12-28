# earnings_surprise_drift: no_buy_before_report

**Does not pass as a filter.** It stopped 32 buys the book alone made that session (and took 841 candidates off the list in all). Fill: at_1550.

| Mark | With the filter | The book alone | |
|---|---|---|---|
| b2_1x | 0.7388 | 0.7047 | holds |
| drawdown_1x | 0.2353 | 0.2405 | holds |
| b2_2x | 0.6508 | 0.6514 | FAILS |
| drawdown_2x | 0.2418 | 0.2528 | holds |
| b7 | -6.9042 | -7.4032 | holds |

Yearly difference 0.25%, 90% interval -0.64% to 1.11%. The run `bound, exact_dates` looks ahead: a bound, never a result.

| Run | CAGR % | Max drawdown % | Sharpe | Closed positions | Filled at a real 15:50 price | n_trials |
|---|---|---|---|---|---|---|
| book, 1x | 7.21 | 24.05 | 0.53 | 827 | 0.991 | 0 |
| filter, 1x | 7.49 | 23.53 | 0.55 | 817 | 0.993 | 1 |
| book, 2x | 6.76 | 25.28 | 0.5 | 820 | 0.9924 | 0 |
| filter, 2x | 6.76 | 24.18 | 0.5 | 810 | 0.9921 | 0 |
| book, 3x | 6.57 | 25.12 | 0.49 | 821 | 0.9925 | 0 |
| filter, 3x | 6.15 | 27.04 | 0.47 | 807 | 0.9927 | 0 |
| book, 0x | 8.0 | 23.3 | 0.58 | 813 | 0.991 | 0 |
| filter, 0x | 7.9 | 23.43 | 0.57 | 814 | 0.9925 | 0 |
| book, start5 | 6.91 | 23.02 | 0.51 | 812 | 0.9924 | 0 |
| filter, start5 | 7.62 | 23.39 | 0.56 | 810 | 0.9933 | 0 |
| book, start10 | 7.99 | 23.8 | 0.58 | 804 | 0.9909 | 0 |
| filter, start10 | 7.33 | 24.07 | 0.54 | 801 | 0.9918 | 0 |
| book, start15 | 6.98 | 24.96 | 0.52 | 807 | 0.9924 | 0 |
| filter, start15 | 6.2 | 28.58 | 0.47 | 808 | 0.9933 | 0 |
| book, start20 | 6.92 | 24.07 | 0.51 | 808 | 0.9918 | 0 |
| filter, start20 | 7.58 | 22.12 | 0.56 | 804 | 0.9921 | 0 |
| bound, exact_dates | 5.55 | 26.35 | 0.43 | 821 | 0.9919 | 0 |

By calendar year, percent (2017 starts in May):

| Year | Rule | SPY at its exposure | SPY |
|---|---|---|---|
| 2017 | 10.19 | 12.39 | 13.78 |
| 2018 | -8.46 | -1.9 | -4.46 |
| 2019 | 2.4 | 16.09 | 31.13 |
| 2020 | 15.71 | 5.53 | 18.49 |
| 2021 | 28.76 | 24.13 | 28.62 |
| 2022 | -3.7 | -16.6 | -18.17 |
| 2023 | 6.77 | 20.62 | 26.19 |
| 2024 | 9.89 | 22.18 | 24.89 |

Diagnostics (information only: no mark reads them; research window only)

| Run | Sortino | Calmar | Worst 2.5% of days, mean loss | Sessions to recover from the deepest fall | Longest time below a high (sessions) | Closed positions | Won | Profit factor | Mean / median holding (sessions) |
|---|---|---|---|---|---|---|---|---|---|
| book, 1x | 0.72 | 0.30 | 2.96% | 144 | 740 | 826 | 49% | 1.46 | 47.6 / 40 |
| filter, 1x | 0.75 | 0.32 | 2.91% | 144 | 740 | 817 | 50% | 1.48 | 48.0 / 40 |
| book, 2x | 0.69 | 0.27 | 2.94% | 144 | 740 | 819 | 48% | 1.43 | 47.8 / 40 |
| filter, 2x | 0.69 | 0.28 | 2.94% | 144 | 740 | 810 | 49% | 1.42 | 48.2 / 42 |
| book, 3x | 0.67 | 0.26 | 2.97% | 144 | 740 | 820 | 49% | 1.41 | 47.8 / 40 |
| filter, 3x | 0.63 | 0.23 | 2.96% | 145 | 741 | 806 | 48% | 1.39 | 48.2 / 42 |
| book, 0x | 0.80 | 0.34 | 2.92% | 143 | 739 | 813 | 49% | 1.52 | 48.2 / 41 |
| filter, 0x | 0.78 | 0.34 | 2.94% | 141 | 737 | 814 | 50% | 1.51 | 48.1 / 40 |
| book, start5 | 0.70 | 0.30 | 2.94% | 143 | 739 | 812 | 48% | 1.44 | 47.9 / 40 |
| filter, start5 | 0.76 | 0.33 | 2.94% | 143 | 739 | 810 | 50% | 1.49 | 48.3 / 41 |
| book, start10 | 0.79 | 0.34 | 2.93% | 144 | 740 | 803 | 50% | 1.52 | 48.3 / 42 |
| filter, start10 | 0.74 | 0.30 | 2.94% | 144 | 740 | 801 | 49% | 1.46 | 48.4 / 42 |
| book, start15 | 0.71 | 0.28 | 2.94% | 144 | 740 | 806 | 48% | 1.45 | 48.1 / 41 |
| filter, start15 | 0.64 | 0.22 | 2.96% | 148 | 744 | 808 | 48% | 1.39 | 47.9 / 40 |
| book, start20 | 0.70 | 0.29 | 2.95% | 144 | 740 | 808 | 48% | 1.43 | 48.0 / 40 |
| filter, start20 | 0.76 | 0.34 | 2.92% | 132 | 728 | 804 | 49% | 1.49 | 48.2 / 40 |
| bound, exact_dates | 0.58 | 0.21 | 2.94% | 145 | 741 | 821 | 48% | 1.33 | 47.8 / 40 |
